import hashlib
import re
from datetime import date

import pytest

from buildconnect_rag import embeddings as embeddings_module
from buildconnect_rag import retrieval as retrieval_module
from buildconnect_rag.embeddings import GeminiEmbedder
from buildconnect_rag.evaluation import precision_at_k, recall_at_k
from buildconnect_rag.indexing import index_chunks_file
from buildconnect_rag.retrieval import RegulatoryRetriever
from buildconnect_rag.schemas import Category, Chunk, Status
from buildconnect_rag.vector_store import ChromaVectorStore

_FIXTURES = [
    (
        Category.OWNERSHIP,
        "Which land ownership documents must be submitted with the building application?",
        "Synthetic fixture: land ownership, applicant eligibility, and building application submission validity.",
    ),
    (
        Category.ZONING,
        "How are zoning restrictions and legal site access assessed?",
        "Synthetic fixture: zoning restrictions, legal site access, and access road assessment.",
    ),
    (
        Category.CLASSIFICATION,
        "Which building categories require external clearance?",
        "Synthetic fixture: building categorization, classification, and required agency clearances.",
    ),
    (
        Category.DENSITY,
        "Where are density, FAR, plot coverage, and setback conditions specified?",
        "Synthetic fixture: density, floor area ratio FAR, plot coverage, and building setbacks.",
    ),
    (
        Category.SLOPE,
        "What slope and geotechnical safety evidence applies to a building site?",
        "Synthetic fixture: slope stability, geotechnical safety, and site investigation evidence.",
    ),
    (
        Category.STRUCTURE,
        "Which architectural layout and structural engineering details are required?",
        "Synthetic fixture: architectural layout drawings, structural engineering, and design details.",
    ),
    (
        Category.UTILITIES,
        "Which utility, sanitation, and environmental provisions apply?",
        "Synthetic fixture: utilities, water supply, sanitation, wastewater, and environmental provisions.",
    ),
    (
        Category.FIRE_TRAFFIC,
        "What fire safety, traffic, and external clearances are required?",
        "Synthetic fixture: fire safety, traffic impact, and external authority clearances.",
    ),
]


class DeterministicTestEmbedder:
    def embed(self, texts):
        vectors = []
        for text in texts:
            vector = [0.0] * 256
            for token in set(re.findall(r"[a-z0-9]+", text.lower())):
                index = int.from_bytes(hashlib.sha256(token.encode()).digest()[:4], "big") % len(vector)
                vector[index] += 1.0
            vectors.append(vector)
        return vectors


def fixture_chunks() -> list[Chunk]:
    return [
        Chunk(
            chunk_id=f"fixture-{index}",
            document_id=f"fixture-{index}",
            document_title=f"Synthetic retrieval fixture {index} (not a regulation)",
            authority="Test authority",
            jurisdiction="Test jurisdiction",
            categories=[category],
            section_number=f"T{index}",
            section_title="Synthetic test section",
            page_number=index,
            page_end=index,
            effective_date=date(2026, 1, 1),
            version="test-only",
            source_url=f"https://example.invalid/fixture-{index}",
            verification_status=Status.UNVERIFIED,
            text=text,
        )
        for index, (category, _, text) in enumerate(_FIXTURES, start=1)
    ]


@pytest.fixture
def retriever(tmp_path):
    embedder = DeterministicTestEmbedder()
    store = ChromaVectorStore.persistent(tmp_path / "chroma", "test_retrieval")
    store.upsert_chunks(fixture_chunks(), embedder)
    return RegulatoryRetriever(store, embedder)


@pytest.mark.parametrize(("category", "question", "expected_doc"), [
    (category, question, f"fixture-{index}")
    for index, (category, question, _) in enumerate(_FIXTURES, start=1)
])
def test_all_eight_categories_retrieve_expected_cited_source(retriever, category, question, expected_doc):
    response = retriever.retrieve_regulatory_evidence(question, category=category, top_k=2)

    assert response.query == question
    assert response.passages[0].document_id == expected_doc
    assert response.passages[0].section_number == f"T{int(expected_doc.split('-')[1])}"
    assert response.passages[0].page_number == int(expected_doc.split("-")[1])
    assert response.passages[0].source_url.endswith(expected_doc)
    assert response.passages[0].relevance_score >= -1.0
    assert response.passages[0].verification_status == Status.UNVERIFIED
    assert response.insufficient_evidence


def test_metadata_filters_and_response_keep_provenance(retriever):
    response = retriever.retrieve_regulatory_evidence(
        "What documents support the land ownership applicant?",
        category=Category.OWNERSHIP,
        jurisdiction="Test jurisdiction",
        authority="Test authority",
    )

    passage = response.passages[0]
    assert passage.document_title.startswith("Synthetic retrieval fixture")
    assert passage.authority == "Test authority"
    assert passage.jurisdiction == "Test jurisdiction"
    assert passage.section_title == "Synthetic test section"
    assert passage.page_number == passage.page_end == 1
    assert response.source_documents[0].source_url == passage.source_url


