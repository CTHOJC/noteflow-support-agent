"""FastAPI service for the NoteFlow support agent.

Endpoints:
- POST /chat            ask a question, get an answer + sources or escalation
- POST /ingest          import a material set from a server-side docs folder
- POST /ingest/upload   upload .md files as a new material set
- GET  /materials       list imported material sets
- DELETE /materials/{id} delete a material set from BOTH stores
- POST /eval            run the 20-question golden set against a material set
- POST /feedback        log a thumbs up/down on an answer (data/feedback.jsonl)
- GET  /                the minimal chat UI (ui/index.html)
- GET  /docs/{file}     read one source doc as Markdown, for the UI's source panel

Run:  uvicorn src.api:app --reload
Docs:  http://localhost:8000/docs
Chat UI: http://localhost:8000/
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.agent import answer  # noqa: E402
from src.ingest import ingest_material  # noqa: E402
from src.retrieve import DEFAULT_THRESHOLD  # noqa: E402
from src.llm import (FakeEmbedder, describe_embedder, get_chat_fn,  # noqa: E402
                     get_embedder)
from src.store import Store  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("NOTEBOOK_DATA_DIR", PROJECT_ROOT / "data"))
DOCS_DIR = PROJECT_ROOT / "files" / "docs"
UI_DIR = PROJECT_ROOT / "ui"
UPLOAD_DIR = DATA_DIR / "uploads"
FAKE = os.environ.get("NOTEBOOK_FAKE_EMBEDDINGS") == "1"

app = FastAPI(title="NoteFlow support agent")
_store = Store(DATA_DIR)
_embed_fn = FakeEmbedder().embed if FAKE else get_embedder()
try:
    _chat_fn = get_chat_fn()
except RuntimeError:
    # No chat API key: /chat will fail with a clear message, but ingest and
    # materials endpoints (which only need embeddings) still work when
    # NOTEBOOK_FAKE_EMBEDDINGS=1; otherwise ingest fails the same way.
    _chat_fn = None


class ChatRequest(BaseModel):
    question: str
    material_id: str | None = None
    threshold: float = DEFAULT_THRESHOLD


class IngestRequest(BaseModel):
    docs_dir: str
    material_id: str
    name: str | None = None


class FeedbackRequest(BaseModel):
    question: str
    answer: str = ""
    sources: list[str] = []
    escalated: bool = False
    vote: str  # "up" or "down"


@app.get("/")
def index():
    return FileResponse(UI_DIR / "index.html", media_type="text/html")


@app.get("/docs/{filename}")
def read_doc(filename: str):
    # Only plain .md filenames inside the docs folder — no subpaths.
    if "/" in filename or "\\" in filename or ".." in filename \
            or not filename.endswith(".md"):
        raise HTTPException(status_code=400, detail="Only a .md filename.")
    path = DOCS_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"No such doc: {filename}")
    return FileResponse(path, media_type="text/markdown")


@app.post("/feedback")
def feedback(req: FeedbackRequest):
    if req.vote not in ("up", "down"):
        raise HTTPException(status_code=400, detail='vote must be "up" or "down"')
    record = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": req.question,
        "answer": req.answer,
        "sources": req.sources,
        "escalated": req.escalated,
        "vote": req.vote,
    }
    log_path = DATA_DIR / "feedback.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {"ok": True}


@app.post("/chat")
def chat(req: ChatRequest):
    if _chat_fn is None:
        raise HTTPException(
            status_code=503,
            detail="No chat API key set (DEEPSEEK_API_KEY or OPENAI_API_KEY): "
                   "the agent cannot answer. Set it and restart the server.",
        )
    return answer(req.question, _store, _embed_fn, _chat_fn,
                  material_id=req.material_id, threshold=req.threshold,
                  log_path=DATA_DIR / "qa_log.jsonl")


@app.post("/ingest")
def ingest(req: IngestRequest):
    if not Path(req.docs_dir).is_dir():
        raise HTTPException(status_code=400, detail=f"No such folder: {req.docs_dir}")
    return ingest_material(req.docs_dir, req.material_id, _store, _embed_fn,
                           name=req.name)


@app.post("/ingest/upload")
async def ingest_upload(material_id: str, files: list[UploadFile] = File(...)):
    """Upload .md files as a new material set, then ingest them."""
    folder = UPLOAD_DIR / material_id
    folder.mkdir(parents=True, exist_ok=True)
    saved = 0
    for f in files:
        if not f.filename.endswith(".md"):
            raise HTTPException(status_code=400,
                                detail=f"Only .md files: {f.filename}")
        dest = folder / Path(f.filename).name
        with open(dest, "wb") as out:
            shutil.copyfileobj(f.file, out)
        saved += 1
    if saved == 0:
        raise HTTPException(status_code=400, detail="No .md files uploaded.")
    return ingest_material(folder, material_id, _store, _embed_fn)


@app.get("/materials")
def list_materials():
    return {
        "materials": _store.parents.list_materials(),
        "parents": _store.parents.count_parents(),
        "children": _store.children.count(),
    }


@app.delete("/materials/{material_id}")
def delete_material(material_id: str):
    return _store.delete_material(material_id)


@app.post("/eval")
def run_eval(material_id: str | None = None, threshold: float = DEFAULT_THRESHOLD):
    if _chat_fn is None:
        raise HTTPException(status_code=503,
                            detail="No chat API key set (DEEPSEEK_API_KEY or "
                                   "OPENAI_API_KEY).")
    from eval.run_eval import run

    return run(_store, _embed_fn, _chat_fn, material_id=material_id,
               threshold=threshold)


@app.on_event("shutdown")
def shutdown():
    _store.close()
