"""Étape 5 · mesurer la recherche sur data/golden.json (71 questions écrites à partir de la documentation) :
python evaluate_search.py
- questions qui ont une réponse : le bon passage est-il dans les k premiers (rappel@k) ? à quel rang (MRR) ?
- questions sans réponse : la recherche renvoie-t-elle bien « rien » sous le seuil ?
On cherche une seule fois les 10 meilleurs passages, puis on rejoue chaque seuil et chaque k sans rappeler le modèle d'embedding."""
import json
from pathlib import Path

from app import db
from nova import rag

ROOT = Path(__file__).resolve().parent


def key(page, heading):
    return (page, heading.strip().lower())


if __name__ == "__main__":
    store = rag.vector_store(rag.engine(db.database_url()))
    golden = json.loads((ROOT / "data" / "golden.json").read_text(encoding="utf-8"))
    runs = []
    for q in golden:
        hits = [(key(d.metadata["page"], d.metadata["heading"]), s) for d, s in rag.search(store, q["question"], k=10, threshold=0)]
        good = {key(s["page"], s["heading"]) for s in q["sources"] + q.get("also_in", [])}
        runs.append((q, hits, good))

    print(f"{'seuil':>6} {'k':>2}  rappel@k  MRR   sans réponse rejetées   avec réponse perdues")
    for threshold in (0.50, 0.55, 0.60, 0.65, 0.70, 0.75):
        for k in (3, 5):
            found = rank_sum = rejected = lost = n_ans = n_no = 0
            for q, hits, good in runs:
                kept = [h for h, s in hits if s >= threshold][:k]
                if q["answerable"]:
                    n_ans += 1
                    lost += not kept
                    ranks = [i + 1 for i, h in enumerate(kept) if h in good]
                    found += bool(ranks)
                    rank_sum += 1 / ranks[0] if ranks else 0
                else:
                    n_no += 1
                    rejected += not kept
            print(f"{threshold:>6.2f} {k:>2}  {found / n_ans:>7.0%}  {rank_sum / n_ans:.2f}   {rejected:>3} / {n_no:<14} {lost:>3} / {n_ans}")

    print(f"\nManqués au seuil actuel (k = {rag.N_PASSAGES}) :")
    for q, hits, good in runs:
        kept = [h for h, s in hits if s >= rag.THRESHOLD][:rag.N_PASSAGES]
        if q["answerable"] and not any(h in good for h in kept):
            print(f"  {q['id']} {q['question'][:70]:<70} meilleur : {hits[0][0][1][:40]} ({hits[0][1]:.2f})")
    print("\nScores des questions sans réponse (meilleur passage) :")
    print("  " + ", ".join(f"{q['id']} {hits[0][1]:.2f}" for q, hits, _ in runs if not q["answerable"]))
