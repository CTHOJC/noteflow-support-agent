"""Retrieval: question -> top child chunks -> top parent chunks.

Flow:
1. Embed the question (same model as the children).
2. Query Milvus Lite for the top-k most similar children.
3. Group hits by parent, keeping each parent's best similarity.
4. Drop parents below the similarity threshold, keep the top-n.
5. Fetch the full parent text from SQLite -- this is what the LLM reads
   and what citations point to.
"""

from __future__ import annotations

from src.store import Store

DEFAULT_TOP_K_CHILDREN = 12
# Top 10 parents, not 6: measured 2026-11-17, the expected doc for the
# four escalated questions (Q1/Q3/Q5/Q15) ranked 7th-10th (sim 0.25-0.30),
# just outside the old top 6, while the model correctly escalated on the
# six wrong parents it was given. The model is good at ignoring
# irrelevant excerpts, so widening the window is cheaper than a better
# embedder. Ten whole docs is still a small context for the chat model.
DEFAULT_TOP_N_PARENTS = 10
# Cosine similarity; real nomic-embed-text scores on short questions are
# compressed (typically 0.15-0.50) and the expected parent is often
# ranked 3rd-6th, so the threshold only floors out true junk (below
# 0.15). The strict prompt and the ESCALATE token are the guard against
# wrong parents, not this threshold. Tune from eval failures.
DEFAULT_THRESHOLD = 0.15


def retrieve(question: str, store: Store, embed_fn,
             material_id: str | None = None,
             top_k_children: int = DEFAULT_TOP_K_CHILDREN,
             top_n_parents: int = DEFAULT_TOP_N_PARENTS,
             threshold: float = DEFAULT_THRESHOLD) -> list[dict]:
    """Return ranked parents: [{parent, similarity, matched_children}]."""
    query_vec = embed_fn([question], task="query")[0]
    hits = store.children.query(query_vec, material_id, n_results=top_k_children)

    by_parent: dict[str, dict] = {}
    for hit in hits:
        pid = hit["metadata"]["parent_id"]
        entry = by_parent.setdefault(pid, {"similarity": 0.0, "children": []})
        entry["similarity"] = max(entry["similarity"], hit["similarity"])
        entry["children"].append(hit)

    ranked = sorted(by_parent.items(), key=lambda kv: kv[1]["similarity"],
                    reverse=True)
    results = []
    for pid, entry in ranked[:top_n_parents]:
        if entry["similarity"] < threshold:
            continue
        parent = store.parents.get_parent(pid)
        if parent is None:  # stores out of sync -- should never happen
            continue
        results.append({
            "parent": parent,
            "similarity": round(entry["similarity"], 3),
            "matched_children": len(entry["children"]),
        })
    return results