def test_public_retrieval_function_uses_configured_retriever(retriever, monkeypatch):
    monkeypatch.setattr(retrieval_module, "_default_retriever", retriever)

    response = retrieval_module.retrieve_regulatory_evidence(
        "land ownership documents",
        category=Category.OWNERSHIP.value,
        jurisdiction="Test jurisdiction",
        authority="Test authority",
        top_k=1,
    )

    assert response["query"] == "land ownership documents"
    assert response["passages"][0]["document_id"] == "fixture-1"
    assert response["passages"][0]["verification_status"] == Status.UNVERIFIED.value


def test_empty_store_and_invalid_query_return_safe_results(tmp_path):
    embedder = DeterministicTestEmbedder()
    store = ChromaVectorStore.persistent(tmp_path / "empty", "empty_collection")
    retriever = RegulatoryRetriever(store, embedder)

    response = retriever.retrieve_regulatory_evidence("unmatched question")

    assert response.passages == []
    assert response.insufficient_evidence
    with pytest.raises(ValueError, match="query must not be empty"):
        retriever.retrieve_regulatory_evidence(" ")
    with pytest.raises(ValueError, match="top_k must be positive"):
        retriever.retrieve_regulatory_evidence("query", top_k=0)


def test_precision_and_recall_at_k():
    retrieved = ["expected", "wrong", "also-expected"]
    relevant = {"expected", "also-expected"}

    assert precision_at_k(retrieved, relevant, 2) == 0.5
    assert recall_at_k(retrieved, relevant, 2) == 0.5
    assert precision_at_k([], relevant, 2) == 0.0
    assert recall_at_k(retrieved, set(), 2) == 0.0
    with pytest.raises(ValueError, match="k must be positive"):
        precision_at_k(retrieved, relevant, 0)


def test_persistent_store_reopens_with_metadata_filters(tmp_path):
    embedder = DeterministicTestEmbedder()
    path = tmp_path / "persistent"
    ChromaVectorStore.persistent(path, "reopen_test").upsert_chunks(fixture_chunks()[:1], embedder)
    reopened = ChromaVectorStore.persistent(path, "reopen_test")

    response = RegulatoryRetriever(reopened, embedder).retrieve_regulatory_evidence(
        "land ownership submission", category=Category.OWNERSHIP
    )

    assert response.passages[0].document_id == "fixture-1"
    assert response.passages[0].source_url == "https://example.invalid/fixture-1"


def test_index_chunks_file_creates_searchable_persistent_collection(tmp_path):
    chunks_path = tmp_path / "chunks.jsonl"
    chunks_path.write_text(
        "\n".join(chunk.model_dump_json() for chunk in fixture_chunks()[:1]),
        encoding="utf-8",
    )
    embedder = DeterministicTestEmbedder()
    database_path = tmp_path / "index"

    indexed = index_chunks_file(
        chunks_path,
        database_path,
        "index_file_test",
        embedder,
    )
    store = ChromaVectorStore.persistent(database_path, "index_file_test")
    response = RegulatoryRetriever(store, embedder).retrieve_regulatory_evidence(
        "land ownership submission",
        category=Category.OWNERSHIP,
    )

    assert indexed == 1
    assert response.passages[0].document_id == "fixture-1"


def test_superseded_documents_are_not_returned(retriever, tmp_path):
    embedder = DeterministicTestEmbedder()
    store = ChromaVectorStore.persistent(tmp_path / "superseded", "superseded_test")
    old_chunk = fixture_chunks()[0].model_copy(
        update={"verification_status": Status.SUPERSEDED, "chunk_id": "superseded-fixture"}
    )
    store.upsert_chunks([old_chunk], embedder)

    response = RegulatoryRetriever(store, embedder).retrieve_regulatory_evidence(
        _FIXTURES[0][1], category=Category.OWNERSHIP
    )

    assert response.passages == []
    assert response.insufficient_evidence


def test_unfiltered_retrieval_deduplicates_multi_category_chunks(tmp_path):
    embedder = DeterministicTestEmbedder()
    store = ChromaVectorStore.persistent(tmp_path / "multi", "multi_category_test")
    chunk = fixture_chunks()[0].model_copy(
        update={"categories": [Category.OWNERSHIP, Category.ZONING]}
    )
    store.upsert_chunks([chunk], embedder)

    response = RegulatoryRetriever(store, embedder).retrieve_regulatory_evidence(
        _FIXTURES[0][1], top_k=5
    )

    assert len(response.passages) == 1
    assert set(response.passages[0].categories) == {
        Category.OWNERSHIP.value,
        Category.ZONING.value,
    }


def test_gemini_embedder_uses_sdk_response_shape():
    class FakeModels:
        def embed_content(self, *, model, contents):
            assert model == "gemini-embedding-001"
            assert contents == ["one", "two"]
            return type("Response", (), {
                "embeddings": [type("Embedding", (), {"values": [1.0, 0.0]})() for _ in contents]
            })()

    embedder = GeminiEmbedder(client=type("Client", (), {"models": FakeModels()})())

    assert embedder.embed(["one", "two"]) == [[1.0, 0.0], [1.0, 0.0]]


def test_gemini_client_explicitly_uses_developer_api(monkeypatch):
    class FakeClient:
        def __init__(self, *, vertexai):
            assert vertexai is False

    monkeypatch.setattr(embeddings_module.genai, "Client", FakeClient)

    assert isinstance(embeddings_module.GeminiEmbedder(), embeddings_module.GeminiEmbedder)
