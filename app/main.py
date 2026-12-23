"""Le serveur de Nova (fourni, la « plomberie ») : la page de chat, la connexion de démo et l'API.

Lancement local : uvicorn app.main:app --reload   (variables lues dans .env : voir .env.example)
- GET  /                 la page de chat (statique)
- POST /api/login        code d'accès de démo + client de démo → cookie signé (le serveur, et lui seul, connaît le client)
- GET  /api/conversation la conversation enregistrée du client connecté
- POST /api/chat         un message → la réponse de Nova
- POST /api/pointure     étape 3 : les messages du conseil de pointure → une question, ou la pointure conseillée
- POST /api/logout       se déconnecter ; DELETE /api/conversation : effacer sa conversation (RGPD)
- GET  /health           l'état du service (Cloud Run réserve les chemins qui finissent par « z », comme /healthz)
"""
import hmac
import logging
import os
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import openai
import psycopg
import psycopg_pool
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pydantic import BaseModel, Field

from app import db
from nova import agent
from nova import sizing
from nova.guardrails import GUARDRAILS, mask
from nova import rag
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolErrorMiddleware
from langchain.agents.middleware.model_call_limit import ModelCallLimitExceededError

from nova import actions
from nova.tools import TOOLS, NovaContext
from langchain.agents.middleware import ModelFallbackMiddleware

from nova.llm import create_fallback_llm

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")   # Cloud Run range ces lignes dans Cloud Logging
logger = logging.getLogger("nova")
STATIC = Path(__file__).parent / "static"
COOKIE = "nova_session"
SESSION_MAX_AGE = 8 * 3600


def check_codes():
    """Au démarrage : des codes d'accès longs. Un code court se devine en essayant les mots courants."""
    for name in ("NOVA_ACCESS_CODE",):
        if 0 < len(os.environ.get(name, "")) < 12:
            raise RuntimeError(f"{name} est trop court (12 caractères au moins) : python -c 'import secrets; print(secrets.token_urlsafe(12))'")


@asynccontextmanager
async def lifespan(app: FastAPI):
    check_codes()
    app.state.pool = db.open_pool()
    app.state.docs = rag.vector_store(rag.engine(db.database_url()))       # étape 5 : la documentation de Kixora
    # étape 6 : la recherche dans la documentation devient un outil parmi d'autres (RAG agentique) ; 6 appels du modèle au plus par message
    # un outil en panne (base, Jira) devient un message d'erreur pour le modèle, au lieu de casser le fil du client
    tool_errors = ToolErrorMiddleware(lambda error, *_: f"Outil momentanément indisponible ({type(error).__name__}).")
    middleware = [*GUARDRAILS, ModelCallLimitMiddleware(run_limit=6, exit_behavior="error"), tool_errors]
    if (fallback := create_fallback_llm("chat")) is not None:      # étape 7 : un second fournisseur, si le premier tombe
        middleware.append(ModelFallbackMiddleware(fallback))
    app.state.nova = agent.build_nova(db.checkpointer(app.state.pool), tools=TOOLS, context_schema=NovaContext, middleware=middleware)
    yield
    app.state.pool.close()


