"""Crée (ou met à jour sans rien casser) la base de Nova : le schéma, les tables de la mémoire, et les données de démonstration.

Usage : python db/setup.py                    schéma à jour ; données de démo chargées seulement si la base est vide
        python db/setup.py --recharger-demo   remet les données de démo à zéro (refusé s'il y a déjà des tickets ou des actions)
Adresse DIRECTE de la base : DATABASE_URL_DIRECT, sinon DATABASE_URL. Rejouable : à relancer à chaque étape, et avant chaque déploiement.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402


def activity(conn) -> int:
    """Le nombre de lignes écrites par l'application (tickets, actions) : une base qui a servi n'est jamais remise à zéro."""
    n = 0
    for table in ("tickets", "actions"):
        if conn.execute("SELECT to_regclass(%s) AS t", (table,)).fetchone()["t"]:
            n += conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
    return n


def load_data(conn):
    """Charge les clients et les commandes de démonstration de data/ (générés par data/generate_data.py) : on remplace tout."""
    customers = json.loads((ROOT / "data" / "customers.json").read_text(encoding="utf-8"))["customers"]
    orders = json.loads((ROOT / "data" / "orders.json").read_text(encoding="utf-8"))["orders"]
    with conn.transaction():
        conn.execute("TRUNCATE orders, customers CASCADE")
        for seq in ("return_number", "order_number"):          # étape 6 : la démo repart de RET-4901 et de la commande 9001
            if conn.execute("SELECT to_regclass(%s) AS s", (seq,)).fetchone()["s"]:
                conn.execute(f"ALTER SEQUENCE {seq} RESTART")
        for c in customers:
            conn.execute("INSERT INTO customers (id, first_name, last_name, email, city, country, club_points, created_at, details) "
                         "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                         (c["id"], c["first_name"], c["name"], c["email"], c["address"]["city"], c["address"]["country"],
                          c.get("kix_club_points", 0), c["created"], json.dumps(c, ensure_ascii=False)))
        for o in orders:
            conn.execute("INSERT INTO orders (number, customer_id, placed_at, status, carrier, tracking, delivery_due, delivered_at, "
                         "payment, total_eur, items, events, details) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                         (o["number"], o["client"], f"{o['order_date']} {o.get('order_time') or '12:00'}+01", o["status"], o.get("carrier"),
                          o.get("tracking_number"), o.get("estimated_delivery_date"), o.get("delivery_date"), o["payment"]["method"],
                          o["total"], json.dumps(o["items"], ensure_ascii=False), json.dumps(o.get("tracking_events", []), ensure_ascii=False),
                          json.dumps(o, ensure_ascii=False)))
    return len(customers), len(orders)


if __name__ == "__main__":
    pool = db.open_pool(direct=True, max_size=1)
    with pool.connection() as conn:
        conn.execute((ROOT / "db" / "schema.sql").read_text(encoding="utf-8"))
    db.checkpointer(pool).setup()                       # les tables de la mémoire (LangGraph)
    print("Schéma et mémoire prêts.")
    with pool.connection() as conn:
        empty = conn.execute("SELECT count(*) AS n FROM customers").fetchone()["n"] == 0
        if "--recharger-demo" in sys.argv and activity(conn):
            sys.exit("Refusé : la base contient déjà des tickets ou des actions (une base qui a servi). Rien n'a été effacé.")
        if empty or "--recharger-demo" in sys.argv:
            n_c, n_o = load_data(conn)
            print(f"Données de démonstration chargées : {n_c} clients, {n_o} commandes.")
        else:
            print("Données déjà présentes : rien n'a été touché.")
    pool.close()
