"""Runs the ten predefined questions and stores raw results as JSON and CSV.

Modes:
  retrieval  search metrics only; needs no API key and generates no answers
  full       real answers from the chat pipeline, scored with custom metrics and RAGAS
"""

import csv
import io
import json
import logging
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.files import write_bytes_atomic, write_json_atomic
from app.models.domain import Interaction, RetrievalResult
from app.services.evaluation.llm_judges import RAGAS_METRICS, QualityJudge, RagasScorer
from app.services.evaluation.metrics import EvalQuestion, answer_metrics, mean, retrieval_metrics
from app.services.generation.chat import ChatService
from app.services.generation.llm import OpenAIService
from app.services.memory.conversation import ConversationMemory
from app.services.retrieval.retriever import Retriever, contextualise_without_llm

logger = logging.getLogger(__name__)

Mode = Literal["retrieval", "full"]
RETRIEVAL_KEYS = ("document_recall", "document_precision", "evidence_recall", "reciprocal_rank")
ANSWER_KEYS = ("answer_correctness", "contextual_awareness", "citation_presence")
JUDGE_KEYS = (*RAGAS_METRICS, "response_quality")
METRIC_KEYS = (*RETRIEVAL_KEYS, *ANSWER_KEYS, *JUDGE_KEYS)
# The per-question score averages one metric per assignment aspect, avoiding double counting.
SCORE_KEYS = {
    "retrieval": ("document_recall", "evidence_recall", "reciprocal_rank"),
    "full": ("evidence_recall", "answer_correctness", "faithfulness", "answer_relevancy",
             "response_quality"),
}
_RUN_ID = re.compile(r"^\d{8}T\d{6}Z-(retrieval|full)$")


class EvaluationRunner:
    def __init__(
        self,
        directory: Path,
        retriever: Retriever,
        chat: ChatService,
        memory: ConversationMemory,
        llm: OpenAIService,
        ragas: RagasScorer,
        judge: QualityJudge,
        config: dict,
    ):
        self._questions_path = directory / "questions.json"
        self._results_dir = directory / "results"
        self._retriever = retriever
        self._chat = chat
        self._memory = memory
        self._llm = llm
        self._ragas = ragas
        self._judge = judge
        self._config = config
        self._lock = threading.Lock()
        self._progress = {
            "state": "idle", "run_id": None, "mode": None, "completed": 0, "total": 0,
            "current_question": None, "error": None,
        }

    # --- reading ---------------------------------------------------------------------------

    def questions(self) -> list[EvalQuestion]:
        return [EvalQuestion(**q) for q in json.loads(self._questions_path.read_text("utf-8"))]

    def progress(self) -> dict:
        return dict(self._progress)

    def history(self) -> list[dict]:
        """Summaries of saved runs, newest first."""
        runs = []
        for path in sorted(self._results_dir.glob("*.json"), reverse=True):
            if not _RUN_ID.match(path.stem):
                continue
            try:
                run = json.loads(path.read_text("utf-8"))
                runs.append({k: run[k] for k in ("run_id", "mode", "status", "started_at",
                                                 "finished_at", "aggregate")})
            except (OSError, ValueError, KeyError):
                logger.warning("evaluation_result_unreadable", extra={"file": path.name})
        return runs

    def load(self, run_id: str | None = None) -> dict:
        """Load one run; by default the latest full run, else the latest retrieval run."""
        if run_id is None:
            runs = self.history()
            if not runs:
                raise NotFoundError("No evaluation has been run yet.")
            run_id = next((r["run_id"] for r in runs if r["mode"] == "full"), runs[0]["run_id"])
        # The pattern check also prevents path traversal.
        path = self._results_dir / f"{run_id}.json"
        if not _RUN_ID.match(run_id) or not path.exists():
            raise NotFoundError("That evaluation run does not exist.")
        return json.loads(path.read_text("utf-8"))

    # --- running ---------------------------------------------------------------------------

    def start_background(self, mode: Mode) -> str:
        run_id = self._begin(mode)
        threading.Thread(target=self._guarded_run, args=(run_id, mode), daemon=True).start()
        return run_id

    def run(self, mode: Mode) -> dict:
        run_id = self._begin(mode)
        self._guarded_run(run_id, mode)
        if self._progress["state"] == "failed":
            raise AppError(self._progress["error"], code="evaluation_failed")
        return self.load(run_id)

    def _begin(self, mode: Mode) -> str:
        if mode == "full":
            self._llm.require_configured()
        if not self._lock.acquire(blocking=False):
            raise ConflictError("An evaluation is already running.", code="evaluation_running")
        run_id = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{mode}"
        self._progress = {
            "state": "running", "run_id": run_id, "mode": mode, "completed": 0, "total": 0,
            "current_question": None, "error": None,
        }
        return run_id

    def _guarded_run(self, run_id: str, mode: Mode) -> None:
        try:
            self._run(run_id, mode)
            self._progress = {**self._progress, "state": "completed", "current_question": None}
        except AppError as exc:
            self._progress = {**self._progress, "state": "failed", "error": exc.message}
        except Exception:
            logger.exception("evaluation_failed")
            self._progress = {
                **self._progress, "state": "failed",
                "error": "Evaluation failed unexpectedly. See the backend log.",
            }
        finally:
            self._lock.release()

    def _run(self, run_id: str, mode: Mode) -> None:
        questions = self.questions()
        self._progress = {**self._progress, "total": len(questions)}
        run = {
            "run_id": run_id,
            "mode": mode,
            "status": "running",
            "started_at": _now(),
            "finished_at": None,
            "config": {**self._config, "llm_model": self._llm.model if mode == "full" else None},
            "aggregate": {},
            "results": [],
        }
        sessions = {q.conversation: str(uuid.uuid4()) for q in questions}
        offline_history: dict[str, list[Interaction]] = {}
        try:
            for number, question in enumerate(questions, start=1):
                self._progress = {**self._progress, "current_question": question.id}
                if mode == "full":
                    result = self._full(question, sessions[question.conversation])
                else:
                    result = self._offline(
                        question, offline_history.setdefault(question.conversation, [])
                    )
                run["results"].append(result)
                self._progress = {**self._progress, "completed": number}
            run["status"] = "completed"
        except Exception:
            run["status"] = "failed"  # answers obtained so far are still saved
            raise
        finally:
            for session_id in sessions.values():
                self._memory.clear(session_id)
            run["finished_at"] = _now()
            run["aggregate"] = {
                key: mean(r["scores"][key] for r in run["results"])
                for key in (*METRIC_KEYS, "overall")
            }
            write_json_atomic(self._results_dir / f"{run_id}.json", run)
            write_bytes_atomic(self._results_dir / f"{run_id}.csv", to_csv(run).encode("utf-8-sig"))

    def _offline(self, question: EvalQuestion, history: list[Interaction]) -> dict:
        query = contextualise_without_llm(question.question, history)
        history.append(Interaction("", question.question, "", ""))
        retrieval = self._retriever.retrieve(query)
        return _result("retrieval", question, retrieval, retrieval_metrics(question, retrieval.passages))

    def _full(self, question: EvalQuestion, session_id: str) -> dict:
        answer = self._chat.ask(session_id, question.question)
        passages = answer.retrieval.passages
        scores = {
            **retrieval_metrics(question, passages),
            **answer_metrics(question, answer.answer, answer.answer_found, len(answer.cited)),
        }
        errors: dict[str, str] = {}
        # RAGAS assumes an answer exists, so it does not apply to the unsupported question.
        if question.answerable and passages:
            ragas_scores, errors = self._ragas.score(
                answer.retrieval.search_query,
                answer.answer,
                [p.chunk.chunk_text for p in passages],
                question.reference,
            )
            scores.update(ragas_scores)
        scores["response_quality"], reason = self._judge.score(question.question, answer.answer)
        return _result(
            "full", question, answer.retrieval, scores,
            generated_answer=answer.answer,
            cited_passages=[p.rank for p in answer.cited],
            history_used=answer.history_used,
            response_quality_reason=reason,
            metric_errors=errors,
            usage={"prompt_tokens": answer.usage.prompt_tokens,
                   "completion_tokens": answer.usage.completion_tokens},
            latency_ms=answer.latency_ms,
        )


