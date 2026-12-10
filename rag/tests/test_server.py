"""HTTP boundary: validation, empty-index short-circuit and passthrough to the retriever."""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from buildconnect_rag.server import RetrievalService, make_handler


class _Store:
    def __init__(self, n: int):
        self.n = n

    def count(self) -> int:
        return self.n


class _Response:
    def __init__(self, payload):
        self.payload = payload

    def model_dump(self, mode="json"):
        return self.payload


class _Retriever:
    def __init__(self):
        self.calls = []

    def retrieve_regulatory_evidence(self, query, category, jurisdiction, authority, top_k):
        self.calls.append((query, category, jurisdiction, authority, top_k))
        return _Response({"query": query, "passages": [{"text": "clause"}], "source_documents": [],
                          "insufficient_evidence": False})


@pytest.fixture()
def serve():
    servers = []

    def start(service):
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(service))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield start
    for s in servers:
        s.shutdown()


def _post(url, body):
    req = urllib.request.Request(url + "/retrieve", json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def test_empty_index_reports_insufficient_evidence_without_embedding(serve):
    retriever = _Retriever()
    url = serve(RetrievalService(store=_Store(0), retriever=retriever))
    status, body = _post(url, {"query": "minimum setback?"})
    assert status == 200 and body["insufficient_evidence"] is True and body["passages"] == []
    assert retriever.calls == []


def test_retrieve_forwards_filters_to_the_retriever(serve):
    retriever = _Retriever()
    url = serve(RetrievalService(store=_Store(3), retriever=retriever))
    status, body = _post(url, {"query": "setbacks", "category": "density_far_coverage_setbacks",
                               "jurisdiction": "Sri Lanka", "top_k": 2})
    assert status == 200 and body["passages"][0]["text"] == "clause"
    query, category, jurisdiction, authority, top_k = retriever.calls[0]
    assert (query, category.value, jurisdiction, authority, top_k) == (
        "setbacks", "density_far_coverage_setbacks", "Sri Lanka", None, 2)


@pytest.mark.parametrize("body", [{}, {"query": "  "}, {"query": "q", "category": "not-a-category"},
                                  {"query": "q", "top_k": 0}, {"query": "q", "top_k": 99}, {"query": "q", "top_k": True}])
def test_invalid_requests_are_rejected(serve, body):
    url = serve(RetrievalService(store=_Store(3), retriever=_Retriever()))
    assert _post(url, body)[0] == 422


def test_health_reports_index_size(serve):
    url = serve(RetrievalService(store=_Store(7)))
    with urllib.request.urlopen(url + "/health", timeout=5) as r:
        assert json.load(r) == {"status": "ok", "indexed_chunks": 7}


def test_provider_failure_is_a_503_not_a_crash(serve):
    class Boom:
        def retrieve_regulatory_evidence(self, *a):
            raise RuntimeError("embedding provider down")

    url = serve(RetrievalService(store=_Store(3), retriever=Boom()))
    assert _post(url, {"query": "q"})[0] == 503
