"""Réglages communs des tests : un secret de session de test (le serveur refuse de démarrer sans secret)."""
import os

os.environ.setdefault("NOVA_SESSION_SECRET", "secret-de-test-uniquement-pour-pytest-0123456789")
