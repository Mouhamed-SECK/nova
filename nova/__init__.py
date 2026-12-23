"""Nova, l'assistant du service client de Kixora (marque fictive)."""
from pathlib import Path

from dotenv import load_dotenv

# Les variables du fichier .env, s'il existe (en local). Celles déjà dans l'environnement gardent la priorité (Cloud Run, Colab).
load_dotenv(Path(__file__).resolve().parent.parent / ".env")
