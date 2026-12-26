"""Shared fixtures. No test here contacts the network or loads the real embedding model."""

import json
import re
import zlib

import httpx2 as sdk_httpx  # the HTTP library used by the OpenAI SDK
import numpy as np
import pymupdf
import pytest

from app.core.config import PROJECT_ROOT, Settings
from app.core.container import build_services
from app.models.domain import Chunk
from app.services.generation.llm import OpenAIService
from app.services.ingestion.sources import PAPERS


class WordEmbedder:
    """Deterministic bag-of-words vectors: texts that share words are similar."""

    model_name = "test-embedder"

    def __init__(self):
        self.embedded: list[str] = []

    def embed(self, texts):
        self.embedded.extend(texts)
        out = np.zeros((len(texts), 256), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in re.findall(r"[a-z0-9]+", text.lower()):
                out[row, zlib.crc32(word.encode()) % 256] += 1
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)

    def status(self):
        return {"state": "ready", "model": self.model_name, "detail": None}


class FakeOpenAI:
    """Answers HTTP requests from the real OpenAI SDK and records what was sent."""

    def __init__(self):
        self.requests: list[dict] = []
        self.replies: list = []  # queued str (answer), or (status, error code)

    def handler(self, request):
        if request.method == "GET":
            return sdk_httpx.Response(200, json={"id": "m", "object": "model", "created": 0,
                                                 "owned_by": "test"})
        body = json.loads(request.content)
        self.requests.append(body)
        reply = self.replies.pop(0) if self.replies else self._default(body)
        if isinstance(reply, tuple):
            status, code = reply
            return sdk_httpx.Response(
                status, json={"error": {"message": "secret upstream detail", "code": code}},
                headers={"retry-after-ms": "1"},
            )
        return sdk_httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": body["model"],
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": reply}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110},
        })

    @staticmethod
    def _default(body):
        if "Rewrite the user's latest question" in body["messages"][0]["content"]:
            return body["messages"][1]["content"].split("Latest question: ")[-1]
        return "Attention answer [1]."

    @property
    def answer_requests(self):
        return [r for r in self.requests if "<passages>" in r["messages"][-1]["content"]]


CHUNK_TEXTS = [
    ("1706.03762", 4, "attention scaling dot products softmax small gradients"),
    ("1706.03762", 5, "attention heads parallel layers eight heads"),
    ("1810.04805", 4, "bert masked language model next sentence prediction"),
    ("1810.04805", 5, "bert fine tuning classification"),
    ("1907.11692", 6, "roberta removes next sentence prediction larger batches"),
    ("1910.10683", 7, "t5 text to text encoder decoder c4 common crawl"),
    ("2005.14165", 7, "gpt few shot demonstrations no weight updates"),
]


def make_chunks():
    papers = {p.document_id: p for p in PAPERS}
    return [
        Chunk(f"chunk{i}", d, papers[d].title, papers[d].source_url, page, text)
        for i, (d, page, text) in enumerate(CHUNK_TEXTS)
    ]


@pytest.fixture
def embedder():
    return WordEmbedder()


@pytest.fixture
def fake_openai():
    return FakeOpenAI()


@pytest.fixture
def settings(tmp_path):
    evaluation = tmp_path / "evaluation"
    evaluation.mkdir()
    source = PROJECT_ROOT / "evaluation" / "questions.json"
    (evaluation / "questions.json").write_bytes(source.read_bytes())
    return Settings(
        _env_file=None, openai_api_key="sk-test-secret", embedding_model="test-embedder",
        retrieval_min_score=0.1, auto_ingest_on_startup=False,
        openai_input_cost_per_1m=1.0, openai_output_cost_per_1m=2.0,
        data_dir=tmp_path / "data", evaluation_dir=evaluation, log_level="WARNING",
    )


@pytest.fixture
def services(settings, embedder, fake_openai):
    client = sdk_httpx.Client(transport=sdk_httpx.MockTransport(fake_openai.handler))
    built = build_services(settings, embedder=embedder, llm=OpenAIService(settings, client))
    chunks = make_chunks()
    built.store.replace(chunks, embedder.embed([c.chunk_text for c in chunks]), {})
    return built


def make_pdf(pages: list[list[tuple[float, str]]]) -> bytes:
    """Build a PDF from (y position, text) blocks per page."""
    doc = pymupdf.open()
    for blocks in pages:
        page = doc.new_page(width=600, height=800)
        for y, text in blocks:
            page.insert_text((72, y), text, fontsize=10)
    return doc.tobytes()
