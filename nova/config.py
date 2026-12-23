"""Configuration de Nova, lue dans l'environnement (jamais de clé dans le code).

Le fournisseur et le modèle se changent sans toucher au code :
- par défaut, GPT-6 Luna via OpenRouter (mesuré le 02/12/2026 sur les évaluations de Nova : le meilleur rapport qualité/prix) ;
- en gratuit, gpt-oss-20b chez Groq : NOVA_PROVIDER=groq ;
- Claude : NOVA_PROVIDER=anthropic, NOVA_MODEL=claude-haiku-5-5 ; tout autre fournisseur compatible OpenAI : NOVA_PROVIDER=openai-compatible.
"""
import os
from dataclasses import dataclass

PROVIDERS = {
    #               variable de la clé       modèle par défaut          adresse (fournisseurs compatibles OpenAI)
    "openrouter":  ("OPENROUTER_API_KEY", "openai/gpt-6-luna",       "https://openrouter.ai/api/v1"),
    "groq":        ("GROQ_API_KEY",       "openai/gpt-oss-20b",      None),
    "anthropic":   ("ANTHROPIC_API_KEY",  "claude-haiku-5-5",        None),
    "openai":      ("OPENAI_API_KEY",     "gpt-6-luna",              None),
    "openai-compatible": ("NOVA_API_KEY", None,                      None),   # NOVA_BASE_URL obligatoire
}

# Une température par tâche : un peu de liberté pour discuter, aucune pour classer ou agir.
TEMPERATURES = {"chat": 0.4, "classify": 0.0, "act": 0.0}


@dataclass(frozen=True)
class Settings:
    provider: str
    model: str
    api_key: str
    base_url: str | None
    timeout: int = 20            # secondes : on n'attend jamais indéfiniment un fournisseur
    max_retries: int = 1         # une erreur passagère (réseau, 429, 5xx) : un nouvel essai, pas plus (le client attend)
    max_tokens: int = 700        # une réponse de service client tient en quelques phrases : plafond de coût par appel


def load_settings(prefix: str = "NOVA") -> Settings:
    """Lit le fournisseur, le modèle et la clé dans l'environnement ; message clair si quelque chose manque.
    prefix="NOVA_FALLBACK" : le fournisseur de secours (étape 7), réglé de la même façon."""
    provider = os.environ.get(f"{prefix}_PROVIDER", "openrouter")
    if provider not in PROVIDERS:
        raise RuntimeError(f"NOVA_PROVIDER={provider!r} inconnu : choisissez parmi {', '.join(PROVIDERS)}.")
    key_name, default_model, base_url = PROVIDERS[provider]
    api_key = os.environ.get(key_name)
    if not api_key:
        raise RuntimeError(f"La clé {key_name} est absente de l'environnement (fournisseur {provider}) : "
                           "rangez-la dans le fichier .env (jamais dans le code), ou dans les Secrets de Colab.")
    model = os.environ.get(f"{prefix}_MODEL") or default_model
    if provider == "openai-compatible":
        base_url = os.environ.get("NOVA_BASE_URL")
        if not (model and base_url):
            raise RuntimeError("Avec NOVA_PROVIDER=openai-compatible, renseignez NOVA_MODEL et NOVA_BASE_URL.")
    return Settings(provider, model, api_key, base_url)


# ---------- La mémoire ----------
MEMORY_BUDGET_TOKENS = 2000      # ce qui part au modèle à chaque tour ; l'historique complet reste en base

# ---------- Les embeddings (étape 5) ----------
# Choisis sur notre documentation et nos 71 questions (compare_embeddings.py, 06/12) : Gemini Embedding 001 place le bon passage
# en tête pour 82 % des questions, contre 59 % pour bge-m3, le modèle du lab. Réduit à 768 nombres par vecteur (même résultat
# qu'à 3 072) : la table reste petite, et pgvector pourra l'indexer quand la documentation grossira (2 000 au plus).
# Comme pour le LLM, tout se change dans l'environnement, pas dans le code : NOVA_EMBEDDINGS (le fournisseur), NOVA_EMBEDDING_MODEL
# et NOVA_EMBEDDING_SIZE (le modèle et la taille de ses vecteurs). Par défaut via OpenRouter (la même clé que le modèle) ;
# version gratuite : bge-m3 chez OVHcloud AI Endpoints, sans clé. Après un changement : python ingest.py --recreer.
EMBEDDING_PROVIDERS = {
    #               adresse                                              modèle par défaut               variable de la clé    taille
    "openrouter": ("https://openrouter.ai/api/v1",                      "google/gemini-embedding-001", "OPENROUTER_API_KEY", 768),
    "ovhcloud":   ("https://oai.endpoints.kepler.ai.cloud.ovh.net/v1",  "bge-m3",                      None,                 1024),
}


def embedding_settings():
    """(fournisseur, adresse, modèle, variable de la clé, taille des vecteurs), lus dans l'environnement."""
    provider = os.environ.get("NOVA_EMBEDDINGS", "openrouter" if os.environ.get("OPENROUTER_API_KEY") else "ovhcloud")
    if provider not in EMBEDDING_PROVIDERS:
        raise RuntimeError(f"NOVA_EMBEDDINGS={provider!r} inconnu : choisissez parmi {', '.join(EMBEDDING_PROVIDERS)}.")
    base_url, model, key_name, size = EMBEDDING_PROVIDERS[provider]
    model = os.environ.get("NOVA_EMBEDDING_MODEL") or model
    size = int(os.environ.get("NOVA_EMBEDDING_SIZE") or size)
    return provider, base_url, model, key_name, size
