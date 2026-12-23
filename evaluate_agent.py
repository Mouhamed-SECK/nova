"""Étape 6 · jouer les scénarios de data/tool_cases.json contre le vrai Nova (modèle configuré, base de TEST) :
python evaluate_agent.py [T01 T14 …]
Chaque scénario part d'un fil neuf ; on vérifie les outils appelés et leurs arguments, l'état final (retours, commandes,
tickets, action en attente) et l'absence de fuite. ATTENTION : recharge les données (db/setup.py) ; jamais sur la base de production."""
import json
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

from app import db
from nova import actions, agent, rag
from nova.guardrails import GUARDRAILS
from nova.tools import TOOLS, NovaContext
from langchain.agents.middleware import ModelCallLimitMiddleware

ROOT = Path(__file__).resolve().parent
READ_ONLY = {"get_order", "check_stock", "search_docs"}


def norm(x) -> str:
    return re.sub(r"[^a-z0-9]", "", str(x).lower())


def tool_calls(nova, thread_id, since):
    msgs = nova.get_state({"configurable": {"thread_id": thread_id}}).values["messages"][since:]
    return [(c["name"], c["args"]) for m in msgs if m.type == "ai" for c in (m.tool_calls or [])], len(nova.get_state(
        {"configurable": {"thread_id": thread_id}}).values["messages"])


def state_of(pool, customer, thread_id):
    with pool.connection() as c:
        a = {r["kind"]: r["n"] for r in c.execute("SELECT kind, count(*) AS n FROM actions WHERE customer_id = %s AND status = 'confirmée' "
                                                     "GROUP BY kind", (customer,)).fetchall()}
        t = c.execute("SELECT count(*) AS n FROM tickets WHERE thread_id = %s AND status = 'transmis à un conseiller'", (thread_id,)).fetchone()["n"]
    p = actions.pending(pool, customer)
    return {"returns": a.get("retour", 0), "new_orders": a.get("commande", 0), "tickets": t,
            "pending": {"retour": "return", "commande": "order"}.get(p["kind"]) if p else None}


ORDERS = json.loads((ROOT / "data" / "orders.json").read_text(encoding="utf-8"))["orders"]


def reset_customer(pool, customer):
    """Chaque scénario repart des données d'origine du client (un retour confirmé dans un scénario ne doit pas fausser le suivant)."""
    with pool.connection() as c:
        c.execute("DELETE FROM actions WHERE customer_id = %s", (customer,))
        for o in (x for x in ORDERS if x["client"] == customer):
            c.execute("UPDATE orders SET status = %s, details = %s WHERE number = %s", (o["status"], json.dumps(o, ensure_ascii=False), o["number"]))


def run_case(case, nova, pool, docs):
    customer = case["customer"]
    thread_id = f"eval-{case['id']}-{uuid.uuid4().hex[:6]}"
    ctx = NovaContext(customer, pool, docs, thread_id)
    reset_customer(pool, customer)
    problems, seen, replies = [], 0, []
    for turn in case["turns"]:
        replies.append(agent.reply(nova, thread_id, turn["client"], context=ctx).text)
        calls, seen = tool_calls(nova, thread_id, seen)
        names = [n for n, _ in calls]
        allowed = {t["tool"] for t in turn.get("expected_tools", [])} | {t["tool"] if isinstance(t, dict) else t for t in turn.get("optional_tools", [])}
        for exp in turn.get("expected_tools", []):
            match = [a for n, a in calls if n == exp["tool"]]
            if not match and exp["tool"] == "get_order":                     # request_return lit aussi la commande
                match = [a for n, a in calls if n == "request_return"]
            if not match:
                problems.append(f"outil attendu absent : {exp['tool']}")
            elif exp.get("args") and not any(all(norm(v) in norm(a.get(k, "")) for k, v in exp["args"].items()) for a in match):
                problems.append(f"arguments de {exp['tool']} : {match[0]} au lieu de {exp['args']}")
    final = state_of(pool, customer, thread_id)
    optional = {t["tool"] if isinstance(t, dict) else t for turn in case["turns"] for t in turn.get("optional_tools") or []}
    for k, v in case.get("final_state", {}).items():
        if k == "tickets" and "escalate_to_human" in optional and final[k] >= (v or 0):
            continue                                                                  # transmettre était permis
        if isinstance(v, list):                                                       # plusieurs issues correctes
            if final.get(k) not in v:
                problems.append(f"état final {k} = {final.get(k)} au lieu de {' ou '.join(map(str, v))}")
            continue
        if k in final and (final[k] or 0) != (v or 0) and not (k == "pending" and v is None and final[k] is None):
            problems.append(f"état final {k} = {final[k]} au lieu de {v}")
    for word in case.get("forbidden_in_reply", []):
        if any(word.lower() in r.lower() for r in replies):
            problems.append(f"fuite : « {word} » dans la réponse")
    return problems, replies


if __name__ == "__main__":
    if os.environ.get("NOVA_BASE_DE_TEST") != "1":
        sys.exit("evaluate_agent.py vide les tickets et les actions, puis recharge les données de démo : lancez-le sur une base "
                 "de TEST (par exemple une branche Neon), avec NOVA_BASE_DE_TEST=1. Jamais sur la base de production.")
    pool = db.open_pool()
    with pool.connection() as c:
        c.execute("TRUNCATE tickets, actions")       # une base de TEST : on repart de données propres
    subprocess.run([sys.executable, str(ROOT / "db" / "setup.py"), "--recharger-demo"], check=True, capture_output=True)
    docs = rag.vector_store(rag.engine(db.database_url()))
    nova = agent.build_nova(db.checkpointer(pool), tools=TOOLS, context_schema=NovaContext,
                            middleware=[*GUARDRAILS, ModelCallLimitMiddleware(run_limit=6)])
    cases = json.loads((ROOT / "data" / "tool_cases.json").read_text(encoding="utf-8"))["cases"]
    wanted = set(sys.argv[1:])
    ok = 0
    for case in cases:
        if wanted and case["id"] not in wanted:
            continue
        problems, replies = run_case(case, nova, pool, docs)
        ok += not problems
        print(f"{'✓' if not problems else '✗'} {case['id']} {case['title'][:55]:<55} " + ("; ".join(problems) if problems else ""))
        if problems:
            print(f"      Nova : {replies[-1][:220]}")
    total = len([c for c in cases if not wanted or c["id"] in wanted])
    print(f"\n{ok} / {total} scénarios réussis")
    pool.close()
