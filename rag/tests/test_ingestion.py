import json
from datetime import date

import pymupdf
import pytest

from buildconnect_rag.chunking import chunk_document, split_long
from buildconnect_rag.ingestion import ingest, load_pages
from buildconnect_rag.schemas import (
    Category,
    CategoryRule,
    Chunk,
    DocumentManifest,
    Status,
)


def manifest(file_name: str = "regulations.txt") -> DocumentManifest:
    return DocumentManifest(
        document_id="fixture",
        file=file_name,
        document_title="Synthetic test fixture (not a regulation)",
        authority="Test authority",
        jurisdiction="Test jurisdiction",
        version="fixture-v1",
        source_url="https://example.invalid/fixture",
        verification_status=Status.UNVERIFIED,
        category_rules=[CategoryRule(first=1, last=1, categories=[Category.OWNERSHIP])],
    )


def test_text_pages_preserve_form_feed_boundaries(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("first page\fsecond page", encoding="utf-8")

    assert load_pages(source) == ["first page", "second page"]


def test_manifest_ingestion_writes_metadata_preserving_jsonl(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("1. Submission\n(1) Ownership evidence.", encoding="utf-8")
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps([manifest(source.name).model_dump(mode="json")]),
        encoding="utf-8",
    )
    output = tmp_path / "chunks.jsonl"

    assert ingest(str(manifest_path), str(output)) == 1
    chunk = Chunk.model_validate_json(output.read_text(encoding="utf-8"))
    assert chunk.document_id == "fixture"
    assert chunk.section_number == "1"
    assert chunk.page_number == 1
    assert chunk.categories == [Category.OWNERSHIP]
    assert chunk.verification_status == Status.UNVERIFIED


def test_pdf_pages_extract_text_and_reject_scanned_pages(tmp_path):
    source = tmp_path / "source.pdf"
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Official document text with enough content to extract.")
    document.save(source)
    document.close()

    assert "Official document text" in load_pages(source)[0]

    scanned = tmp_path / "scanned.pdf"
    document = pymupdf.open()
    document.new_page()
    document.save(scanned)
    document.close()
    with pytest.raises(ValueError, match="no text layer"):
        load_pages(scanned)


def test_chunking_keeps_sections_and_physical_page_metadata():
    pages = [
        "PART I\nAPPLICATIONS\n1. Submission\n(1) Evidence of ownership is required.",
        "(2) The applicant signs the application.\n2. Access\nThe site has access.",
    ]

    chunks = chunk_document(pages, manifest())

    assert [chunk.section_number for chunk in chunks] == ["1", "2"]
    assert chunks[0].section_title == "PART I - APPLICATIONS"
    assert chunks[0].page_number == 1
    assert chunks[0].page_end == 2
    assert chunks[0].categories == [Category.OWNERSHIP]
    assert chunks[0].verification_status == Status.UNVERIFIED
    assert "(2) The applicant signs" in chunks[0].text


def test_oversized_sections_split_only_between_subclauses():
    body = [
        (1, "1. Submission"),
        (1, "(1) " + "ownership " * 8),
        (1, "(2) " + "signature " * 8),
    ]

    parts = list(split_long(body, max_chars=45))

    assert len(parts) == 2
    assert parts[0][-1][1].startswith("(1)")
    assert parts[1][0][1].startswith("(2)")


def test_verified_manifest_requires_audit_evidence():
    unverified = manifest().model_dump()
    unverified["verification_status"] = Status.VERIFIED
    with pytest.raises(ValueError, match="verified_by and verified_on"):
        DocumentManifest(**unverified)

    verified = manifest().model_dump()
    verified.update(
        verification_status=Status.VERIFIED,
        verified_by="test reviewer",
        verified_on=date(2026, 1, 1),
    )
    assert DocumentManifest(**verified).verification_status == Status.VERIFIED
