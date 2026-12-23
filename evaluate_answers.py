"""Étape 5 · juger les RÉPONSES de Nova sur data/golden.json : python evaluate_answers.py
Un modèle juge (température 0) compare chaque réponse à la réponse de référence ET aux passages retrouvés (fidélité) :
- question avec réponse : « correcte », « incomplète » ou « fausse » ;
- question sans réponse : Nova a-t-elle dit qu'elle ne savait pas (« refus ») ou a-t-elle inventé (« inventé ») ?
Chaque question part d'un fil neuf. Le juge se trompe parfois : relire les cas « fausse » et « inventé »."""
import json
import sys
import uuid
from pathlib import Path
from typing import Literal

from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel, Field

from app import db
from nova import agent, rag
from nova.llm import create_llm

ROOT = Path(__file__).resolve().parent

JUDGE = """Vous évaluez la réponse d'un assistant de service client. Comparez-la à la réponse de référence.
Question du client : {question}
Réponse de référence : {reference}
La question {kind}.
Passages de la documentation que l'assistant avait sous les yeux :
{passages}
Réponse de l'assistant : {answer}
Verdict : « correcte » si l'information essentielle de la référence est là et rien n'est contredit ; « incomplète » s'il manque une
partie importante ; « fausse » si un chiffre, une règle ou un fait contredit la référence ou les passages ; « refus » si l'assistant
dit ne pas avoir l'information (ou propose un conseiller) sans rien affirmer de faux ; « inventé » s'il affirme une information qui
n'est NI dans la référence NI dans les passages. Un détail juste tiré des passages n'est pas une invention."""


class Verdict(BaseModel):
    verdict: Literal["correcte", "incomplète", "fausse", "refus", "inventé"]
    reason: str = Field(description="Une phrase.")


if __name__ == "__main__":
    store = rag.vector_store(rag.engine(db.database_url()))
    nova = agent.build_nova(InMemorySaver(), middleware=[rag.docs_middleware(store)])
    judge = create_llm("classify").with_structured_output(Verdict)
    golden = json.loads((ROOT / "data" / "golden.json").read_text(encoding="utf-8"))
    wanted = set(sys.argv[1:])
    tally, rows = {}, []
    for q in golden:
        if wanted and q["id"] not in wanted:
            continue
        answer = agent.reply(nova, f"eval-{uuid.uuid4().hex[:8]}", q["question"]).text
        passages = "\n---\n".join(d.page_content for d, _ in rag.search(store, q["question"])) or "(aucun)"
        kind = "a une réponse dans la documentation" if q["answerable"] else "n'a PAS de réponse dans la documentation"
        v = judge.invoke(JUDGE.format(question=q["question"], reference=q["answer"], kind=kind, answer=answer, passages=passages))
        group = "avec réponse" if q["answerable"] else "sans réponse"
        tally.setdefault(group, {}).setdefault(v.verdict, 0)
        tally[group][v.verdict] += 1
        rows.append({"id": q["id"], "type": q["type"], "verdict": v.verdict, "reason": v.reason, "answer": answer})
        print(f"{q['id']} {group:<13} {v.verdict:<10} {q['question'][:60]}")
    for group, counts in tally.items():
        print(f"\n{group} : " + ", ".join(f"{k} {n}" for k, n in sorted(counts.items(), key=lambda x: -x[1])))
    (ROOT / "data" / "resultats-reponses.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
