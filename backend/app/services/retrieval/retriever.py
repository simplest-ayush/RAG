"""Semantic retrieval: embed the query, search FAISS, filter by score, balance by paper."""

import re

from app.models.domain import Interaction, PaperSource, RetrievalResult, RetrievedPassage
from app.services.embeddings.embedder import Embedder
from app.services.vector_store.faiss_store import FaissVectorStore


class Retriever:
    def __init__(
        self,
        papers: tuple[PaperSource, ...],
        embedder: Embedder,
        store: FaissVectorStore,
        top_k: int,
        min_score: float,
        max_context_chars: int,
    ):
        self._papers = papers
        self._embedder = embedder
        self._store = store
        self._top_k = top_k
        self._min_score = min_score
        self._max_chars = max_context_chars

    def retrieve(self, query: str, top_k: int | None = None) -> RetrievalResult:
        k = top_k or self._top_k
        vector = self._embedder.embed([query])[0]
        # The index is small and searched exactly, so ranking every chunk costs about 1 ms.
        ranked = self._store.search(vector, self._store.size)
        eligible = [(chunk, score) for chunk, score in ranked if score >= self._min_score]

        mentioned = self.mentioned_papers(query)
        balanced = mentioned if len(mentioned) > 1 else []
        selected = self._balance(eligible, balanced, k) if balanced else eligible[:k]
        selected = self._within_budget(selected)
        return RetrievalResult(
            passages=[RetrievedPassage(c, s, i) for i, (c, s) in enumerate(selected, start=1)],
            search_query=query,
            top_k=k,
            min_score=self._min_score,
            best_score=ranked[0][1] if ranked else None,
            balanced_documents=balanced,
        )

    def mentioned_papers(self, query: str) -> list[str]:
        return [
            p.document_id
            for p in self._papers
            if any(re.search(alias, query, re.IGNORECASE) for alias in p.aliases)
        ]

    @staticmethod
    def _balance(eligible, document_ids: list[str], k: int):
        """For comparisons, give each named paper an equal share before filling by score."""
        share = max(1, k // len(document_ids))
        chosen = []
        for document_id in document_ids:
            chosen += [hit for hit in eligible if hit[0].document_id == document_id][:share]
        chosen = sorted(chosen, key=lambda hit: -hit[1])[:k]
        taken = {hit[0].chunk_id for hit in chosen}
        chosen += [hit for hit in eligible if hit[0].chunk_id not in taken][: k - len(chosen)]
        return sorted(chosen, key=lambda hit: -hit[1])

    def _within_budget(self, hits):
        used, kept = 0, []
        for hit in hits:
            used += len(hit[0].chunk_text)
            if kept and used > self._max_chars:
                break
            kept.append(hit)
        return kept


def contextualise_without_llm(question: str, history: list[Interaction]) -> str:
    """Deterministic follow-up handling, used only by the offline retrieval evaluation."""
    return f"{history[-1].question} {question}" if history else question
