"""Usage: python -m buildconnect_rag.ingestion data/manifest.json data/chunks.jsonl"""
import json
import sys
from pathlib import Path

import pymupdf

from .chunking import chunk_document
from .schemas import DocumentManifest


def load_pages(path: Path) -> list[str]:
    if path.suffix.lower() == ".txt":
        return path.read_text(encoding="utf-8").split("\f")
    with pymupdf.open(path) as doc:
        pages = [page.get_text("text", sort=False) for page in doc]
    empty = [i for i, t in enumerate(pages, 1) if len(t.strip()) < 20]
    if empty:
        # Fail loudly: silently skipping a scanned page loses regulations.
        raise ValueError(f"{path.name}: no text layer on pages {empty}; check them")
    return pages


def ingest(manifest_path: str, output_path: str) -> int:
    manifest = Path(manifest_path)
    docs = [DocumentManifest(**d) for d in json.loads(manifest.read_text("utf-8"))]
    chunks = [c for m in docs
              for c in chunk_document(load_pages(manifest.parent / m.file), m)]
    Path(output_path).write_text(
        "".join(c.model_dump_json() + "\n" for c in chunks), "utf-8")
    return len(chunks)


if __name__ == "__main__":
    print(ingest(sys.argv[1], sys.argv[2]), "chunks written")
