"""Agent loop: retrieve -> answer from parents only, or escalate.

One LLM call with a strict system prompt. The agent has two tools in
spirit -- search_docs (the retrieval step) and escalate_to_human -- but
the MVP runs them in fixed order instead of letting the model loop:
retrieve first, then either answer or escalate. That keeps the behaviour
deterministic and easy to evaluate.

Escalation happens when:
- no parent clears the similarity threshold, or
- the retrieved parents do not cover the question (the model says so by
  replying with the literal token ESCALATE), or
- the question is about recovering a specific deleted account and the
  excerpts say recovery is no longer possible for it (past the 30-day
  window) -- the agent must not give a final "cannot be recovered"
  verdict about a specific account; a human checks it instead.
  (Recovery that the excerpts say is still possible is answered
  normally; this rule is about accounts, not deleted notes.)

Every Q&A is appended to data/qa_log.jsonl for later review.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.llm import FakeEmbedder, get_chat_fn, get_embedder  # noqa: E402
from src.retrieve import DEFAULT_THRESHOLD, retrieve  # noqa: E402
from src.store import Store  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"

SYSTEM_PROMPT = """You are NoteFlow's support agent. Answer the user's question
using ONLY the documentation excerpts below. Rules:

- Every key claim in your answer must be supported by an excerpt. After
  each claim, cite its source file like this: [refunds.md].
- If the excerpts do not contain the answer, do not guess and do not use
  your own knowledge. Reply with exactly this token and nothing else:
  ESCALATE
- Account recovery is special: if the question is about recovering a
  specific deleted account (or the notes in it), and the excerpts say
  recovery is no longer possible for that account -- for example the
  30-day window has passed -- do not give a final "cannot be recovered"
  verdict yourself. Reply with exactly: ESCALATE. A human must check
  the account. Only answer directly when the excerpts say recovery is
  still possible (for example within the 30-day window). This rule is
  about accounts, not about restoring a deleted note.
- Keep the answer short and direct. Quote exact numbers, limits and prices
  from the excerpts (e.g. 25 MB, $8/month, 14 days) -- never invent them.
- Answer in the same language as the user's question.
"""


def build_context(parents: list[dict]) -> str:
    parts = []
    for r in parents:
        p = r["parent"]
        parts.append(f"--- Source: {p['source']} ({p['title']}) ---\n{p['content']}")
    return "\n\n".join(parts)


def answer(question: str, store: Store, embed_fn, chat_fn,
           material_id: str | None = None,
           threshold: float = DEFAULT_THRESHOLD,
           log_path: str | Path | None = None) -> dict:
    """Answer one question. Returns {answer, sources, escalated, ...}."""
    started = time.time()
    parents = retrieve(question, store, embed_fn, material_id=material_id,
                       threshold=threshold)
    if not parents:
        result = {
            "answer": "I don't know -- this isn't covered in the docs, so "
                      "I'm escalating it to a human.",
            "sources": [],
            "escalated": True,
            "reason": "no parent cleared the similarity threshold",
            "parents": [],
        }
    else:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content":
                f"Documentation:\n\n{build_context(parents)}\n\n"
                f"Question: {question}"},
        ]
        reply = chat_fn(messages).strip()
        if reply == "ESCALATE":
            result = {
                "answer": "I don't know -- this isn't covered in the docs, "
                          "so I'm escalating it to a human.",
                "sources": [],
                "escalated": True,
                "reason": "model judged the parents insufficient",
                "parents": [r["parent"]["source"] for r in parents],
            }
        else:
            result = {
                "answer": reply,
                "sources": sorted({r["parent"]["source"] for r in parents}),
                "escalated": False,
                "reason": None,
                "parents": [r["parent"]["source"] for r in parents],
            }
    result["question"] = question
    result["response_time_s"] = round(time.time() - started, 2)

    if log_path:
        log_path = Path(log_path)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(result, ensure_ascii=False) + "\n")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask the support agent.")
    parser.add_argument("question", nargs="+")
    parser.add_argument("--material-id", default=None)
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    parser.add_argument("--fake-embeddings", action="store_true")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    args = parser.parse_args()

    store = Store(args.data_dir)
    try:
        embed_fn = FakeEmbedder().embed if args.fake_embeddings else get_embedder()
        result = answer(" ".join(args.question), store, embed_fn, get_chat_fn(),
                        material_id=args.material_id, threshold=args.threshold,
                        log_path=Path(args.data_dir) / "qa_log.jsonl")
    finally:
        store.close()
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
