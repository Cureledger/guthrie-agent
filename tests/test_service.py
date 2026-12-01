"""The service's own limits, with retrieval replaced by a stand-in."""
import os
import sys
import threading

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "serve"))
import serve  # noqa: E402

HIT = {"citation": "PMID:1", "title": "t", "url": "u", "source": "literature", "year": "2020", "score": 1.0}


@pytest.fixture
def client(monkeypatch):
    serve._public_hits.clear()
    monkeypatch.setattr(serve.kernel, "pku_search", lambda *a, **k: [HIT])
    return TestClient(serve.app)


def test_search_answers(client):
    assert client.post("/api/search", json={"query": "phe"}).json()[0]["citation"] == "PMID:1"


def test_large_bodies_are_refused(client):
    assert client.post("/api/search", content=b"x" * (serve.MAX_BODY_BYTES + 1)).status_code == 413

    def chunks():
        for _ in range(100):
            yield b"x" * 1024
    assert client.post("/mcp", content=chunks()).status_code == 413


def test_long_slices_are_refused(client):
    assert client.post("/api/search", json={"query": "phe", "slices": ["x" * 33]}).status_code == 422


def test_places_come_back_after_an_error(client, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError
    monkeypatch.setattr(serve.kernel, "pku_search", broken)
    for _ in range(12):
        with pytest.raises(RuntimeError):
            serve._search("phe")
    monkeypatch.setattr(serve.kernel, "pku_search", lambda *a, **k: [HIT])
    assert serve._search("phe")


def test_a_full_service_says_so(client, monkeypatch):
    release = threading.Event()
    running = []

    def slow(*a, **k):
        running.append(1)
        release.wait(10)
        return [HIT]
    monkeypatch.setattr(serve.kernel, "pku_search", slow)
    threads = [threading.Thread(target=serve._search, args=("phe",)) for _ in range(8)]
    for t in threads:
        t.start()
    while len(running) < 2:
        pass
    # eight are in (two running, six waiting): the ninth is told at once
    deadline = threading.Event()
    while serve._search_places._value and not deadline.wait(0.01):
        pass
    assert client.post("/api/search", json={"query": "phe"}).status_code == 503
    assert len(running) == 2
    release.set()
    for t in threads:
        t.join()


def test_mcp_lists_bounded_inputs(client):
    headers = {"accept": "application/json, text/event-stream"}
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    with client as c:
        tools = c.post("/mcp", json=body, headers=headers).json()["result"]["tools"]
    search = next(t for t in tools if t["name"] == "pku_search")["inputSchema"]["properties"]
    assert search["query"]["maxLength"] == 2000
