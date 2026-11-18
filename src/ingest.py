"""Ingest a material set: Markdown files -> parents (SQLite) + children (Milvus Lite).

Usage:
    python -m src.ingest --docs-dir files/docs --material-id noteflow-v1
    python -m src.ingest --docs-dir files/docs --material-id noteflow-v1 --fake-embeddings

Re-running ingest for the same material_id replaces it: the old parents
and children for that id are deleted from BOTH stores first, then the new
ones are written. Nothing else is touched.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Allow running as `python -m src.ingest` from the project root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.chunking import chunk_document  # noqa: E402
from src.llm import FakeEmbedder, describe_embedder, get_embedder  # noqa: E402
from src.store import Store  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DOCS_DIR = PROJECT_ROOT / "files" / "docs"
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"


def ingest_material(docs_dir: str | Path, material_id: str, store: Store,
                    embed_fn, name: str | None = None) -> dict:
    """Ingest every *.md file in docs_dir under material_id."""
    docs_dir = Path(docs_dir)
    files = sorted(docs_dir.glob("*.md"))
    if not files:
        raise ValueError(f"No .md files found in {docs_dir}")

    # Replace, don't append: delete the old version of this material first.
    store.delete_material(material_id)

    parents, children = [], []
    for path in files:
        text = path.read_text(encoding="utf-8")
        parent, kids = chunk_document(path.name, text)
        parent["parent_id"] = f"{material_id}:{parent['parent_id']}"
        parents.append(parent)
        for i, kid in enumerate(kids):
            child_id = f"{parent['parent_id']}:c{i}"
            children.append({
                "child_id": child_id,
                "text": kid["text"],
                "metadata": {
                    "parent_id": parent["parent_id"],
                    "material_id": material_id,
                    "source": parent["source"],
                    "title": parent["title"],
                },
            })

    store.parents.add_parents(material_id, parents)

    # Embed children in batches.
    for i in range(0, len(children), 100):
        batch = children[i:i + 100]
        embeddings = embed_fn([c["text"] for c in batch])
        for child, emb in zip(batch, embeddings):
            child["embedding"] = emb
    store.children.add_children(children)

    store.parents.register_material(
        material_id, name or material_id,
        parent_count=len(parents), child_count=len(children),
    )
    return {
        "material_id": material_id,
        "files": len(files),
        "parents": len(parents),
        "children": len(children),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest a docs material set.")
    parser.add_argument("--docs-dir", default=str(DEFAULT_DOCS_DIR))
    parser.add_argument("--material-id", default="noteflow-v1")
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    parser.add_argument("--fake-embeddings", action="store_true",
                        help="Use the offline fake embedder (no API key).")
    args = parser.parse_args()

    embed_fn = FakeEmbedder().embed if args.fake_embeddings else get_embedder()
    print(f"embedder: {describe_embedder()}")
    store = Store(args.data_dir)
    try:
        result = ingest_material(args.docs_dir, args.material_id, store, embed_fn)
    finally:
        store.close()
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
