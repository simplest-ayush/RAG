"""Transparent custom metrics. Every score is in [0, 1], or None when not applicable.

See docs/evaluation.md for definitions and limitations.
"""

import re
from dataclasses import dataclass

from app.models.domain import RetrievedPassage


@dataclass(frozen=True)
class EvalQuestion:
    id: str
    conversation: str  # questions with the same value share one chat session
    type: str
    question: str
    reference: str
    expected_documents: list[str]
    evidence: list[list[str]]  # each inner list holds alternative patterns for one item
    key_facts: list[list[str]]
    requires_memory: bool
    answerable: bool


def retrieval_metrics(question: EvalQuestion, passages: list[RetrievedPassage]) -> dict:
    if not question.answerable:
        return dict.fromkeys(
            ("document_recall", "document_precision", "evidence_recall", "reciprocal_rank")
        )
    expected = set(question.expected_documents)
    found = [p.chunk.document_id for p in passages]
    texts = [p.chunk.chunk_text for p in passages if p.chunk.document_id in expected]
    ranks = [
        p.rank
        for p in passages
        if p.chunk.document_id in expected
        and any(_matches(item, p.chunk.chunk_text) for item in question.evidence)
    ]
    return {
        "document_recall": len(expected & set(found)) / len(expected),
        "document_precision": sum(d in expected for d in found) / len(found) if found else 0.0,
        "evidence_recall": _coverage(question.evidence, "\n".join(texts)),
        "reciprocal_rank": 1 / min(ranks) if ranks else 0.0,
    }


def answer_metrics(question: EvalQuestion, answer: str, answer_found: bool, cited: int) -> dict:
    if not question.answerable:
        # The right behaviour is to decline.
        return {
            "answer_correctness": float(not answer_found),
            "citation_presence": None,
            "contextual_awareness": None,
        }
    correctness = _coverage(question.key_facts, answer, re.IGNORECASE) if answer_found else 0.0
    return {
        "answer_correctness": correctness,
        "citation_presence": float(cited > 0),
        # A follow-up can only be answered correctly if its references were resolved.
        "contextual_awareness": correctness if question.requires_memory else None,
    }


def mean(values) -> float | None:
    present = [v for v in values if v is not None]
    return round(sum(present) / len(present), 4) if present else None


def _matches(alternatives: list[str], text: str, flags: int = 0) -> bool:
    return any(re.search(pattern, text, flags) for pattern in alternatives)


def _coverage(items: list[list[str]], text: str, flags: int = 0) -> float:
    return sum(_matches(item, text, flags) for item in items) / len(items)
