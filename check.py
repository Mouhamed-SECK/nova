"""Vérifie votre Nova à cette étape : python check.py            (tests sans modèle, gratuits)
                                      python check.py --vrai-modele   (en plus : les mesures avec votre modèle, payantes)"""
import re
import subprocess
import sys
from pathlib import Path

STEP = 5
ROOT = Path(__file__).resolve().parent
KEYS = re.compile(r"sk-or-v1-[0-9a-f]{20,}|gsk_[A-Za-z0-9]{20,}|sk-ant-[A-Za-z0-9-]{20,}|sk-proj-[A-Za-z0-9_-]{20,}")


def main():
    ok = True
    leaks = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*") if p.is_file() and p.suffix in (".py", ".js", ".html", ".json", ".md", ".toml")
             and "__pycache__" not in p.parts and KEYS.search(p.read_text(encoding="utf-8", errors="ignore"))]
    print("✓ aucune clé dans le code" if not leaks else f"✗ une clé est écrite dans : {', '.join(leaks)} (elle va dans .env)")
    ok &= not leaks
    tests = subprocess.run([sys.executable, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider"], cwd=ROOT)
    ok &= tests.returncode == 0
    if "--vrai-modele" in sys.argv:
        for script in ['evaluate_search.py', 'evaluate_answers.py', 'evaluate_ragas.py']:
            print(f"\n— {script}")
            ok &= subprocess.run([sys.executable, script], cwd=ROOT).returncode == 0
    print(f"\nÉtape {STEP} : " + ("tout est vert." if ok else "il reste du travail (voir ci-dessus)."))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
