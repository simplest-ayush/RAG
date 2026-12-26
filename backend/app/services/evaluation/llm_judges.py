"""LLM-based scoring: RAGAS metrics plus one custom response-quality judge.

RAGAS uses the configured OpenAI model as judge and the local embedding model for answer
relevancy. A metric that fails is stored as None with its error, never as a made-up score.
"""

import asyncio
import json
import logging
import math
import os

from app.core.config import Settings
from app.core.errors import AppError
from app.services.embeddings.embedder import Embedder
from app.services.generation.llm import OpenAIService

logger = logging.getLogger(__name__)

# RAGAS otherwise sends usage analytics to a third party, blocking about 1 s per model call.
os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")

RAGAS_METRICS = ("faithfulness", "answer_relevancy", "context_precision", "context_recall")

_QUALITY_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "response_quality",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {"reason": {"type": "string"}, "score": {"type": "integer"}},
            "required": ["reason", "score"],
            "additionalProperties": False,
        },
    },
}
_QUALITY_PROMPT = """Rate only how clear and informative this answer is, not whether it is true.
5 = direct, well organised, precise, complete for the question
4 = clear with a minor gap or some excess
3 = understandable but vague, or poorly organised
2 = hard to follow, or mostly off the point
1 = unusable
Give a one-sentence reason, then an integer score from 1 to 5."""


class RagasScorer:
    def __init__(self, settings: Settings, embedder: Embedder):
        self._settings = settings
        self._embedder = embedder

    def score(
        self, question: str, answer: str, contexts: list[str], reference: str
    ) -> tuple[dict[str, float | None], dict[str, str]]:
        """Return (scores, errors), each keyed by metric name."""
        return asyncio.run(self._score(question, answer, contexts, reference))

    async def _score(self, question, answer, contexts, reference):
        # Imported here: RAGAS is slow to import and only needed for a full evaluation.
        from openai import AsyncOpenAI
        from ragas.embeddings.base import BaseRagasEmbedding
        from ragas.llms import llm_factory
        from ragas.metrics.collections import (
            AnswerRelevancy,
            ContextPrecision,
            ContextRecall,
            Faithfulness,
        )

        embedder = self._embedder

        class LocalEmbedding(BaseRagasEmbedding):
            def embed_text(self, text: str, **_) -> list[float]:
                return embedder.embed([text])[0].tolist()

            async def aembed_text(self, text: str, **_) -> list[float]:
                return self.embed_text(text)

        async with AsyncOpenAI(
            api_key=self._settings.openai_api_key.get_secret_value().strip(),
            timeout=self._settings.openai_timeout_seconds,
            max_retries=self._settings.openai_max_retries,
        ) as client:
            llm = llm_factory(self._settings.openai_model, client=client, max_tokens=4096)
            sample = {"user_input": question, "retrieved_contexts": contexts}
            calls = {
                "faithfulness": Faithfulness(llm=llm).ascore(**sample, response=answer),
                "answer_relevancy": AnswerRelevancy(llm=llm, embeddings=LocalEmbedding()).ascore(
                    user_input=question, response=answer
                ),
                "context_precision": ContextPrecision(llm=llm).ascore(**sample, reference=reference),
                "context_recall": ContextRecall(llm=llm).ascore(**sample, reference=reference),
            }
            outcomes = await asyncio.gather(*calls.values(), return_exceptions=True)

        scores: dict[str, float | None] = {}
        errors: dict[str, str] = {}
        for name, outcome in zip(calls, outcomes, strict=True):
            scores[name] = None
            if isinstance(outcome, BaseException):
                logger.warning("ragas_failed", extra={"metric": name, "error": type(outcome).__name__})
                errors[name] = type(outcome).__name__
            elif outcome.value is None or math.isnan(float(outcome.value)):
                errors[name] = "RAGAS returned no score"
            else:
                scores[name] = round(float(outcome.value), 4)
        return scores, errors


class QualityJudge:
    def __init__(self, llm: OpenAIService):
        self._llm = llm

    def score(self, question: str, answer: str) -> tuple[float | None, str | None]:
        """Return (score mapped from 1-5 to 0-1, reason or error)."""
        try:
            result = self._llm.complete(
                [
                    {"role": "system", "content": _QUALITY_PROMPT},
                    {"role": "user", "content": f"Question: {question}\n\nAnswer: {answer}"},
                ],
                response_format=_QUALITY_SCHEMA,
            )
            data = json.loads(result.text)
            rating = int(data["score"])
            if not 1 <= rating <= 5:
                raise ValueError("rating out of range")
            return (rating - 1) / 4, str(data["reason"])
        except (AppError, ValueError, KeyError, TypeError) as exc:
            logger.warning("quality_judge_failed", extra={"error": type(exc).__name__})
            return None, f"Not scored: {type(exc).__name__}"
