"""Parent / child chunking.

Parent chunk: one whole Markdown document. Stored verbatim in SQLite,
never embedded. This is what the LLM actually reads and what citations
point to.

Child chunk: a 400-600 character slice of a parent, with ~100 characters
of overlap with the previous slice. Children are embedded and stored in
Milvus Lite; each one carries its parent's id so retrieval can map a hit back
to the full parent text.

NoteFlow docs are short (roughly 600-2700 characters each), so one parent
per file works well; a typical doc yields 2-5 children.
"""

from __future__ import annotations

import re

CHILD_SIZE = 500          # target child chunk size, in characters
CHILD_OVERLAP = 100       # overlap with the previous chunk, in characters

_SENTENCE_RE = re.compile(r"(?<=[.!?\u3002\uff01\uff1f])\s+|\n+")


def extract_title(text: str, fallback: str) -> str:
    """First '# ...' heading, or the fallback (usually the filename)."""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in _SENTENCE_RE.split(text) if p.strip()]
    return parts


def split_children(parent_text: str, title: str,
                   child_size: int = CHILD_SIZE,
                   overlap: int = CHILD_OVERLAP) -> list[str]:
    """Split a parent's text into overlapping child chunks.

    Sentences are accumulated until the chunk reaches ``child_size``; the
    next chunk starts ``overlap`` characters before the end of the
    previous one, so a sentence straddling the boundary is not lost.
    Each child is prefixed with the doc title for retrieval context.

    The Phase 1 draft boilerplate ("> Draft for Phase 1 ...", including
    the "Answers eval Q.." cross-reference) is dropped from children:
    it is identical meta text in every doc, so it only adds noise to
    retrieval, and the eval reference would leak the answer key into the
    searchable corpus. Parents keep the full verbatim text.
    """
    sentences = [s for s in split_sentences(parent_text)
                 if "Draft for Phase 1" not in s
                 and not s.startswith("Answers eval Q")]
    if not sentences:
        return []

    chunks: list[str] = []
    current = ""
    for sent in sentences:
        candidate = f"{current} {sent}".strip() if current else sent
        if len(candidate) > child_size and current:
            chunks.append(current)
            # overlap: carry the tail of the finished chunk forward
            current = current[-overlap:] + " " + sent
            current = current.strip()
        else:
            current = candidate
    if current:
        chunks.append(current)

    return [f"{title}\n\n{c}" for c in chunks]


def chunk_document(filename: str, text: str) -> tuple[dict, list[dict]]:
    """Chunk one Markdown file into a parent record + child records.

    Returns (parent, children). ``parent`` holds the full text; each
    child holds its text plus the ids needed to link it back.
    """
    stem = filename.rsplit(".", 1)[0]
    title = extract_title(text, fallback=stem.replace("-", " ").title())
    parent = {
        "parent_id": stem,          # caller prefixes with material_id
        "source": filename,
        "title": title,
        "content": text.strip(),
    }
    children = [
        {"text": chunk}
        for chunk in split_children(text, title)
    ]
    return parent, children
