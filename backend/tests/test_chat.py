"""Memory, citations, prompts, feedback and the OpenAI layer."""

import json

import pytest

from app.core.errors import LLMError, LLMNotConfiguredError, NotFoundError
from app.services.generation.citations import resolve_citations
from app.services.generation.llm import OpenAIService
from app.services.generation.prompts import NOT_FOUND

Q = "Why does attention use scaling?"


# --- memory --------------------------------------------------------------------------------


def test_only_the_last_four_interactions_reach_the_prompt(services, fake_openai):
    for i in range(1, 7):
        services.chat.ask("s1", f"attention question number {i}")
    kept = [i.question for i in services.memory.recent("s1")]
    assert kept == [f"attention question number {i}" for i in (3, 4, 5, 6)]
    # The sixth prompt was built from interactions 2 to 5.
    sent = [m["content"] for m in fake_openai.answer_requests[-1]["messages"]]
    assert [c for c in sent if c.startswith("attention question")] == [
        f"attention question number {i}" for i in (2, 3, 4, 5)
    ]


def test_sessions_are_isolated_and_can_be_cleared(services, fake_openai):
    services.chat.ask("s1", "attention secret topic")
    services.chat.ask("s2", Q)
    assert "secret topic" not in json.dumps(fake_openai.requests[-1])
    assert services.memory.clear("s1") == 1
    assert services.memory.recent("s1") == [] and len(services.memory.recent("s2")) == 1


def test_follow_up_is_rewritten_before_retrieval(services, fake_openai):
    services.chat.ask("s1", "What is masked language model in bert?")
    fake_openai.replies = ["Does roberta use next sentence prediction?", "No [1]."]
    result = services.chat.ask("s1", "Does the other one use it?")
    assert result.retrieval.search_query == "Does roberta use next sentence prediction?"
    assert result.cited[0].chunk.document_id == "1907.11692"
    assert result.history_used == 1
    # The model still sees the user's own words.
    assert "Does the other one use it?" in fake_openai.requests[-1]["messages"][-1]["content"]


def test_failed_generation_is_not_remembered(services, fake_openai):
    fake_openai.replies = [(400, "bad")]
    with pytest.raises(LLMError):
        services.chat.ask("s1", Q)
    assert services.memory.recent("s1") == []


# --- grounding -----------------------------------------------------------------------------


def test_citations_must_match_retrieved_passages(services):
    passages = services.retriever.retrieve("attention heads", top_k=2).passages
    text, cited, removed = resolve_citations("A [1, 2]. B [7]. C [2][9]. [CLS]", passages)
    assert text == "A [1][2]. B. C [2]. [CLS]"
    assert [p.rank for p in cited] == [1, 2] and removed == 2


def test_prompt_contains_numbered_passages_with_title_and_page(services, fake_openai):
    services.chat.ask("s1", Q)
    prompt = fake_openai.requests[-1]["messages"][-1]["content"]
    assert "[1] Attention Is All You Need, page 4\nattention scaling" in prompt


def test_no_evidence_and_no_history_declines_without_calling_openai(services, fake_openai):
    result = services.chat.ask("s1", "zebra umbrella")
    assert result.answer == NOT_FOUND and not result.answer_found and not result.llm_called
    assert fake_openai.requests == []


def test_declined_answer_is_flagged(services, fake_openai):
    fake_openai.replies = [f"{NOT_FOUND} They cover attention."]
    assert not services.chat.ask("s1", Q).answer_found


# --- feedback ------------------------------------------------------------------------------


def test_feedback_shapes_later_prompts_in_the_same_session_only(services, fake_openai):
    first = services.chat.ask("s1", Q)
    before = services.retriever.retrieve(Q).passages
    services.feedback.submit("s1", first.answer_id, True, "old")
    services.feedback.submit("s1", first.answer_id, False, "Use fewer words")
    result = services.chat.ask("s1", "attention heads?")
    prompt = json.dumps(fake_openai.requests[-1])
    assert result.feedback_used == 1
    assert "(not helpful) Use fewer words" in prompt and "marked the previous answer" in prompt
    assert "old" not in [f.comment for f in services.feedback.active("s1")]
    assert services.retriever.retrieve(Q).passages == before  # evidence is unaffected

    services.chat.ask("s2", Q)
    assert "fewer words" not in json.dumps(fake_openai.requests[-1])
    services.memory.clear("s1")
    assert services.feedback.active("s1") == [] and services.feedback.totals()["total"] == 1


def test_feedback_requires_an_answer_from_the_same_session(services):
    answer = services.chat.ask("s1", Q)
    with pytest.raises(NotFoundError):
        services.feedback.submit("s2", answer.answer_id, True, "")


def test_answers_outside_the_memory_window_can_still_be_rated(services):
    first = services.chat.ask("s1", Q)
    for _ in range(5):
        services.chat.ask("s1", Q)
    assert services.feedback.submit("s1", first.answer_id, True, "").helpful


# --- OpenAI layer --------------------------------------------------------------------------


def test_usage_and_cost(services):
    result = services.chat.ask("s1", Q)
    assert (result.usage.prompt_tokens, result.usage.completion_tokens) == (100, 10)
    assert result.estimated_cost_usd == pytest.approx(0.00012)
    # A follow-up also counts the rewrite call.
    assert services.chat.ask("s1", Q).usage.prompt_tokens == 200


def test_transient_errors_are_retried(services, fake_openai):
    fake_openai.replies = [(500, None), (429, "rate_limit_exceeded"), "Recovered [1]."]
    assert services.chat.ask("s1", Q).answer == "Recovered [1]."
    assert len(fake_openai.requests) == 3


@pytest.mark.parametrize(
    ("status", "upstream", "code", "http_status"),
    [
        (401, "invalid_api_key", "llm_auth", 502),
        (404, "model_not_found", "llm_model_not_found", 502),
        (429, "rate_limit_exceeded", "llm_rate_limited", 429),
        (429, "insufficient_quota", "llm_quota", 503),
        (500, None, "llm_error", 502),
    ],
)
def test_errors_are_mapped_to_safe_messages(
    services, fake_openai, status, upstream, code, http_status
):
    fake_openai.replies = [(status, upstream)] * 10
    with pytest.raises(LLMError) as caught:
        services.chat.ask("s1", Q)
    assert (caught.value.code, caught.value.status_code) == (code, http_status)
    assert "secret upstream detail" not in caught.value.message


def test_missing_key_raises_instead_of_answering(settings):
    llm = OpenAIService(settings.model_copy(update={"openai_api_key": type(
        settings.openai_api_key)("  ")}))
    assert llm.status()["state"] == "not_configured"
    with pytest.raises(LLMNotConfiguredError):
        llm.complete([{"role": "user", "content": "hi"}])
