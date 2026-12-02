"""Sweep the /ask similarity cutoff against the local database (read-only).

Each question is embedded and retrieved once (top 5, as /ask does by default). For every
threshold the retrieved chunks are filtered with the same helper /ask uses, and the
answer model is called only when the filtered evidence changes.

    uv run python -m evaluation.threshold_sweep
"""

import argparse
import json
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.agents.answer_agent import answer_from_context
from app.agents.embedding_agent import create_embeddings
from app.api.routes.ask import filter_by_similarity
from app.database.connection import DATABASE_URL, SessionLocal
from app.database.repository import search_similar_chunks
from evaluation.scoring import is_refusal, summarize

QUESTIONS_PATH = Path(__file__).with_name("my_questions.json")
TOP_K = 5
THRESHOLDS = [round(0.30 + 0.05 * step, 2) for step in range(7)]  # 0.30 .. 0.60
NOT_ENOUGH = "Not enough information"


def fmt(value: float | None) -> str:
    return "  n/a" if value is None else f"{value:5.2f}"


def run_sweep(questions_path: Path) -> None:
    host = make_url(DATABASE_URL).host if DATABASE_URL else None
    if host not in {"localhost", "127.0.0.1"}:
        raise SystemExit("DATABASE_URL must point to localhost for the sweep.")

    cases = json.loads(questions_path.read_text(encoding="utf-8"))
    embeddings = create_embeddings([case["question"] for case in cases])

    db = SessionLocal()
    try:
        db.execute(text("SET TRANSACTION READ ONLY"))
        retrieved = [
            search_similar_chunks(db, embedding, limit=TOP_K) for embedding in embeddings
        ]
    finally:
        # close() ends the read-only transaction without committing; unlike rollback()
        # it does not expire the loaded rows, which are used below.
        db.close()

    print("Top-5 similarities per question (* = expected article):")
    for case, rows in zip(cases, retrieved):
        sims = " ".join(
            f"{-distance:.2f}{'*' if item.source_id == case.get('source_id') else ''}"
            for _chunk, item, distance in rows
        )
        print(f"  {case['category']:<12} {case['id']:<24} {sims}")

    answer_cache: dict[tuple, tuple[str, bool]] = {}
    print(
        f"\n{'threshold':>9} | {'recall@5':>8} | {'MRR':>5} | {'answer acc':>10} | "
        f"{'correct refusal':>15} | {'false refusal':>13}"
    )
    print("-" * 75)
    for threshold in THRESHOLDS:
        results = []
        for case, rows in zip(cases, retrieved):
            kept = filter_by_similarity(rows, threshold)
            if kept:
                key = (case["id"], tuple(chunk.id for chunk, _item, _d in kept))
                if key not in answer_cache:
                    grounded = answer_from_context(
                        case["question"], [chunk.content for chunk, _item, _d in kept]
                    )
                    answer_cache[key] = (grounded.answer, grounded.supported)
                answer, supported = answer_cache[key]
            else:
                answer, supported = NOT_ENOUGH, False
            results.append(
                {
                    "case": case,
                    "retrieved_source_ids": [item.source_id for _c, item, _d in kept],
                    "answer": answer,
                    "supported": supported,
                    "refused": is_refusal(answer, supported),
                }
            )
        m = summarize(results, k=TOP_K)
        print(
            f"{threshold:>9.2f} | {fmt(m['recall_at_k']):>8} | {fmt(m['mrr'])} | "
            f"{fmt(m['answer_accuracy']):>10} | {fmt(m['correct_refusal_rate']):>15} | "
            f"{fmt(m['false_refusal_rate']):>13}"
        )
        for r in results:
            mark = "REFUSED" if r["refused"] else "answered"
            print(f"{'':>12}{r['case']['id']:<24} {mark:<8} {r['answer'][:70]}")

    print(
        f"\nanswerable={m['answerable']}, should-refuse (unanswerable + near-miss)="
        f"{m['should_refuse']}; LLM answer calls: {len(answer_cache)}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--questions", type=Path, default=QUESTIONS_PATH)
    run_sweep(parser.parse_args().questions)
