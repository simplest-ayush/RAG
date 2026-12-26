import csv
import io
import json

import pytest

from app.core.errors import LLMNotConfiguredError
from app.models.domain import RetrievedPassage
from app.services.evaluation.metrics import EvalQuestion, answer_metrics, mean, retrieval_metrics
from app.services.evaluation.runner import _csv_safe, to_csv
from tests.conftest import make_chunks


def question(**changes):
    values = dict(
        id="Q", conversation="A", type="t", question="q", reference="r",
        expected_documents=["1706.03762", "1810.04805"], evidence=[["eight heads"], ["absent"]],
        key_facts=[["\\b8\\b", "eight"], ["softmax"]], requires_memory=False, answerable=True,
    )
    return EvalQuestion(**{**values, **changes})


def test_retrieval_metrics():
    chunks = make_chunks()
    passages = [RetrievedPassage(chunks[i], 0.5, rank) for rank, i in enumerate((5, 1), start=1)]
    assert retrieval_metrics(question(), passages) == {
        "document_recall": 0.5, "document_precision": 0.5, "evidence_recall": 0.5,
        "reciprocal_rank": 0.5,
    }
    assert retrieval_metrics(question(), [])["reciprocal_rank"] == 0


def test_answer_metrics():
    assert answer_metrics(question(), "It has EIGHT.", True, 1) == {
        "answer_correctness": 0.5, "citation_presence": 1.0, "contextual_awareness": None,
    }
    memory = answer_metrics(question(requires_memory=True), "8, softmax", True, 0)
    assert memory["contextual_awareness"] == 1.0 and memory["citation_presence"] == 0.0
    # Declining an answerable question scores zero; declining the unsupported one scores one.
    assert answer_metrics(question(), "eight softmax", False, 0)["answer_correctness"] == 0
    unsupported = question(answerable=False)
    assert answer_metrics(unsupported, "", False, 0)["answer_correctness"] == 1
    assert answer_metrics(unsupported, "LoRA is", True, 1)["answer_correctness"] == 0


def test_mean_ignores_missing_values():
    assert mean([1, None, 0]) == 0.5 and mean([None]) is None


def test_question_set_covers_the_brief(services):
    questions = services.evaluation.questions()
    kinds = " ".join(q.type for q in questions)
    assert len(questions) == len({q.question for q in questions}) == 10
    for kind in ("factual", "conceptual", "comparative", "cross-document", "retrieval accuracy",
                 "conversational memory", "unsupported"):
        assert kind in kinds
    documents = {d for q in questions for d in q.expected_documents}
    assert len(documents) == 5


def test_full_run_saves_real_outputs_and_missing_scores(services, fake_openai, monkeypatch):
    monkeypatch.setattr(
        services.evaluation._ragas, "score",
        lambda *_: ({"faithfulness": 0.75}, {"context_recall": "TimeoutError"}),
    )
    run = services.evaluation.run("full")
    by_id = {r["id"]: r for r in run["results"]}
    assert run["status"] == "completed" and len(by_id) == 10
    assert by_id["Q2"]["history_used"] == 1 and by_id["Q1"]["history_used"] == 0
    first = by_id["Q1"]
    assert first["generated_answer"] == "Attention answer [1]."
    assert first["scores"]["context_recall"] is None
    assert first["metric_errors"] == {"context_recall": "TimeoutError"}
    # The fake model does not return JSON, so the judge must report "no score".
    assert first["scores"]["response_quality"] is None
    rows = list(csv.DictReader(io.StringIO(to_csv(run))))
    assert len(rows) == 10 and rows[0]["context_recall"] == ""
    with services.evaluation._chat._memory._db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM interactions").fetchone()[0] == 0


def test_response_quality_is_scaled(services, fake_openai):
    fake_openai.replies = [json.dumps({"reason": "Clear.", "score": 4})]
    assert services.evaluation._judge.score("q", "a") == (0.75, "Clear.")
    fake_openai.replies = [json.dumps({"reason": "Clear.", "score": 9})]
    assert services.evaluation._judge.score("q", "a")[0] is None


def test_full_run_needs_a_key(services, monkeypatch):
    monkeypatch.setattr(services.llm, "_client", None)
    with pytest.raises(LLMNotConfiguredError):
        services.evaluation.run("full")
    services.evaluation.run("retrieval")  # the lock was not left held


def test_csv_formula_injection_is_neutralised():
    assert _csv_safe("=1+1") == "'=1+1" and _csv_safe("fine") == "fine"
