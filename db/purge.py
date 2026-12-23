"""Étape 7 · la durée de conservation (RGPD) : efface ce qui est plus vieux que NOVA_RETENTION_DAYS jours (90 par défaut).
Les conversations inactives, les actions décidées ou expirées, les tickets résolus et les compteurs de messages.
Usage : python db/purge.py   (une fois par jour : à la main, ou par un Cloud Run job déclenché par Cloud Scheduler)
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db  # noqa: E402

DAYS = int(os.environ.get("NOVA_RETENTION_DAYS", "90"))

if __name__ == "__main__":
    pool = db.open_pool(max_size=1)
    with pool.connection() as conn:
        old = [r["thread_id"] for r in conn.execute(
            "SELECT thread_id FROM checkpoints GROUP BY thread_id "
            "HAVING max((checkpoint->>'ts')::timestamptz) < now() - make_interval(days => %s)", (DAYS,))]
    saver = db.checkpointer(pool)
    for thread_id in old:
        saver.delete_thread(thread_id)          # le fil, ses étapes et ses messages
    with pool.connection() as conn:
        a = conn.execute("DELETE FROM actions WHERE status <> 'préparée' AND created_at < now() - make_interval(days => %s)", (DAYS,)).rowcount
        t = conn.execute("DELETE FROM tickets WHERE status = 'résolu' AND created_at < now() - make_interval(days => %s)", (DAYS,)).rowcount
        u = conn.execute("DELETE FROM usage WHERE day < current_date - %s", (DAYS,)).rowcount
    print(f"Plus de {DAYS} jours : {len(old)} conversations, {a} actions, {t} tickets résolus, {u} compteurs effacés.")
    pool.close()
