import numpy as np
import pytest

from app.core.errors import VectorStoreError
from app.services.vector_store.faiss_store import FaissVectorStore
from tests.conftest import make_chunks


@pytest.fixture
def saved(tmp_path, embedder):
    store = FaissVectorStore(tmp_path, embedder.model_name)
    chunks = make_chunks()
    store.replace(chunks, embedder.embed([c.chunk_text for c in chunks]), {"chunk_size": 1})
    return tmp_path, store


def test_index_survives_a_restart(saved, embedder):
    directory, original = saved
    restarted = FaissVectorStore(directory, embedder.model_name)
    assert restarted.load() and restarted.status()["state"] == "ready"
    vector = embedder.embed(["masked language model"])[0]
    assert restarted.search(vector, 3) == original.search(vector, 3)
    chunk, score = restarted.search(vector, 1)[0]
    assert chunk.document_id == "1810.04805" and 0 < score <= 1.0001


def test_missing_index(tmp_path):
    store = FaissVectorStore(tmp_path, "m")
    assert not store.load() and store.status()["state"] == "missing"
    with pytest.raises(VectorStoreError):
        store.search(np.zeros(256), 1)


@pytest.mark.parametrize("name", ["index.faiss", "chunks.json", "manifest.json"])
def test_corrupted_files_are_detected(saved, embedder, name):
    directory, _ = saved
    path = directory / name
    path.write_bytes(path.read_bytes()[:-5])
    store = FaissVectorStore(directory, embedder.model_name)
    assert not store.load() and store.status()["state"] == "corrupted"


def test_index_from_another_embedding_model_is_refused(saved):
    store = FaissVectorStore(saved[0], "other-model")
    assert not store.load() and store.status()["state"] == "outdated"


def test_duplicate_chunks_are_refused(tmp_path, embedder):
    chunk = make_chunks()[0]
    with pytest.raises(VectorStoreError, match="Duplicate"):
        FaissVectorStore(tmp_path, "m").replace([chunk, chunk], embedder.embed(["a", "b"]), {})


def test_results_are_ranked_filtered_and_limited(services):
    result = services.retriever.retrieve("attention heads", top_k=2)
    scores = [p.score for p in result.passages]
    assert [p.rank for p in result.passages] == [1, 2]
    assert scores == sorted(scores, reverse=True) and min(scores) >= 0.1
    assert result.passages[0].chunk.page_number == 5
    assert services.retriever.retrieve("zebra umbrella").passages == []


def test_comparisons_include_every_named_paper(services):
    result = services.retriever.retrieve(
        "bert masked language model next sentence prediction versus T5", top_k=2
    )
    assert {p.chunk.document_id for p in result.passages} == {"1810.04805", "1910.10683"}
    assert set(result.balanced_documents) == {"1810.04805", "1910.10683"}


def test_roberta_is_not_mistaken_for_bert(services):
    assert services.retriever.mentioned_papers("What is RoBERTa?") == ["1907.11692"]


def test_context_budget_is_respected(services):
    services.retriever._max_chars = 60
    assert len(services.retriever.retrieve("attention heads", top_k=5).passages) == 1
