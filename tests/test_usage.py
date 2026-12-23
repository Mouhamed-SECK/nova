"""Étape 7 · le plafond de messages par client et par jour, sur la vraie base (DATABASE_URL), sans modèle."""
import os

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL absente (base Neon)")


def test_au_dela_du_plafond_le_serveur_refuse(monkeypatch):
    monkeypatch.setenv("NOVA_SECURE_COOKIE", "0")
    from fastapi import HTTPException

    from app import db, main
    main.app.state.pool = pool = db.open_pool()
    monkeypatch.setattr(main, "DAILY_LIMIT", 3)
    with pool.connection() as c:
        c.execute("DELETE FROM usage WHERE customer_id = 'CL-1044'")
    for _ in range(3):
        main.count_message("CL-1044")                       # 3 messages : acceptés
    with pytest.raises(HTTPException) as refused:
        main.count_message("CL-1044")                       # le 4e : refusé
    assert refused.value.status_code == 429
    with pool.connection() as c:
        c.execute("DELETE FROM usage WHERE customer_id = 'CL-1044'")
    pool.close()
