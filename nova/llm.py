"""Le point unique où Nova crée son modèle : changer de fournisseur = changer l'environnement, pas le code."""
import os

from langchain_openai import ChatOpenAI

from nova.config import TEMPERATURES, load_settings

# Tous ces fournisseurs exposent une API compatible OpenAI : une seule bibliothèque, une seule façon d'appeler.
BASE_URLS = {"groq": "https://api.groq.com/openai/v1", "anthropic": "https://api.anthropic.com/v1/", "openai": None}


def create_llm(task: str = "chat"):
    """Le modèle de Nova pour une tâche (« chat », « classify », « act »), avec délai maximal, nouveaux essais et plafond de tokens."""
    raise NotImplementedError("Étape 2 · à vous : load_settings(), puis ChatOpenAI avec le modèle, la clé, l'adresse du fournisseur, la température de la tâche, le délai, les nouveaux essais et le plafond de tokens")