app = FastAPI(title="Nova · service client Kixora", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Les en-têtes de sécurité HTTP : pas de page de Nova dans un cadre d'un autre site, pas de script venu d'ailleurs, HTTPS obligatoire."""
    response = await call_next(request)
    response.headers.update({"X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin",
                             "Strict-Transport-Security": "max-age=31536000", "X-Frame-Options": "DENY"})
    if not request.url.path.startswith("/aide"):          # le centre d'aide (MkDocs) a ses propres scripts
        response.headers["Content-Security-Policy"] = ("default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                           "frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
    return response


@app.exception_handler(openai.APIError)
@app.exception_handler(psycopg.OperationalError)
@app.exception_handler(psycopg_pool.PoolTimeout)
async def unavailable(request: Request, error: Exception):
    """Le fournisseur du modèle ou la base ne répond pas : 503 et un message clair, la cause dans les journaux."""
    logger.error("service indisponible sur %s : %s", request.url.path, type(error).__name__)
    return JSONResponse({"detail": "Nova est momentanément indisponible. Réessayez dans une minute."}, status_code=503,
                        headers={"Retry-After": "60"})
app.mount("/static", StaticFiles(directory=STATIC), name="static")
HELP = Path(__file__).resolve().parent.parent / "docs-kixora" / "site"        # le centre d'aide (mkdocs build), servi sous /aide
if HELP.exists():
    app.mount("/aide", StaticFiles(directory=HELP, html=True), name="aide")
SECRET = os.environ.get("NOVA_SESSION_SECRET", "")
if len(SECRET) < 32:                       # même en local : un secret connu permettrait de fabriquer le cookie de n'importe quel client
    raise RuntimeError("NOVA_SESSION_SECRET manque (32 caractères au moins) : python -c 'import secrets; print(secrets.token_urlsafe(32))'")
signer = URLSafeTimedSerializer(SECRET, salt="nova")
SECURE_COOKIE = os.environ.get("NOVA_SECURE_COOKIE", "1") == "1"          # 0 seulement en local (http://localhost)
DAILY_LIMIT = int(os.environ.get("NOVA_DAILY_LIMIT", "40"))                       # étape 7 : messages par client et par jour


class Login(BaseModel):
    access_code: str = Field(max_length=64)
    customer_id: str = Field(pattern=r"^CL-\d{4}$")


class Message(BaseModel):
    message: str = Field(min_length=1, max_length=2000)   # un message de client, pas un roman : limite de coût et d'abus


def same_code(given: str, env_name: str) -> bool:
    """Compare en temps constant (en octets : un accent ne fait pas planter) ; un échec coûte une seconde à celui qui essaie."""
    expected = os.environ.get(env_name, "")
    if expected and hmac.compare_digest(given.encode(), expected.encode()):
        return True
    logger.warning("code refusé (%s)", env_name)
    time.sleep(1)
    return False


def current_customer(request: Request) -> str:
    """Le client connecté, lu dans le cookie signé ; jamais un identifiant envoyé par le navigateur."""
    try:
        return signer.loads(request.cookies.get(COOKIE, ""), max_age=SESSION_MAX_AGE)["customer"]
    except (BadSignature, KeyError, TypeError):
        raise HTTPException(401, "Session absente ou expirée : reconnectez-vous.")


def thread_of(customer: str) -> str:
    return f"client-{customer}"   # un fil par client : il retrouve sa conversation à chaque visite


BUSY: set[str] = set()            # les conversations en train de recevoir une réponse (dans cette instance)
BUSY_LOCK = threading.Lock()


def one_turn(customer: str = Depends(current_customer)):
    """Un seul message à la fois par conversation (deux onglets, double envoi) : sinon, deux réponses écriraient le même fil
    en même temps. Le second message est refusé (409) le temps que le premier se termine."""
    thread_id = thread_of(customer)
    with BUSY_LOCK:
        if thread_id in BUSY:
            raise HTTPException(409, "Nova répond encore à votre message précédent : patientez un instant.")
        BUSY.add(thread_id)
    try:
        yield
    finally:
        BUSY.discard(thread_id)


@app.get("/")
def page():
    return FileResponse(STATIC / "chat.html")


@app.get("/health")
async def health():
    return {"ok": True}


@app.post("/api/login")
def login(body: Login, response: Response):
    if not same_code(body.access_code, "NOVA_ACCESS_CODE"):
        raise HTTPException(403, "Code d'accès incorrect.")
    if not db.customer_exists(app.state.pool, body.customer_id):
        raise HTTPException(404, "Client de démo inconnu.")
    response.set_cookie(COOKIE, signer.dumps({"customer": body.customer_id}), max_age=SESSION_MAX_AGE,
                        httponly=True, samesite="strict", secure=SECURE_COOKIE)
    return {"customer": body.customer_id, "name": db.customer_name(app.state.pool, body.customer_id)}


@app.get("/api/conversation")
def conversation(customer: str = Depends(current_customer)):
    return {"customer": customer, "name": db.customer_name(app.state.pool, customer),
            "messages": agent.history(app.state.nova, thread_of(customer)),
            "pending": actions.pending(app.state.pool, customer),
            }


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE)
    return {"ok": True}


@app.delete("/api/conversation")
def forget(response: Response, customer: str = Depends(current_customer)):
    """Le droit à l'effacement (RGPD) : la conversation enregistrée du client est supprimée, puis il est déconnecté."""
    db.checkpointer(app.state.pool).delete_thread(thread_of(customer))
    response.delete_cookie(COOKIE)
    return {"ok": True}




def count_message(customer: str):
    """Étape 7 : un plafond par client et par jour. Un script qui boucle sur le chat coûterait cher : au-delà, on refuse (429)."""
    with app.state.pool.connection() as conn:
        n = conn.execute("INSERT INTO usage (customer_id, messages) VALUES (%s, 1) ON CONFLICT (customer_id, day) "
                         "DO UPDATE SET messages = usage.messages + 1 RETURNING messages", (customer,)).fetchone()["messages"]
    if n > DAILY_LIMIT:
        raise HTTPException(429, "Vous avez atteint le nombre de messages du jour. Un conseiller reste joignable par e-mail.")


@app.post("/api/chat")
def chat(body: Message, customer: str = Depends(current_customer), _turn: None = Depends(one_turn)):
    thread_id = thread_of(customer)
    started = time.monotonic()
    count_message(customer)
    try:
        r = agent.reply(app.state.nova, thread_id, body.message, context=NovaContext(customer, app.state.pool, app.state.docs, thread_id))
    except ModelCallLimitExceededError:                  # 6 appels du modèle sans réponse : on s'arrête, en français
        r = agent.Reply("Je n'arrive pas à traiter cette demande. Reformulez-la en une phrase, ou demandez à parler à un conseiller.")
    logger.info("chat %s : %d tokens en entrée, %d en sortie, %.1f s", customer, r.input_tokens, r.output_tokens, time.monotonic() - started)
    return {"reply": r.text, "sources": r.sources, "pending": actions.pending(app.state.pool, customer)}


class SizeRequest(BaseModel):
    messages: list[str] = Field(min_length=1, max_length=8)   # les messages du client depuis « Quelle pointure choisir ? »


@app.post("/api/pointure")
def size(body: SizeRequest, customer: str = Depends(current_customer)):
    """Le conseiller de pointure : un enchaînement de prompts fixé par le code (nova/sizing.py), à côté du chat."""
    count_message(customer)                  # quatre appels au modèle par message : il compte dans le plafond du jour
    messages = [m[:2000] for m in body.messages]   # la même limite qu'un message du chat
    messages = [mask(m) for m in messages]   # le conseiller appelle le modèle hors du chatbot : les PIIMiddleware ne le protègent pas
    return sizing.size_advice(messages).__dict__


class Decision(BaseModel):
    action_id: uuid.UUID
    confirm: bool


@app.post("/api/action")
def decide(body: Decision, customer: str = Depends(current_customer)):
    """Les boutons Confirmer / Annuler : le client décide, le code enregistre (une seule fois, même après un double clic)."""
    answer = actions.decide(app.state.pool, customer, str(body.action_id), body.confirm)
    agent.add_exchange(app.state.nova, thread_of(customer), "Je confirme." if body.confirm else "J'annule.", answer)
    return {"reply": answer}
