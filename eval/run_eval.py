"""Run the 20-question golden set and score it.

Metrics (all from eval/golden_set.json):
- % answered with correct citations: non-escalate questions where every
  expected source file is among the cited sources.
- % correctly escalated: escalate questions (Q16-Q20) the agent escalated.
- response time: mean seconds per question.
- hallucination: NOT auto-scored -- an answer can cite the right file and
  still misstate it. The runner saves every answer to
  eval/results_<material_id>.json for a human to spot-check.

Usage:
    python -m eval.run_eval [--material-id noteflow-v1] [--fake-embeddings]
    (add --fake-llm to answer without an API key: retrieval is scored,
    answers are stubbed from the top parent -- for plumbing tests only)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.agent import answer  # noqa: E402
from src.llm import FakeEmbedder, get_chat_fn, get_embedder  # noqa: E402
from src.retrieve import DEFAULT_THRESHOLD  # noqa: E402
from src.store import Store  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"
GOLDEN_SET = PROJECT_ROOT / "files" / "eval" / "golden_set.json"


def _fake_chat(messages: list[dict]) -> str:
    """Stub chat for offline runs: echo the first parent's first lines."""
    user = messages[-1]["content"]
    doc = user.split("Documentation:\n\n", 1)[1].rsplit("\n\nQuestion:", 1)[0]
    first = doc.split("--- Source:", 1)[0].strip().split("\n")
    src = doc.split("Source: ", 1)[1].split(" ", 1)[0]
    return f"{first[0] if first else ''} [{src}]"


def run(store: Store, embed_fn, chat_fn, material_id: str | None = None,
        threshold: float = DEFAULT_THRESHOLD, golden_path: str | Path = GOLDEN_SET) -> dict:
    golden = json.loads(Path(golden_path).read_text(encoding="utf-8"))
    questions = golden["questions"]
    rows, t0 = [], time.time()
    for q in questions:
        res = answer(q["question"], store, embed_fn, chat_fn,
                     material_id=material_id, threshold=threshold)
        # Golden set cites "docs/<file>.md"; agent cites "<file>.md".
        expected = {s.removeprefix("docs/") for s in q["sources"]}
        if q["category"] == "escalate":
            correct = res["escalated"]
        else:
            correct = (not res["escalated"]
                       and expected <= set(res["sources"]))
        rows.append({
            "id": q["id"], "category": q["category"],
            "question": q["question"], "expected_sources": sorted(expected),
            "sources": res["sources"], "escalated": res["escalated"],
            "correct": correct, "response_time_s": res["response_time_s"],
            "answer": res["answer"],
            # Diagnosis aids: which parents retrieval returned, and why
            # the agent escalated (threshold vs model ESCALATE token).
            "parents": res.get("parents", []),
            "escalation_reason": res.get("reason"),
        })

    answerable = [r for r in rows if r["category"] != "escalate"]
    escalate = [r for r in rows if r["category"] == "escalate"]
    summary = {
        "material_id": material_id,
        "n": len(rows),
        "pct_correct_citations": round(
            100 * sum(r["correct"] for r in answerable) / max(len(answerable), 1), 1),
        "pct_correctly_escalated": round(
            100 * sum(r["correct"] for r in escalate) / max(len(escalate), 1), 1),
        "mean_response_time_s": round(
            sum(r["response_time_s"] for r in rows) / max(len(rows), 1), 2),
        "total_time_s": round(time.time() - t0, 1),
        "note": "Hallucination is not auto-scored; spot-check answers in the "
                "results file.",
        "rows": rows,
    }
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the golden-set eval.")
    parser.add_argument("--material-id", default="noteflow-v1")
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    parser.add_argument("--fake-embeddings", action="store_true")
    parser.add_argument("--fake-llm", action="store_true",
                        help="Stub the LLM too (plumbing test only).")
    args = parser.parse_args()

    store = Store(args.data_dir)
    try:
        embed_fn = FakeEmbedder().embed if args.fake_embeddings else get_embedder()
        chat_fn = _fake_chat if args.fake_llm else get_chat_fn()
        summary = run(store, embed_fn, chat_fn, material_id=args.material_id,
                      threshold=args.threshold)
    finally:
        store.close()

    out = PROJECT_ROOT / "eval" / f"results_{args.material_id}.json"
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False),
                   encoding="utf-8")
    print(f"correct citations: {summary['pct_correct_citations']}% "
          f"({summary['n']} questions)")
    print(f"correctly escalated: {summary['pct_correctly_escalated']}%")
    print(f"mean response time: {summary['mean_response_time_s']}s")
    print(f"full results: {out}")


if __name__ == "__main__":
    main()
