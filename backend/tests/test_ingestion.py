import dataclasses

import httpx
import pytest

from app.core.errors import ConflictError, IngestionError
from app.models.domain import PageText
from app.services.chunking.chunker import RecursiveChunker
from app.services.ingestion.downloader import PdfDownloader
from app.services.ingestion.extractor import extract_pages
from app.services.ingestion.pipeline import IngestionPipeline
from app.services.ingestion.sources import PAPERS
from app.services.vector_store.faiss_store import FaissVectorStore
from tests.conftest import make_pdf

PAPER = PAPERS[0]
PDF = make_pdf([[(200, "Self attention relates positions of a sequence to each other. " * 1)]])


def downloader(tmp_path, responses):
    calls = []

    def handler(request):
        calls.append(request)
        reply = responses[min(len(calls) - 1, len(responses) - 1)]
        if isinstance(reply, Exception):
            raise reply
        return reply

    transport = httpx.MockTransport(handler)
    return PdfDownloader(tmp_path, backoff_seconds=0, transport=transport), calls


# --- download ------------------------------------------------------------------------------


def test_download_retries_then_skips_existing_file(tmp_path):
    service, calls = downloader(
        tmp_path, [httpx.ConnectError("x"), httpx.Response(503), httpx.Response(200, content=PDF)]
    )
    path = service.ensure(PAPER)
    assert path.read_bytes() == PDF and len(calls) == 3
    service.ensure(PAPER)
    assert len(calls) == 3


def test_download_replaces_a_damaged_local_file(tmp_path):
    service, calls = downloader(tmp_path, [httpx.Response(200, content=PDF)])
    service.path_for(PAPER).write_bytes(b"%PDF-broken")
    assert service.ensure(PAPER).read_bytes() == PDF and len(calls) == 1


def test_download_rejects_non_pdf_and_leaves_no_file(tmp_path):
    service, _ = downloader(tmp_path, [httpx.Response(200, content=b"<html>login</html>")])
    with pytest.raises(IngestionError, match="not a readable PDF"):
        service.ensure(PAPER)
    assert list(tmp_path.iterdir()) == []


def test_download_does_not_retry_a_404(tmp_path):
    service, calls = downloader(tmp_path, [httpx.Response(404)])
    with pytest.raises(IngestionError, match="404"):
        service.ensure(PAPER)
    assert len(calls) == 1


# --- extraction ----------------------------------------------------------------------------


def test_extraction_cleans_text_and_keeps_page_numbers(tmp_path):
    body = ["First page has a pre-\ntrained model.", "", "Second body text.", "Third body.",
            "Fourth body."]
    pages = [
        [(30, "Running Header"), (300, text), (785, str(i))] if text else []
        for i, text in enumerate(body, start=1)
    ]
    path = tmp_path / "a.pdf"
    path.write_bytes(make_pdf(pages))
    result = extract_pages(path)
    assert [p.page_number for p in result] == [1, 2, 3, 4, 5]
    assert result[0].text == "First page has a pretrained model."
    assert result[1].text == ""
    assert result[2].text == "Second body text."


def test_extraction_skips_references_but_keeps_the_appendix(tmp_path):
    path = tmp_path / "a.pdf"
    path.write_bytes(make_pdf([
        [(200, "Main text."), (300, "References"), (400, "Smith 2017. Some paper.")],
        [(200, "Jones 2018. Another paper."), (400, "Appendix A"), (500, "Extra details.")],
    ]))
    text = [p.text for p in extract_pages(path)]
    assert text == ["Main text.", "Appendix A\n\nExtra details."]


def test_extraction_reports_unreadable_pdf(tmp_path):
    path = tmp_path / "bad.pdf"
    path.write_bytes(b"not a pdf")
    with pytest.raises(IngestionError):
        extract_pages(path)


# --- chunking ------------------------------------------------------------------------------


def test_chunks_respect_size_overlap_and_metadata():
    sentences = [f"Sentence number {i} explains one idea about models." for i in range(40)]
    chunker = RecursiveChunker(300, 80)
    page = PageText(7, " ".join(sentences))
    chunks = chunker.chunk_document(PAPER, [PageText(6, "  "), page])
    assert len(chunks) > 5
    assert all(0 < len(c.chunk_text) <= 300 for c in chunks)
    for left, right in zip(chunks, chunks[1:]):
        assert left.chunk_text.split(". ")[-1] in right.chunk_text  # shared sentence
    joined = " ".join(c.chunk_text for c in chunks)
    assert all(s in joined for s in sentences)  # nothing lost
    assert {c.page_number for c in chunks} == {7}
    assert all(dataclasses.asdict(c)[f] for c in chunks for f in dataclasses.asdict(c))
    assert len({c.chunk_id for c in chunks}) == len(chunks)
    assert chunks == chunker.chunk_document(PAPER, [page])  # stable identifiers


def test_text_without_sentences_is_still_split():
    assert max(map(len, RecursiveChunker(100, 10).split("x" * 950))) <= 100
    assert max(map(len, RecursiveChunker(100, 10).split("word " * 200))) <= 100


def test_invalid_overlap_is_rejected():
    with pytest.raises(ValueError):
        RecursiveChunker(100, 100)


# --- pipeline ------------------------------------------------------------------------------


@pytest.fixture
def pipeline(tmp_path, embedder):
    raw = tmp_path / "raw"
    raw.mkdir()
    for paper in PAPERS:
        text = f"{paper.short_name} is described in this unique sentence about the paper."
        (raw / f"{paper.document_id}.pdf").write_bytes(make_pdf([[(200, text)]]))
    store = FaissVectorStore(tmp_path / "store", embedder.model_name)
    return IngestionPipeline(
        PAPERS, PdfDownloader(raw), RecursiveChunker(500, 50), {}, embedder, store,
        tmp_path / "processed",
    ), store, raw


def test_reingestion_adds_no_duplicates_and_reuses_embeddings(pipeline, embedder):
    ingestion, store, _ = pipeline
    assert ingestion.run()["state"] == "completed"
    assert store.size == 5 and len(embedder.embedded) == 5
    ingestion.run()
    assert store.size == 5 and len(embedder.embedded) == 5
    ingestion.run(force=True)
    assert store.size == 5 and len(embedder.embedded) == 10
    assert all(d["indexed"] and d["page_count"] == 1 for d in ingestion.documents())


def test_one_failed_paper_keeps_the_previous_index(pipeline):
    ingestion, store, raw = pipeline
    ingestion.run()
    ingestion._downloader._transport = httpx.MockTransport(lambda r: httpx.Response(404))
    (raw / f"{PAPER.document_id}.pdf").write_bytes(b"broken")
    status = ingestion.run()
    assert status["state"] == "failed" and PAPER.short_name in status["error"]
    assert store.size == 5
    assert ingestion.documents()[0]["status"] == "failed"


def test_concurrent_runs_are_refused(pipeline):
    ingestion, _, _ = pipeline
    ingestion._acquire()
    with pytest.raises(ConflictError):
        ingestion.start_background()
