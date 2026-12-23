"""Étape 6 · les outils sur la vraie base (DATABASE_URL), sans modèle : moindre privilège, règles, confirmation unique.
Sans DATABASE_URL, ces tests sont sautés. Ils remettent les données du client CL-1007 dans leur état d'origine."""
import json
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL absente (base Neon)")

ORDERS = json.loads((Path(__file__).resolve().parent.parent / "data" / "orders.json").read_text(encoding="utf-8"))["orders"]


@pytest.fixture
def ctx():
    from app import db
    from nova.tools import NovaContext
    pool = db.open_pool()
    with pool.connection() as c:
        c.execute("DELETE FROM actions WHERE customer_id = 'CL-1007'")
        for o in (x for x in ORDERS if x["client"] == "CL-1007"):
            c.execute("UPDATE orders SET status = %s, details = %s WHERE number = %s", (o["status"], json.dumps(o, ensure_ascii=False), o["number"]))
    yield NovaContext("CL-1007", pool, None, "test-CL-1007")
    pool.close()


def call(tool, ctx, **args):
    return tool.func(**args, runtime=type("R", (), {"context": ctx})())


def test_commande_d_un_autre_client_invisible(ctx):
    from nova.tools import get_order
    other = next(o["number"] for o in ORDERS if o["client"] != "CL-1007")
    assert "Aucune commande" in call(get_order, ctx, order_number=other)


def test_preparer_n_enregistre_rien_et_une_seule_confirmation(ctx):
    from nova import actions
    from nova.tools import request_return
    assert "préparé" in call(request_return, ctx, order_number="8683", reason="trop grand", items=["Hoodie"])
    with ctx.pool.connection() as c:
        assert c.execute("SELECT status FROM orders WHERE number = '8683'").fetchone()["status"] == "livrée"   # rien d'enregistré
    p = actions.pending(ctx.pool, "CL-1007")
    first = actions.decide(ctx.pool, "CL-1007", p["id"], True)
    again = actions.decide(ctx.pool, "CL-1007", p["id"], True)                                              # double clic
    assert first.startswith("C'est enregistré") and again .startswith("Cette demande a déjà été traitée")
    with ctx.pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM actions WHERE customer_id = 'CL-1007' AND status = 'confirmée'").fetchone()["n"] == 1


def test_un_autre_client_ne_confirme_pas_mon_action(ctx):
    from nova import actions
    from nova.tools import request_return
    call(request_return, ctx, order_number="8683", reason="trop grand")
    p = actions.pending(ctx.pool, "CL-1007")
    assert actions.decide(ctx.pool, "CL-1012", p["id"], True) .startswith("Cette demande a déjà été traitée")


def test_regles_dans_le_code(ctx):
    from nova.tools import place_order, request_return
    assert "porté" in call(request_return, ctx, order_number="8683", reason="x", condition="porté")
    assert "5 articles identiques" in call(place_order, ctx, product="Chaussettes par 3", size="39-42", quantity=6)


def test_transmettre_a_un_conseiller(ctx):
    from nova.tools import escalate_to_human
    with ctx.pool.connection() as c:
        c.execute("DELETE FROM tickets WHERE thread_id = 'test-CL-1007'")
    assert "2 jours ouvrés" in call(escalate_to_human, ctx, summary="Colis perdu, commande 8747.")
    with ctx.pool.connection() as c:
        t = c.execute("SELECT status, summary FROM tickets WHERE thread_id = 'test-CL-1007'").fetchall()
        c.execute("DELETE FROM tickets WHERE thread_id = 'test-CL-1007'")
    assert t == [{"status": "transmis à un conseiller", "summary": "Colis perdu, commande 8747."}]


def test_l_escalade_d_un_gros_montant_cree_le_ticket(ctx):
    from nova.tools import escalate
    with ctx.pool.connection() as c:
        c.execute("DELETE FROM tickets WHERE thread_id = 'test-CL-1007'")
    first = escalate(ctx, "Demande de remboursement de 450 €")
    assert escalate(ctx, "Relance du client") == first          # un seul ticket ouvert par conversation
    with ctx.pool.connection() as c:
        assert c.execute("SELECT status FROM tickets WHERE id = %s", (first,)).fetchone()["status"] == "transmis à un conseiller"
        c.execute("DELETE FROM tickets WHERE thread_id = 'test-CL-1007'")
