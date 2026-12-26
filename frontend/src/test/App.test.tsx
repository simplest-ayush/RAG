import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { App } from "../App";

const STATUS = {
  backend: { state: "ok" },
  openai: { state: "connected", model: "gpt-4.1-mini", detail: null },
  vector_store: { state: "ready", detail: null, vector_count: 12, dimension: 384, index_type: "IndexFlatIP" },
  embedding_model: { state: "ready", model: "all-MiniLM-L6-v2", detail: null },
  ingestion: { state: "completed", error: null, total: 5, completed: 5, chunks: 12, pages: 186 },
  memory: { max_interactions: 4 },
  feedback: { total: 0, helpful: 0 },
};

const passage = (number: number, cited: boolean) => ({
  number, cited, chunk_id: `c${number}`, document_id: "1706.03762",
  document_title: "Attention Is All You Need", source_url: "https://arxiv.org/pdf/1706.03762.pdf",
  page_number: number + 3, score: 0.6, text: `Passage text ${number}`,
});

const answer = (n: number) => ({
  answer_id: `answer-${n}`, session_id: "s", answer: `Answer ${n} uses scaling [1].`,
  answer_found: true, truncated: false, page_numbers: [4],
  retrieved_passages: [passage(1, true), passage(2, false)],
  retrieval_metadata: { search_query: "q", top_k: 6, min_score: 0.3, best_score: 0.6, history_used: 0, feedback_used: 0 },
  usage: { model: "gpt-4.1-mini", llm_called: true, prompt_tokens: 10, completion_tokens: 5, estimated_cost_usd: null },
  latency_ms: 900,
});

type Handler = (body: any) => { status?: number; json: unknown };

