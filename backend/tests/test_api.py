import re
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import PROJECT_ROOT
from app.main import create_app

Q = {"question": "Why does attention use scaling?"}


@pytest.fixture
def client(settings, services):
    with TestClient(create_app(settings, services), raise_server_exceptions=False) as test_client:
        yield test_client


def test_chat_response_and_history(client):
    body = client.post("/api/chat", json=Q).json()
    assert {"answer", "sources", "page_numbers", "retrieved_passages", "retrieval_metadata",
            "session_id"} <= body.keys()
    retrieved = {p["chunk_id"]: p for p in body["retrieved_passages"]}
    for source in body["sources"]:
        assert retrieved[source["chunk_id"]]["page_number"] == source["page_number"]
        assert retrieved[source["chunk_id"]]["cited"]
    assert body["page_numbers"] == [4]

    url = f"/api/chat/{body['session_id']}/history"
    history = client.get(url).json()
    assert history["max_interactions"] == 4
    assert history["interactions"][0]["answer_id"] == body["answer_id"]
    assert client.delete(url).json()["removed"] == 1
    assert client.get(url).json()["interactions"] == []


def test_feedback_endpoint(client):
    chat = client.post("/api/chat", json=Q).json()
    body = {"session_id": chat["session_id"], "answer_id": chat["answer_id"], "helpful": False,
            "comment": " shorter "}
    assert client.post("/api/feedback", json=body).json()["comment"] == "shorter"
    response = client.post("/api/feedback", json={**body, "session_id": str(uuid4())})
    assert response.status_code == 404 and response.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("body", [{}, {"question": "   "}, {"question": "x" * 2001},
                                  {**Q, "session_id": "../etc"}, {**Q, "top_k": 0}])
def test_invalid_chat_requests(client, body):
    response = client.post("/api/chat", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_request_size_limit(client, settings):
    response = client.post("/api/chat", content=b"x" * (settings.max_request_bytes + 1))
    assert response.status_code == 413
    assert client.post("/api/chat", content=iter([b"{}"])).status_code == 411


def test_upstream_and_unexpected_errors_are_safe(client, services, fake_openai, monkeypatch):
    fake_openai.replies = [(401, "invalid_api_key")]
    response = client.post("/api/chat", json=Q)
    assert response.status_code == 502 and response.json()["error"]["code"] == "llm_auth"
    assert "sk-test-secret" not in response.text

    monkeypatch.setattr(services.retriever, "retrieve", lambda *_: 1 / 0)
    response = client.post("/api/chat", json=Q)
    assert response.status_code == 500 and "division" not in response.text


def test_status_health_and_documents(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    status = client.get("/api/system/status").json()
    assert status["openai"]["state"] == "connected"
    assert status["vector_store"]["vector_count"] == 7
    assert "sk-test" not in str(status)
    assert len(client.get("/api/documents").json()["documents"]) == 5


def test_running_ingestion_returns_conflict(client, services):
    services.ingestion._acquire()
    for path in ("/api/ingestion/run", "/api/vector-store/rebuild"):
        assert client.post(path).status_code == 409


def test_cors_allows_only_configured_origins(client):
    def allowed(origin):
        response = client.get("/api/health", headers={"Origin": origin})
        return response.headers.get("access-control-allow-origin")

    assert allowed("http://localhost:5180") == "http://localhost:5180"
    assert allowed("https://evil.example") is None


def test_retrieval_evaluation_through_the_api(client):
    assert client.get("/api/evaluation/results").json()["run"] is None
    run_id = client.post("/api/evaluation/run", json={"mode": "retrieval"}).json()["run_id"]
    for _ in range(100):
        body = client.get("/api/evaluation/results").json()
        if body["progress"]["state"] != "running":
            break
        time.sleep(0.05)
    assert body["progress"]["state"] == "completed"
    assert body["run"]["run_id"] == run_id and len(body["run"]["results"]) == 10
    export = client.get("/api/evaluation/results/export", params={"format": "csv"})
    assert export.text.count("\n") >= 11 and "attachment" in export.headers["content-disposition"]
    assert client.get("/api/evaluation/results", params={"run_id": "../x"}).status_code == 404


def test_openapi_lists_every_documented_endpoint(client):
    paths = client.get("/openapi.json").json()["paths"]
    for path in ("/api/health", "/api/system/status", "/api/ingestion/run", "/api/documents",
                 "/api/vector-store/rebuild", "/api/chat", "/api/chat/{session_id}/history",
                 "/api/feedback", "/api/evaluation/run", "/api/evaluation/results",
                 "/api/evaluation/results/export"):
        assert path in paths


def test_env_example_has_no_key_and_env_is_ignored():
    assert re.search(r"^OPENAI_API_KEY=\s*$", (PROJECT_ROOT / ".env.example").read_text(), re.M)
    assert ".env" in (PROJECT_ROOT / ".gitignore").read_text().splitlines()
