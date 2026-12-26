"""Page-level text extraction and cleaning with PyMuPDF.

Layout blocks keep two-column pages in reading order. The bounding box of each block is used
to drop arXiv side stamps and text that repeats in the page margins (headers, page numbers).
"""

import logging
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from app.core.errors import IngestionError
from app.models.domain import PageText

logger = logging.getLogger(__name__)

MARGIN_RATIO = 0.09  # top and bottom share of the page treated as margin
_LIGATURES = str.maketrans(
    {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "\u00a0": " ", "\u00ad": ""}
)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\ufffd]")
_LINE_HYPHEN = re.compile(r"(\w+)-\n(\w+)")
_REFERENCES = re.compile(r"^(references|bibliography)\s*$", re.IGNORECASE)
_AFTER_REFERENCES = re.compile(
    r"^(appendix\b|appendices\b|supplementary\b|attention visualizations|[A-H]\s*\n\s*[A-Z])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Block:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str


@dataclass(frozen=True)
class RawPage:
    page_number: int
    height: float
    blocks: list[Block]


def extract_pages(path: Path) -> list[PageText]:
    """Return one cleaned `PageText` per PDF page. Empty pages keep an empty string."""
    return clean_pages(_read_raw_pages(path))


def _read_raw_pages(path: Path) -> list[RawPage]:
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        raise IngestionError(f"Could not open PDF '{path.name}'.") from exc
    pages: list[RawPage] = []
    with doc:
        for index, page in enumerate(doc):
            try:
                raw = page.get_text("blocks")
            except Exception:
                logger.exception(
                    "page_extraction_failed", extra={"file": path.name, "page": index + 1}
                )
                raw = []
            blocks = [
                Block(*b[:4], _normalise(b[4])) for b in raw if b[6] == 0 and b[4].strip()
            ]
            pages.append(RawPage(index + 1, page.rect.height, blocks))
    if not any(p.blocks for p in pages):
        raise IngestionError(f"No text could be extracted from '{path.name}'.")
    return pages


def clean_pages(pages: list[RawPage]) -> list[PageText]:
    repeated = _repeated_margin_text(pages)
    hyphenated = _hyphenated_words(pages)
    result = []
    in_references = False
    for page in pages:
        kept = []
        for block in page.blocks:
            text = block.text.strip()
            if _is_side_stamp(block):
                continue
            if _in_margin(block, page.height) and _margin_key(text) in repeated:
                continue
            # Bibliographies match many queries by title but contain no evidence.
            if _REFERENCES.match(text):
                in_references = True
            elif in_references and _AFTER_REFERENCES.match(text):
                in_references = False
            if in_references:
                continue
            kept.append(_flatten(text, hyphenated))
        text = "\n\n".join(_drop_figure_fragments([t for t in kept if t]))
        result.append(PageText(page.page_number, text))
    return result


def _drop_figure_fragments(texts: list[str], max_chars: int = 15, min_run: int = 8) -> list[str]:
    """Drop long runs of tiny blocks: axis ticks and word labels drawn inside figures."""
    kept: list[str] = []
    run: list[str] = []
    for text in [*texts, None]:
        if text is not None and len(text) <= max_chars:
            run.append(text)
            continue
        if len(run) < min_run:
            kept.extend(run)
        run = []
        if text is not None:
            kept.append(text)
    return kept


def _normalise(text: str) -> str:
    return _CONTROL.sub("", text.translate(_LIGATURES))


def _is_side_stamp(block: Block) -> bool:
    """Rotated arXiv identifier printed along the left edge."""
    return block.x1 - block.x0 < 40 and block.y1 - block.y0 > 150


def _in_margin(block: Block, height: float) -> bool:
    return block.y1 < height * MARGIN_RATIO or block.y0 > height * (1 - MARGIN_RATIO)


def _margin_key(text: str) -> str:
    return re.sub(r"\d+", "#", " ".join(text.split())).lower()


def _repeated_margin_text(pages: list[RawPage]) -> set[str]:
    counts: Counter[str] = Counter()
    for page in pages:
        counts.update({_margin_key(b.text) for b in page.blocks if _in_margin(b, page.height)})
    needed = max(3, len(pages) * 0.2)
    return {key for key, count in counts.items() if count >= needed}


def _hyphenated_words(pages: list[RawPage]) -> Counter[str]:
    """Count in-line spellings, used to decide whether a line-break hyphen is real."""
    words: Counter[str] = Counter()
    for page in pages:
        for block in page.blocks:
            for line in block.text.split("\n"):
                words.update(w.lower() for w in re.findall(r"\w+(?:-\w+)*", line))
    return words


def _flatten(text: str, words: Counter[str]) -> str:
    def join(match: re.Match[str]) -> str:
        left, right = match.groups()
        with_hyphen, without = f"{left}-{right}", f"{left}{right}"
        keep = words[with_hyphen.lower()] > words[without.lower()] or not right[0].islower()
        return with_hyphen if keep else without

    text = _LINE_HYPHEN.sub(join, text)
    lines = [" ".join(line.split()) for line in text.split("\n")]
    lines = [line for line in lines if line]
    # Table cells arrive as many very short lines; keep the cell boundaries visible.
    is_table = len(lines) >= 6 and sum(map(len, lines)) / len(lines) < 14
    return (" | " if is_table else " ").join(lines)
