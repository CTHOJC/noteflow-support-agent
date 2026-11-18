"""Two stores, kept in sync by material_id.

- ParentStore (SQLite): parent chunks, stored verbatim. Never embedded.
  One row per document: parent_id, material_id, source filename, title,
  full content.
- ChildStore (Milvus Lite): embedded child chunks in a local file, no
  server. Each record carries parent_id + material_id + source, so a
  vector hit maps back to its parent.

Every record in both stores carries material_id. Deleting or replacing a
material set touches BOTH stores in one call (see Store.delete_material)
so the two can never drift apart.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path


class ParentStore:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False: FastAPI runs endpoints in worker threads,
        # and the store is created once at import time in the main thread.
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS parents (
                parent_id   TEXT PRIMARY KEY,
                material_id TEXT NOT NULL,
                source      TEXT NOT NULL,
                title       TEXT NOT NULL,
                content     TEXT NOT NULL,
                created_at  TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE INDEX IF NOT EXISTS idx_parents_material
                ON parents (material_id);
            CREATE TABLE IF NOT EXISTS materials (
                material_id TEXT PRIMARY KEY,
                name        TEXT NOT NULL,
                parent_count INTEGER NOT NULL DEFAULT 0,
                child_count  INTEGER NOT NULL DEFAULT 0,
                created_at  TEXT NOT NULL DEFAULT (datetime('now'))
            );
            """
        )
        self._conn.commit()

    def add_parents(self, material_id: str, parents: list[dict]) -> None:
        self._conn.executemany(
            "INSERT OR REPLACE INTO parents "
            "(parent_id, material_id, source, title, content) "
            "VALUES (?, ?, ?, ?, ?)",
            [(p["parent_id"], material_id, p["source"], p["title"], p["content"])
             for p in parents],
        )
        self._conn.commit()

    def get_parent(self, parent_id: str) -> dict | None:
        row = self._conn.execute(
            "SELECT * FROM parents WHERE parent_id = ?", (parent_id,)
        ).fetchone()
        return dict(row) if row else None

    def list_parents(self, material_id: str | None = None) -> list[dict]:
        if material_id:
            rows = self._conn.execute(
                "SELECT * FROM parents WHERE material_id = ? ORDER BY source",
                (material_id,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM parents ORDER BY material_id, source"
            ).fetchall()
        return [dict(r) for r in rows]

    def count_parents(self, material_id: str | None = None) -> int:
        if material_id:
            row = self._conn.execute(
                "SELECT COUNT(*) FROM parents WHERE material_id = ?",
                (material_id,),
            ).fetchone()
        else:
            row = self._conn.execute("SELECT COUNT(*) FROM parents").fetchone()
        return row[0]

    def register_material(self, material_id: str, name: str,
                          parent_count: int, child_count: int) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO materials "
            "(material_id, name, parent_count, child_count) VALUES (?, ?, ?, ?)",
            (material_id, name, parent_count, child_count),
        )
        self._conn.commit()

    def list_materials(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM materials ORDER BY created_at"
        ).fetchall()
        return [dict(r) for r in rows]

    def delete_material(self, material_id: str) -> int:
        cur = self._conn.execute(
            "DELETE FROM parents WHERE material_id = ?", (material_id,)
        )
        self._conn.execute(
            "DELETE FROM materials WHERE material_id = ?", (material_id,)
        )
        self._conn.commit()
        return cur.rowcount

    def close(self) -> None:
        self._conn.close()


