"""Étape 5 · mesurer le RAG de Nova avec Ragas : python evaluate_ragas.py [Q01 Q07 …]
Deux mesures de 0 à 1, calculées par un modèle juge, sur les questions de data/golden.json qui ont une réponse :
- fidélité (Faithfulness) : chaque affirmation de la réponse est-elle appuyée par les passages retrouvés ? basse = Nova invente ;
- précision du contexte (ContextPrecisionWithReference) : les passages utiles sont-ils en tête ? basse = la recherche.
Lire un score bas avec la réponse et les passages : un refus poli (« je n'ai pas cette information ») n'affirme rien et peut
donner une fidélité de 0 sans rien inventer. Environ huit appels au juge par question."""
import asyncio
import json
import sys
import uuid
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver
from openai import AsyncOpenAI
from ragas.llms import llm_factory
from ragas.metrics.collections import ContextPrecisionWithReference, Faithfulness

from app import db
from nova import agent, rag
from nova.config import load_settings
from nova.llm import BASE_URLS

ROOT = Path(__file__).resolve().parent


def judge_llm():
    """Le juge : le modèle configuré pour Nova, appelé par le client OpenAI (Ragas l'attend ainsi depuis la version 0.4)."""
    s = load_settings()
    client = AsyncOpenAI(api_key=s.api_key, base_url=s.base_url or BASE_URLS.get(s.provider), timeout=180, max_retries=3)
    return llm_factory(s.model, client=client, temperature=0, max_tokens=4000)


async def score_all(samples):
    llm = judge_llm()
    faithfulness, precision = Faithfulness(llm=llm), ContextPrecisionWithReference(llm=llm)
    limit = asyncio.Semaphore(4)                                     # quatre questions jugées en même temps

    async def one(s):
        async with limit:
            if not s["retrieved_contexts"]:
                return float("nan"), float("nan")                    # rien de retrouvé : rien à juger
            f = await faithfulness.ascore(user_input=s["user_input"], response=s["response"], retrieved_contexts=s["retrieved_contexts"])
            p = await precision.ascore(user_input=s["user_input"], reference=s["reference"], retrieved_contexts=s["retrieved_contexts"])
            return f.value, p.value
    return await asyncio.gather(*(one(s) for s in samples))


def mean(values):
    kept = [v for v in values if v == v]
    return sum(kept) / len(kept) if kept else float("nan")


if __name__ == "__main__":
    store = rag.vector_store(rag.engine(db.database_url()))
    nova = agent.build_nova(InMemorySaver(), middleware=[rag.docs_middleware(store)])
    golden = [q for q in json.loads((ROOT / "data" / "golden.json").read_text(encoding="utf-8")) if q["answerable"]]
    wanted = set(sys.argv[1:])
    samples, ids = [], []
    for q in golden:
        if wanted and q["id"] not in wanted:
            continue
        answer = agent.reply(nova, f"ragas-{uuid.uuid4().hex[:8]}", q["question"]).text
        passages = [d.page_content for d, _ in rag.search(store, q["question"])]     # la même recherche que le middleware
        samples.append({"user_input": q["question"], "response": answer, "retrieved_contexts": passages, "reference": q["answer"]})
        ids.append(q["id"])
        print(f"{q['id']} réponse obtenue ({len(passages)} passage(s))")
    scores = asyncio.run(score_all(samples))
    rows = [{"id": i, "question": s["user_input"], "fidelite": f, "precision_contexte": p, "reponse": s["response"]}
            for i, s, (f, p) in zip(ids, samples, scores)]
    for r in sorted(rows, key=lambda r: r["fidelite"] if r["fidelite"] == r["fidelite"] else -1):
        print(f"{r['id']}  fidélité {r['fidelite']:.2f}  précision {r['precision_contexte']:.2f}  {r['question'][:60]}")
    print(f"\n{len(rows)} questions · fidélité moyenne {mean([r['fidelite'] for r in rows]):.2f} · "
          f"précision du contexte moyenne {mean([r['precision_contexte'] for r in rows]):.2f}")
    (ROOT / "data" / "resultats-ragas.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
