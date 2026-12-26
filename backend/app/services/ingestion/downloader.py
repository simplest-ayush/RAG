"""Downloads source PDFs once, with validation, retries and atomic writes."""

import logging
import time
from pathlib import Path

import httpx
import pymupdf

from app.core.errors import IngestionError
from app.core.files import write_bytes_atomic
from app.models.domain import PaperSource

logger = logging.getLogger(__name__)

MAX_PDF_BYTES = 50 * 1024 * 1024


def is_valid_pdf(data: bytes) -> bool:
    if not data.startswith(b"%PDF-"):
        return False
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            return doc.page_count > 0
    except Exception:  # PyMuPDF raises several unrelated types for damaged files
        return False


class PdfDownloader:
    def __init__(
        self,
        raw_dir: Path,
        *,
        attempts: int = 3,
        backoff_seconds: float = 1.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self._raw_dir = raw_dir
        self._attempts = attempts
        self._backoff = backoff_seconds
        self._transport = transport

    def path_for(self, paper: PaperSource) -> Path:
        return self._raw_dir / f"{paper.document_id}.pdf"

    def ensure(self, paper: PaperSource) -> Path:
        """Return the local PDF, downloading it only if missing or invalid."""
        path = self.path_for(paper)
        if path.exists() and is_valid_pdf(path.read_bytes()):
            return path
        write_bytes_atomic(path, self._download(paper))
        logger.info("pdf_downloaded", extra={"document_id": paper.document_id})
        return path

    def _download(self, paper: PaperSource) -> bytes:
        reason = "unknown error"
        for attempt in range(self._attempts):
            if attempt:
                time.sleep(self._backoff * 2 ** (attempt - 1))
            try:
                data = self._fetch(paper.source_url)
                if is_valid_pdf(data):
                    return data
                reason = "response was not a readable PDF"
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                reason = f"HTTP {status}"
                if status < 500 and status not in (408, 429):
                    break  # retrying will not help
            except httpx.HTTPError as exc:
                reason = type(exc).__name__
            logger.warning(
                "pdf_download_retry", extra={"document_id": paper.document_id, "reason": reason}
            )
        raise IngestionError(f"Could not download '{paper.title}': {reason}.")

    def _fetch(self, url: str) -> bytes:
        with httpx.Client(
            timeout=60, follow_redirects=True, transport=self._transport
        ) as client, client.stream("GET", url) as response:
            response.raise_for_status()
            data = bytearray()
            for part in response.iter_bytes():
                data += part
                if len(data) > MAX_PDF_BYTES:
                    raise IngestionError("PDF is larger than the allowed size.")
            return bytes(data)
