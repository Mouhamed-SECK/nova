"""Le point unique où Nova crée son modèle : changer de fournisseur = changer l'environnement, pas le code."""
import os

from langchain_openai import ChatOpenAI

from nova.config import TEMPERATURES, load_settings

# Tous ces fournisseurs exposent une API compatible OpenAI : une seule bibliothèque, une seule façon d'appeler.
BASE_URLS = {"groq": "https://api.groq.com/openai/v1", "anthropic": "https://api.anthropic.com/v1/", "openai": None}


def create_llm(task: str = "chat"):
    """Le modèle de Nova pour une tâche (« chat », « classify », « act »), avec délai maximal, nouveaux essais et plafond de tokens."""
    s = load_settings()
    base_url = s.base_url or BASE_URLS.get(s.provider)
    extra = {"reasoning": {"effort": "low"}} if s.provider == "openrouter" else None   # réflexion courte : moins de tokens, moins d'attente
    return ChatOpenAI(model=s.model, api_key=s.api_key, base_url=base_url, temperature=TEMPERATURES[task],
                      timeout=s.timeout, max_retries=s.max_retries, max_tokens=s.max_tokens, extra_body=extra)


def create_fallback_llm(task: str = "chat"):
    """Étape 7 · le modèle de secours (NOVA_FALLBACK_PROVIDER, NOVA_FALLBACK_MODEL), ou None s'il n'est pas configuré :
    si le premier fournisseur tombe ou refuse (panne, quota), l'agent bascule sur celui-ci pour cet appel."""
    if not os.environ.get("NOVA_FALLBACK_PROVIDER"):
        return None
    s = load_settings("NOVA_FALLBACK")
    return ChatOpenAI(model=s.model, api_key=s.api_key, base_url=s.base_url or BASE_URLS.get(s.provider), temperature=TEMPERATURES[task],
                      timeout=s.timeout, max_retries=s.max_retries, max_tokens=s.max_tokens)
