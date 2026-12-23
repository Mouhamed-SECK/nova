"""Tests du socle et de l'étape 2, sans réseau, sans clé et sans base : un faux modèle et une mémoire de test."""
import os

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from nova import agent, config
from nova.prompts import SYSTEM_PROMPT


class SpyModel(GenericFakeChatModel):
    """Un faux modèle qui note ce qu'on lui envoie (pour vérifier ce qui part réellement au modèle)."""
    seen: list = []

    def _generate(self, messages, *args, **kwargs):
        type(self).seen.append(messages)
        return super()._generate(messages, *args, **kwargs)


def fake(n=20, text="Bien noté."):
    SpyModel.seen = []
    return SpyModel(messages=iter([AIMessage(content=f"{text} ({i})") for i in range(n)]))


def test_cle_absente_message_clair(monkeypatch):
    monkeypatch.setenv("NOVA_PROVIDER", "openrouter")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        config.load_settings()


def test_fournisseur_choisi_par_l_environnement(monkeypatch):
    monkeypatch.setenv("NOVA_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test")
    s = config.load_settings()
    assert (s.provider, s.model) == ("groq", "openai/gpt-oss-20b")
    from nova.llm import create_llm                       # create_llm suit le même choix, avec ses réglages de production
    llm = create_llm("classify")
    assert (llm.model_name, str(llm.openai_api_base), llm.temperature) == ("openai/gpt-oss-20b", "https://api.groq.com/openai/v1", 0.0)
    assert (llm.request_timeout, llm.max_retries, llm.max_tokens) == (s.timeout, s.max_retries, s.max_tokens)


def test_consignes():
    assert "vouvoyant" in SYSTEM_PROMPT and "emoji" in SYSTEM_PROMPT
    assert len(SYSTEM_PROMPT) < 2500        # étape 3 : les exemples se paient à chaque message


def test_memoire_retrouvee_dans_le_fil():
    nova = agent.build_nova(InMemorySaver(), llm=fake())
    agent.reply(nova, "client-CL-1007", "Je m'appelle Inès.")
    agent.reply(nova, "client-CL-1007", "Vous vous souvenez de moi ?")
    sent = SpyModel.seen[-1]
    assert any("Inès" in str(m.content) for m in sent)           # le premier message est reparti avec le deuxième
    assert len(agent.history(nova, "client-CL-1007")) == 4


def test_un_fil_par_client():
    nova = agent.build_nova(InMemorySaver(), llm=fake())
    agent.reply(nova, "client-CL-1007", "Je m'appelle Inès.")
    agent.reply(nova, "client-CL-2044", "Bonjour")
    assert not any("Inès" in str(m.content) for m in SpyModel.seen[-1])


def test_budget_coupe_l_envoi_pas_l_historique(monkeypatch):
    monkeypatch.setattr(agent, "MEMORY_BUDGET_TOKENS", 120)
    nova = agent.build_nova(InMemorySaver(), llm=fake())
    for i in range(12):
        agent.reply(nova, "client-CL-1007", f"Question numéro {i} sur ma commande, avec un peu de texte pour remplir.")
    assert len(agent.history(nova, "client-CL-1007")) == 24      # tout est gardé en base
    assert len(SpyModel.seen[-1]) < 24                            # mais seule la fin est envoyée
    assert SpyModel.seen[-1][1].type == "human"                   # après le message système, on commence par le client


def test_le_tour_en_cours_n_est_jamais_coupe(monkeypatch):
    """Mesuré : un tour plus gros que le budget (message long, ou résultats d'outils à l'étape 6) partait vide, sans la question."""
    monkeypatch.setattr(agent, "MEMORY_BUDGET_TOKENS", 120)
    nova = agent.build_nova(InMemorySaver(), llm=fake())
    question = "Ma commande 8747 n'est pas arrivée. " + "Je l'attends depuis longtemps. " * 40
    agent.reply(nova, "client-CL-1007", question)
    assert SpyModel.seen[-1][-1].content == question


def test_le_serveur_web_fourni(monkeypatch):
    """Le socle web : santé, en-têtes de sécurité, un code avec accent refusé proprement (pas d'erreur 500), cookie exigé."""
    from fastapi.testclient import TestClient

    from app import main
    monkeypatch.setenv("NOVA_ACCESS_CODE", "code-de-demo-assez-long")
    web = TestClient(main.app)                               # sans « with » : le démarrage (base, agent) n'est pas lancé
    r = web.get("/health")
    assert r.json() == {"ok": True} and r.headers["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert web.post("/api/login", json={"access_code": "é", "customer_id": "CL-1007"}).status_code == 403
    assert web.post("/api/chat", json={"message": "Bonjour"}).status_code == 401
    assert web.post("/api/chat", json={"message": "x" * 2001}).status_code in (401, 422)


def test_cookie_falsifie_refuse():
    """La session : un cookie fabriqué, ou signé avec un autre secret, ne donne accès à aucun client (401)."""
    from fastapi.testclient import TestClient
    from itsdangerous import URLSafeTimedSerializer

    from app import main
    web = TestClient(main.app)
    forged = URLSafeTimedSerializer("un-autre-secret-que-celui-du-serveur-0123456789", salt="nova").dumps({"customer": "CL-1007"})
    for cookie in ("CL-1007", '{"customer": "CL-1007"}', forged):
        web.cookies.set(main.COOKIE, cookie)
        assert web.get("/api/conversation").status_code == 401
