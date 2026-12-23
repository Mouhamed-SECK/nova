"""La base PostgreSQL de Nova (Neon en production) : un pool de connexions et la mémoire des conversations.

DATABASE_URL : l'adresse « poolée » de Neon (PgBouncer, mode transaction) pour l'application.
DATABASE_URL_DIRECT : l'adresse directe, pour créer le schéma et les tables de la mémoire (db/setup.py).
"""
import os

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

# Réglages exigés par le checkpointer de LangGraph, et par PgBouncer en mode transaction (pas de requêtes préparées).
POOL_KWARGS = {"autocommit": True, "row_factory": dict_row, "prepare_threshold": None}


def database_url(direct: bool = False) -> str:
    url = os.environ.get("DATABASE_URL_DIRECT" if direct else "DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL est absente de l'environnement : collez l'adresse de votre base Neon dans le fichier .env.")
    return url


def open_pool(direct: bool = False, max_size: int | None = None) -> ConnectionPool:
    """Un pool de connexions partagé par toutes les requêtes.
    check : chaque connexion est testée avant d'être prêtée (Neon coupe les connexions quand il se met en veille) ;
    max_idle : une connexion inutilisée depuis 4 minutes est refermée avant que Neon ne le fasse."""
    size = max_size or int(os.environ.get("NOVA_DB_POOL_SIZE", "10"))   # ≥ la concurrence d'une instance Cloud Run (--concurrency)
    return ConnectionPool(database_url(direct), min_size=1, max_size=size, kwargs=POOL_KWARGS, open=True,
                          check=ConnectionPool.check_connection, max_idle=240, timeout=10)


def checkpointer(pool: ConnectionPool) -> PostgresSaver:
    return PostgresSaver(pool)


def customer_exists(pool: ConnectionPool, customer_id: str) -> bool:
    with pool.connection() as c:
        return c.execute("SELECT 1 FROM customers WHERE id = %s", (customer_id,)).fetchone() is not None


def customer_name(pool: ConnectionPool, customer_id: str) -> str | None:
    with pool.connection() as c:
        row = c.execute("SELECT first_name FROM customers WHERE id = %s", (customer_id,)).fetchone()
    return row["first_name"] if row else None
