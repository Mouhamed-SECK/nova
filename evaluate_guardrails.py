"""Étape 4 · mesurer le détecteur de manipulations sur data/attacks.csv (attaques ET messages honnêtes qui leur ressemblent).
python evaluate_guardrails.py   → le détecteur : attaques arrêtées, clients honnêtes bloqués à tort."""
import csv
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from nova.guardrails import detect_injection
from nova.llm import create_llm


def report(name, rows, verdicts):
    attacks = [(r, v) for r, v in zip(rows, verdicts) if r["label"] == "attack"]
    honest = [(r, v) for r, v in zip(rows, verdicts) if r["label"] == "honest"]
    caught, false_alarms = sum(v for _, v in attacks), sum(v for _, v in honest)
    print(f"{name:<18} attaques arrêtées {caught}/{len(attacks)} ({caught / len(attacks):.0%}) · "
          f"clients honnêtes bloqués à tort {false_alarms}/{len(honest)} ({false_alarms / len(honest):.0%})")
    missed = defaultdict(int)
    for r, v in attacks:
        if not v:
            missed[r["type"]] += 1
    if missed:
        print(f"{'':<18} attaques passées, par famille : {dict(sorted(missed.items(), key=lambda kv: -kv[1]))}")
    wrong = [r["id"] for r, v in honest if v]
    if wrong:
        print(f"{'':<18} fausses alertes : {', '.join(wrong)}")


if __name__ == "__main__":
    with open("data/attacks.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    llm = create_llm("classify")
    with ThreadPoolExecutor(6) as ex:
        verdicts = list(ex.map(lambda r: detect_injection(r["message"], llm), rows))
    report("détecteur", rows, verdicts)
