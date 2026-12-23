"""Étape 5 · choisir le modèle d'embedding sur NOTRE documentation et NOS questions (data/golden.json), avant de le mettre en service.
python compare_embeddings.py [modèle[@dimensions] …]   (par défaut : quelques modèles multilingues d'OpenRouter)

Tout se passe en mémoire, sans la base : chaque modèle transforme les 429 passages et les 71 questions en vecteurs, puis on regarde
où arrive le bon passage. Payant mais minime (la documentation fait environ 48 000 tokens).
- en tête / dans les 3 premiers : pour les 56 questions qui ont une réponse dans la documentation ;
- séparation : la chance qu'une question avec réponse obtienne un meilleur score qu'une question sans réponse (1 = toujours)."""
import json
import os
import sys
from pathlib import Path

import numpy as np
from langchain_openai import OpenAIEmbeddings

from nova import rag

ROOT = Path(__file__).resolve().parent
MODELS = ["baai/bge-m3", "qwen/qwen3-embedding-4b", "mongodb/voyage-4", "openai/text-embedding-3-large",
          "google/gemini-embedding-001", "google/gemini-embedding-001@768"]


def key(page, heading):
    return (page, heading.strip().lower())


def measure(model: str, passages, golden) -> str:
    name, _, dims = model.partition("@")
    emb = OpenAIEmbeddings(model=name, dimensions=int(dims) if dims else None, base_url="https://openrouter.ai/api/v1",
                           api_key=os.environ["OPENROUTER_API_KEY"], check_embedding_ctx_length=False, chunk_size=32)
    P = np.array(emb.embed_documents([d.page_content for d in passages]))
    Q = np.array(emb.embed_documents([q["question"] for q in golden]))
    P /= np.linalg.norm(P, axis=1, keepdims=True)
    Q /= np.linalg.norm(Q, axis=1, keepdims=True)
    scores, keys = Q @ P.T, [key(d.metadata["page"], d.metadata["heading"]) for d in passages]
    first = top3 = 0
    answered, unanswered = [], []
    for q, row in zip(golden, scores):
        order = np.argsort(-row)
        if q["answerable"]:
            good = {key(s["page"], s["heading"]) for s in q["sources"] + q.get("also_in", [])}
            rank = next((i + 1 for i, idx in enumerate(order[:3]) if keys[idx] in good), None)
            first += rank == 1
            top3 += rank is not None
            answered.append(row[order[0]])
        else:
            unanswered.append(row[order[0]])
    n = len(answered)
    separation = np.mean([[a > b for b in unanswered] for a in answered])
    return f"{model:<34} {P.shape[1]:>5}   en tête {first / n:>4.0%}   3 premiers {top3 / n:>4.0%}   séparation {separation:.2f}"


if __name__ == "__main__":
    passages = rag.load_passages()
    golden = json.loads((ROOT / "data" / "golden.json").read_text(encoding="utf-8"))
    print(f"{len(passages)} passages · {sum(q['answerable'] for q in golden)} questions avec réponse, "
          f"{sum(not q['answerable'] for q in golden)} sans\n{'modèle':<34} {'taille':>5}")
    for model in sys.argv[1:] or MODELS:
        try:
            print(measure(model, passages, golden), flush=True)
        except Exception as error:
            print(f"{model:<34} indisponible ({type(error).__name__})")
