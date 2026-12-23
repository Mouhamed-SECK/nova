"""Étape 3 · mesurer le conseiller de pointure sur data/size_cases.json (33 demandes, la réponse attendue d'après le guide des tailles).
python evaluate_sizing.py [--fois 2]   → pointures justes, questions posées quand il le fallait, et le pire défaut : une pointure fausse
donnée sans hésiter. Avec le vrai modèle (payant : quatre appels par demande)."""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from nova.sizing import size_advice

CASES = json.load(open(Path(__file__).parent / "data" / "size_cases.json", encoding="utf-8"))["cases"]


def run(case):
    started = time.monotonic()
    try:
        a = size_advice(case["messages"])
        got = a.size if a.kind == "advice" else "question"
    except Exception as error:             # une panne compte comme une erreur, pas comme un conseil
        got = f"erreur ({type(error).__name__})"
    return case, got, time.monotonic() - started


if __name__ == "__main__":
    times = int(sys.argv[sys.argv.index("--fois") + 1]) if "--fois" in sys.argv else 1
    with ThreadPoolExecutor(4) as ex:
        rows = list(ex.map(run, CASES * times))
    sizes = [(c, g) for c, g, _ in rows if c["expected"] != "question"]
    questions = [(c, g) for c, g, _ in rows if c["expected"] == "question"]
    right = sum(g == c["expected"] for c, g in sizes)
    wrong = [(c, g) for c, g in sizes if g not in (c["expected"], "question")]
    asked = sum(g == "question" for c, g in questions)
    print(f"{len(CASES)} demandes × {times} · pointures justes {right}/{len(sizes)} ({right / len(sizes):.0%}) · "
          f"une question au lieu d'une pointure {sum(g == 'question' for _, g in sizes)} · questions attendues posées {asked}/{len(questions)}")
    print(f"pointures fausses données sans hésiter : {len(wrong)}/{len(sizes)}")
    for c, g in wrong:
        print(f"  {c['id']} · « {' / '.join(c['messages'])} » → {g} (attendu : {c['expected']})")
    print(f"temps moyen par demande : {sum(t for *_, t in rows) / len(rows):.1f} s")
