"""Étape 5 · Nova sait : chercher dans le centre d'aide de Kixora (docs-kixora/docs) et répondre en citant ses sources.

1. ingestion (une fois, puis à chaque mise à jour de la doc : python ingest.py) : découper chaque page par section, calculer
   les embeddings (Gemini Embedding, choisi par compare_embeddings.py), les ranger dans PostgreSQL avec pgvector (PGVectorStore, recommandé par LangChain) ;
2. avant chaque réponse : chercher les passages les plus proches de la question ; sous le seuil, rien n'est envoyé ;
3. le modèle répond à partir de ces passages seulement, et Nova affiche les sources sous la réponse.
"""
import hashlib
import os
import re
import uuid
from pathlib import Path

from langchain.agents.middleware import wrap_model_call
from langchain_core.documents import Document
from langchain_core.messages import SystemMessage
from langchain_openai import OpenAIEmbeddings
from langchain_postgres import PGEngine, PGVectorStore
from sqlalchemy import text

from nova.config import embedding_settings
from nova.prompts import DOCS_PROMPT

DOCS_DIR = Path(__file__).resolve().parent.parent / "docs-kixora" / "docs"
TABLE = "kixora_docs"
N_PASSAGES = 5              # passages envoyés au modèle (mesuré : le bon passage est dans les 5 premiers pour 98 % des questions, 91 % dans les 3)
THRESHOLD = 0.65            # mesuré (evaluate_search.py) : 4 questions hors documentation sur 15 écartées, aucune bonne question perdue ; au-delà, on en perd

# Les embeddings : choisis sur notre documentation et nos 71 questions (compare_embeddings.py, 06/12) : Gemini Embedding 001
# place le bon passage en tête pour 82 % des questions, contre 59 % pour bge-m3, le modèle du lab.
# Le fournisseur et le modèle ne sont pas écrits ici : comme pour le LLM, ils se lisent dans l'environnement
# (NOVA_EMBEDDINGS, NOVA_EMBEDDING_MODEL, NOVA_EMBEDDING_SIZE), avec leurs valeurs par défaut dans nova/config.py.
# Changer de modèle = changer le fichier .env, puis python ingest.py --recreer (une autre taille de vecteur) ;
# compare_embeddings.py compare les candidats sur nos 71 questions avant de choisir.


def embedding_provider() -> str:
    return embedding_settings()[0]


def vector_size() -> int:
    return embedding_settings()[4]


def create_embeddings():
    _, base_url, model, key_name, size = embedding_settings()   # le fournisseur et le modèle viennent de l'environnement (nova/config.py)
    return OpenAIEmbeddings(model=model, base_url=base_url, api_key=os.environ.get(key_name) if key_name else "sans-cle",
                            dimensions=size if key_name else None, check_embedding_ctx_length=False, chunk_size=32)


def split_sections(text: str, page: str) -> list[Document]:
    """Un passage par section (titre de niveau 2, ou 3 quand il y en a) : la réponse à une question tient dans une section,
    et la source citée reste précise. Chaque passage garde le titre de sa page, pour le sens."""
    title = re.search(r"^#\s+(.+)$", text, re.M)
    title = title.group(1).strip() if title else page
    text = re.sub(r"^\*Mis à jour le[^\n]*\n", "", text, flags=re.M)
    parts, heading, buf = [], title, []
    for line in text.splitlines():
        m = re.match(r"^(#{2,3})\s+(.+)$", line)
        if m:
            if "".join(buf).strip():
                parts.append((heading, "\n".join(buf).strip()))
            heading, buf = m.group(2).strip(), []
        elif not line.startswith("# "):
            buf.append(line)
    if "".join(buf).strip():
        parts.append((heading, "\n".join(buf).strip()))
    return [Document(page_content=f"{title} · {h}\n\n{body}", metadata={"page": page, "title": title, "heading": h})
            for h, body in parts]


def load_passages(folder: Path = DOCS_DIR) -> list[Document]:
    docs = []
    for path in sorted(folder.rglob("*.md")):
        docs += split_sections(path.read_text(encoding="utf-8"), str(path.relative_to(folder)))
    return docs


def passage_id(doc: Document) -> str:
    """Un identifiant stable tiré du contenu : réingérer la même doc ne crée aucun doublon, un passage modifié est remplacé."""
    return str(uuid.UUID(hashlib.sha256((doc.metadata["page"] + "\n" + doc.page_content).encode()).hexdigest()[:32]))


def index_passages(store, passages: list[Document], known: set[str]) -> tuple[int, int]:
    """Ranger la documentation dans la table : n'ajouter que les passages nouveaux (leur vecteur est calculé à ce moment-là), retirer
    ceux qui ont disparu. known : les identifiants déjà dans la table. Renvoie (ajoutés, retirés)."""
    ids = [passage_id(d) for d in passages]
    new = [(i, d) for i, d in zip(ids, passages) if i not in known]
    if new:
        store.add_documents([d for _, d in new], ids=[i for i, _ in new])
    gone = known - set(ids)
    if gone:
        store.delete(ids=list(gone))
    return len(new), len(gone)


def known_ids(eng: PGEngine) -> set[str]:
    """Les identifiants des passages déjà rangés dans la table."""
    async def read():
        async with eng._pool.connect() as conn:
            return {r[0] for r in (await conn.execute(text(f'SELECT langchain_id::text FROM "{TABLE}"'))).fetchall()}
    return eng._run_as_sync(read())


def engine(url: str | None = None) -> PGEngine:
    url = (url or os.environ.get("DATABASE_URL_DIRECT") or os.environ["DATABASE_URL"]).replace("postgresql://", "postgresql+psycopg://", 1)
    # pool_pre_ping : une connexion coupée par la mise en veille de Neon est remplacée avant d'être utilisée
    return PGEngine.from_connection_string(url, pool_pre_ping=True, pool_size=2, max_overflow=3)


def vector_store(eng: PGEngine | None = None, embeddings=None) -> PGVectorStore:
    return PGVectorStore.create_sync(eng or engine(), embeddings or create_embeddings(), TABLE)


def search(store: PGVectorStore, question: str, k: int = N_PASSAGES, threshold: float = THRESHOLD) -> list[tuple[Document, float]]:
    """Les passages les plus proches de la question, avec leur similarité (1 = identique) ; ceux sous le seuil sont écartés."""
    found = store.similarity_search_with_score(question, k=k)
    return [(d, 1 - dist) for d, dist in found if 1 - dist >= threshold]


def citation(doc: Document) -> dict:
    return {"page": doc.metadata["page"], "title": doc.metadata["title"], "heading": doc.metadata["heading"]}


def docs_middleware(store: PGVectorStore):
    """Avant chaque appel au modèle : chercher dans la documentation la dernière question du client, et ajouter les
    passages trouvés aux consignes. Les sources sont rangées avec la réponse (affichées sous le message)."""
    @wrap_model_call
    def retrieve_docs(request, handler):
        question = next((m.content for m in reversed(request.messages) if m.type == "human" and isinstance(m.content, str)), "")
        hits = search(store, question) if question else []
        context = "\n\n---\n\n".join(d.page_content for d, _ in hits) or "(aucun passage de la documentation ne correspond à cette question)"
        system = f"{request.system_prompt}\n\n{DOCS_PROMPT}\n\nPassages de la documentation de Kixora :\n\n{context}"
        response = handler(request.override(system_message=SystemMessage(system)))
        for m in response.result:
            if m.type == "ai":
                m.additional_kwargs["sources"] = [citation(d) for d, _ in hits]
        return response
    return retrieve_docs