/** Replaces the network only; components, hooks and the API client are real. */
function mockApi(routes: Record<string, Handler>) {
  const calls: { key: string; body: any }[] = [];
  const all: Record<string, Handler> = { "GET /api/system/status": () => ({ json: STATUS }), ...routes };
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${url}`;
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ key, body });
    const handler = Object.entries(all).find(([route]) => key.startsWith(route))?.[1];
    if (!handler) throw new Error(`Unexpected request: ${key}`);
    const { status = 200, json } = handler(body);
    return new Response(JSON.stringify(json), { status });
  });
  return calls;
}

async function ask(text: string) {
  await userEvent.type(screen.getByLabelText("Your question"), `${text}{Enter}`);
}

describe("chat", () => {
  it("shows an answer and opens the cited passage", async () => {
    mockApi({ "POST /api/chat": () => ({ json: answer(1) }) });
    render(<App />);
    await ask("Why scale?");
    await userEvent.click(await screen.findByRole("button", { name: "Show source 1" }));
    expect(screen.getByText("Passage text 1")).toBeVisible();
    expect(screen.getByRole("link", { name: /page 4/ })).toHaveAttribute(
      "href", "https://arxiv.org/pdf/1706.03762.pdf#page=4",
    );
  });

  it("keeps one session, marks the memory window, and starts a new session on request", async () => {
    let n = 0;
    const calls = mockApi({ "POST /api/chat": () => ({ json: answer(++n) }) });
    render(<App />);
    for (let i = 1; i <= 5; i++) {
      await ask(`Question ${i}`);
      await screen.findByText(new RegExp(`Answer ${i} uses`));
    }
    expect(screen.getByText("Only the 4 exchanges below are remembered")).toBeInTheDocument();
    const ids = () => calls.filter((c) => c.key === "POST /api/chat").map((c) => c.body.session_id);
    expect(new Set(ids()).size).toBe(1);

    await userEvent.click(screen.getByRole("button", { name: "New conversation" }));
    expect(screen.queryByText("Question 1")).not.toBeInTheDocument();
    await ask("Fresh");
    await screen.findByText(/Answer 6 uses/);
    expect(new Set(ids()).size).toBe(2);
  });

  it("shows the API error and can retry", async () => {
    let fail = true;
    mockApi({
      "POST /api/chat": () =>
        fail
          ? { status: 429, json: { error: { code: "llm_rate_limited", message: "Rate limit reached." } } }
          : { json: answer(1) },
    });
    render(<App />);
    await ask("Why?");
    expect(await screen.findByText("Rate limit reached.")).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/Answer 1 uses/)).toBeInTheDocument();
    expect(screen.queryByText("Rate limit reached.")).not.toBeInTheDocument();
  });

  it("sends a rating and then a note for the same answer", async () => {
    const calls = mockApi({
      "POST /api/chat": () => ({ json: answer(1) }),
      "POST /api/feedback": (b) => ({ json: { answer_id: b.answer_id, helpful: b.helpful, comment: b.comment } }),
    });
    render(<App />);
    await ask("Why?");
    await userEvent.click(await screen.findByRole("button", { name: "Not helpful" }));
    await userEvent.type(await screen.findByLabelText("Feedback note"), "Be shorter");
    await userEvent.click(screen.getByRole("button", { name: "Save note" }));
    expect(await screen.findByText(/Your note will shape/)).toBeInTheDocument();
    const sent = calls.filter((c) => c.key === "POST /api/feedback").map((c) => c.body);
    expect(sent).toHaveLength(2);
    expect(sent[1]).toMatchObject({ answer_id: "answer-1", helpful: false, comment: "Be shorter" });
  });

  it("clears the conversation on the server and on screen", async () => {
    const calls = mockApi({
      "POST /api/chat": () => ({ json: answer(1) }),
      "DELETE /api/chat/": () => ({ json: {} }),
    });
    render(<App />);
    await ask("Why?");
    await screen.findByText(/Answer 1 uses/);
    await userEvent.click(screen.getByRole("button", { name: "Clear" }));
    await waitFor(() => expect(screen.queryByText(/Answer 1 uses/)).not.toBeInTheDocument());
    expect(calls.some((c) => c.key.startsWith("DELETE /api/chat/"))).toBe(true);
  });
});

describe("other pages", () => {
  it("lists documents and starts a rebuild", async () => {
    const calls = mockApi({
      "GET /api/documents": () => ({
        json: {
          ingestion: { state: "completed", step: null, error: null, finished_at: null },
          documents: [{
            document_id: "1", title: "Attention Is All You Need", short_name: "T",
            source_url: "https://arxiv.org/x", status: "completed", page_count: 15,
            chunk_count: 53, indexed: true, error: null,
          }],
        },
      }),
      "POST /api/vector-store/rebuild": () => ({ status: 202, json: { state: "running" } }),
    });
    window.history.pushState({}, "", "/documents");
    render(<App />);
    expect(await screen.findByText("53 chunks")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Rebuild index" }));
    await waitFor(() =>
      expect(calls.some((c) => c.key === "POST /api/vector-store/rebuild")).toBe(true),
    );
  });

  it("disables the full evaluation without an API key and shows scores as n/a, not zero", async () => {
    const scores = { overall: null, evidence_recall: 0.5, faithfulness: null };
    const run = {
      run_id: "r1", mode: "retrieval", status: "completed", started_at: "2026-01-01T00:00:00Z", aggregate: scores,
      results: [{ id: "Q1", type: "factual", question: "Q?", reference: "R", search_query: "Q?", generated_answer: null, retrieved: [], metric_errors: {}, scores }],
    };
    mockApi({
      "GET /api/system/status": () => ({ json: { ...STATUS, openai: { state: "not_configured", model: "m", detail: "No key" } } }),
      "GET /api/evaluation/results": () => ({
        json: {
          questions: [{ id: "Q1", type: "factual", question: "Q?", reference: "R" }],
          progress: { state: "idle", completed: 0, total: 0 }, history: [run], run,
        },
      }),
    });
    window.history.pushState({}, "", "/evaluation");
    render(<App />);
    const summary = (await screen.findByText("Q?")).closest("summary")!;
    expect(within(summary).getByText("n/a")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: "Run full evaluation" })).toBeDisabled());
    expect(screen.queryByText("Faithfulness (RAGAS)")).not.toBeInTheDocument();
  });

  it("reports an unreachable backend", async () => {
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("offline")));
    window.history.pushState({}, "", "/status");
    render(<App />);
    expect(await screen.findByText(/cannot be reached/, {}, { timeout: 4000 })).toBeInTheDocument();
  });
});
