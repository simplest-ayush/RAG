"""Recursive text splitting with sentence-aware overlap and page-level metadata."""

import hashlib
import re

from app.models.domain import Chunk, PageText, PaperSource

# Tried in order: paragraph, sentence, word. A hard character cut is the last resort.
_SEPARATORS = (
    re.compile(r"\n\n+"),
    re.compile(r"(?<=[.!?])\s+(?=[A-Z•“\[])"),
    re.compile(r"\s+"),
)


class RecursiveChunker:
    def __init__(self, chunk_size: int, chunk_overlap: int, min_chars: int = 40):
        if not 0 <= chunk_overlap < chunk_size:
            raise ValueError("chunk_overlap must be >= 0 and smaller than chunk_size")
        self._size = chunk_size
        self._overlap = chunk_overlap
        self._min_chars = min_chars

    def chunk_document(self, paper: PaperSource, pages: list[PageText]) -> list[Chunk]:
        """Split each page separately so every chunk has exactly one page number."""
        chunks: dict[str, Chunk] = {}
        for page in pages:
            for text in self.split(page.text):
                key = f"{paper.document_id}|{page.page_number}|{text}"
                chunk_id = hashlib.sha256(key.encode()).hexdigest()[:20]
                chunks[chunk_id] = Chunk(
                    chunk_id=chunk_id,
                    document_id=paper.document_id,
                    document_title=paper.title,
                    source_url=paper.source_url,
                    page_number=page.page_number,
                    chunk_text=text,
                )
        return list(chunks.values())

    def split(self, text: str) -> list[str]:
        atoms: list[tuple[str, str]] = []  # (joiner placed before the atom, atom)
        for paragraph in _SEPARATORS[0].split(text.strip()):
            for i, sentence in enumerate(self._split_oversized(paragraph.strip(), 1)):
                if sentence:
                    atoms.append(("\n\n" if i == 0 else " ", sentence))
        return [c for c in self._pack(atoms) if len(c) >= self._min_chars]

    def _split_oversized(self, text: str, level: int) -> list[str]:
        """Split at this level, recursing only into pieces that are still too long."""
        if level >= len(_SEPARATORS):
            return [text[i : i + self._size] for i in range(0, len(text), self._size)]
        pieces = []
        for piece in _SEPARATORS[level].split(text):
            fits = len(piece) <= self._size
            pieces.extend([piece] if fits else self._split_oversized(piece, level + 1))
        return pieces

    def _pack(self, atoms: list[tuple[str, str]]) -> list[str]:
        chunks: list[str] = []
        current: list[tuple[str, str]] = []
        for atom in atoms:
            if current and _length([*current, atom]) > self._size:
                chunks.append(_join(current))
                current = self._tail(current)
                # Overlap is dropped when it would push the new chunk over the limit.
                while current and _length([*current, atom]) > self._size:
                    current.pop(0)
            current.append(atom)
        if current:
            chunks.append(_join(current))
        return chunks

    def _tail(self, atoms: list[tuple[str, str]]) -> list[tuple[str, str]]:
        tail: list[tuple[str, str]] = []
        for atom in reversed(atoms):
            if _length([atom, *tail]) > self._overlap:
                break
            tail.insert(0, atom)
        return tail


def _join(atoms: list[tuple[str, str]]) -> str:
    return "".join(joiner + text for joiner, text in atoms).strip()


def _length(atoms: list[tuple[str, str]]) -> int:
    return sum(len(j) + len(t) for j, t in atoms) - len(atoms[0][0]) if atoms else 0