class ChildStore:
    """Milvus Lite collection of embedded child chunks.

    Uses milvus_lite's native in-process engine (no server, no gRPC):
    the MilvusClient ".db" path goes through an in-process gRPC server,
    and this sandbox's egress proxy mangles gRPC client traffic to
    loopback, so the native API is the reliable route here. Same Milvus
    collection/search semantics, COSINE metric: similarity is 1 - distance.
    The collection is created lazily on first insert, when the embedding
    dimension is known; if a later insert brings a different dimension
    (e.g. the embedder changed), the collection is dropped and rebuilt --
    re-ingest the material afterwards.
    """

    COLLECTION = "noteflow_children"

    def __init__(self, data_dir: str | Path):
        from milvus_lite.db import MilvusLite

        self._db_dir = Path(data_dir)
        self._db_dir.mkdir(parents=True, exist_ok=True)
        self._db = MilvusLite(str(self._db_dir))
        self._col = None
        self._dim: int | None = None
        if self._db.has_collection(self.COLLECTION):
            self._col = self._db.get_collection(self.COLLECTION)
            self._dim = self._collection_dim()

    def _collection_dim(self) -> int | None:
        if self._col is None:
            return None
        try:
            fields = self._col.describe().get("fields", [])
        except Exception:
            return None
        for field in fields:
            if field.get("name") == "vector":
                dim = field.get("dim") or (field.get("params") or {}).get("dim")
                return int(dim) if dim else None
        return None

    def _ensure_collection(self, dim: int) -> None:
        if self._col is not None and self._dim == dim:
            return
        if self._col is not None:
            self._db.drop_collection(self.COLLECTION)
            self._col = None
        from milvus_lite.schema.types import (
            CollectionSchema, DataType, FieldSchema)

        schema = CollectionSchema(fields=[
            FieldSchema("child_id", DataType.VARCHAR, is_primary=True,
                        max_length=256),
            FieldSchema("vector", DataType.FLOAT_VECTOR, dim=dim),
            FieldSchema("parent_id", DataType.VARCHAR, max_length=256),
            FieldSchema("material_id", DataType.VARCHAR, max_length=64),
            FieldSchema("source", DataType.VARCHAR, max_length=256),
            FieldSchema("title", DataType.VARCHAR, max_length=512),
            FieldSchema("text", DataType.VARCHAR, max_length=4096),
        ])
        self._col = self._db.create_collection(self.COLLECTION, schema)
        self._col.load()
        self._dim = dim

    def add_children(self, children: list[dict]) -> None:
        """Each child: {child_id, text, embedding, metadata}."""
        if not children:
            return
        self._ensure_collection(len(children[0]["embedding"]))
        rows = [{
            "child_id": c["child_id"],
            "vector": c["embedding"],
            "parent_id": c["metadata"]["parent_id"],
            "material_id": c["metadata"]["material_id"],
            "source": c["metadata"]["source"],
            "title": c["metadata"]["title"],
            "text": c["text"],
        } for c in children]
        self._col.insert(rows)
        self._col.flush()

    def query(self, query_embedding: list[float], material_id: str | None,
              n_results: int = 8) -> list[dict]:
        """Returns hits with child id, distance, document and metadata.

        Milvus returns cosine *distance* (0 = identical, 2 = opposite);
        similarity is 1 - distance.
        """
        if self._col is None:
            return []
        expr = (f'material_id == "{material_id}"' if material_id else None)
        res = self._col.search(
            [query_embedding], top_k=n_results, metric_type="COSINE",
            expr=expr,
            output_fields=["parent_id", "material_id", "source", "title",
                           "text"],
        )
        hits = []
        for hit in res[0]:
            entity = hit["entity"]
            hits.append({
                "child_id": hit["id"],
                "document": entity["text"],
                "metadata": {
                    "parent_id": entity["parent_id"],
                    "material_id": entity["material_id"],
                    "source": entity["source"],
                    "title": entity["title"],
                },
                "distance": hit["distance"],
                "similarity": 1.0 - hit["distance"],
            })
        return hits

    def count(self, material_id: str | None = None) -> int:
        if self._col is None:
            return 0
        if material_id:
            rows = self._col.query(
                expr=f'material_id == "{material_id}"',
                output_fields=["child_id"], limit=100000)
            return len(rows)
        return self._col.count()

    def delete_material(self, material_id: str) -> None:
        if self._col is None:
            return
        rows = self._col.query(
            expr=f'material_id == "{material_id}"',
            output_fields=["child_id"], limit=100000)
        if rows:
            self._col.delete([r["child_id"] for r in rows])
            self._col.flush()

    def close(self) -> None:
        self._db.close()


class Store:
    """Both stores together, with material-scoped operations."""

    def __init__(self, data_dir: str | Path):
        data_dir = Path(data_dir)
        self.parents = ParentStore(data_dir / "parents.db")
        self.children = ChildStore(data_dir / "milvus")

    def delete_material(self, material_id: str) -> dict:
        """Delete a material set from BOTH stores. Never delete one alone."""
        n_parents = self.parents.delete_material(material_id)
        self.children.delete_material(material_id)
        return {"material_id": material_id, "parents_deleted": n_parents}

    def close(self) -> None:
        self.parents.close()
        self.children.close()