def _result(mode: Mode, q: EvalQuestion, retrieval: RetrievalResult, scores: dict, **extra) -> dict:
    rounded = {
        key: round(value, 4) if (value := scores.get(key)) is not None else None
        for key in METRIC_KEYS
    }
    rounded["overall"] = mean(rounded[key] for key in SCORE_KEYS[mode])
    return {
        "id": q.id,
        "type": q.type,
        "conversation": q.conversation,
        "question": q.question,
        "reference": q.reference,
        "answerable": q.answerable,
        "requires_memory": q.requires_memory,
        "expected_documents": q.expected_documents,
        "search_query": retrieval.search_query,
        "best_score": round(retrieval.best_score, 4) if retrieval.best_score is not None else None,
        "retrieved": [
            {
                "rank": p.rank,
                "score": round(p.score, 4),
                "chunk_id": p.chunk.chunk_id,
                "document_id": p.chunk.document_id,
                "document_title": p.chunk.document_title,
                "page_number": p.chunk.page_number,
                "chunk_text": p.chunk.chunk_text,
            }
            for p in retrieval.passages
        ],
        "generated_answer": None,
        "cited_passages": [],
        "history_used": 0,
        "response_quality_reason": None,
        "metric_errors": {},
        "usage": None,
        "latency_ms": None,
        **extra,
        "scores": rounded,
    }


def to_csv(run: dict) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["run_id", "id", "type", "question", "reference", "generated_answer",
                     "retrieved_documents", *METRIC_KEYS, "overall"])
    for r in run["results"]:
        documents = "; ".join(f"{p['document_id']} p.{p['page_number']}" for p in r["retrieved"])
        writer.writerow([run["run_id"], r["id"], r["type"], r["question"], r["reference"],
                         _csv_safe(r["generated_answer"] or ""), documents,
                         *(r["scores"][k] for k in METRIC_KEYS), r["scores"]["overall"]])
    return buffer.getvalue()


def _csv_safe(text: str) -> str:
    """Stop spreadsheet programs from running model output as a formula."""
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
