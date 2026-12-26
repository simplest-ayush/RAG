import { ArrowUp, Plus, Trash2 } from "lucide-react";
import { Fragment, useEffect, useRef, useState } from "react";
import { AnswerText } from "../components/AnswerText";
import { Feedback } from "../components/Feedback";
import { Passages } from "../components/Passages";
import { Badge, Button, Card, ErrorNotice, Spinner } from "../components/ui";
import { useStatus } from "../hooks/queries";
import { useConversation } from "../hooks/useConversation";
import type { Turn } from "../services/conversation";
import type { ChatResponse } from "../types/api";

const EXAMPLES = [
  "Why does the Transformer scale its dot products?",
  "What did RoBERTa change about BERT's pre-training?",
  "How does GPT-3's few-shot setting differ from fine-tuning?",
  "What is the C4 dataset?",
];

export function ChatPage() {
  const chat = useConversation();
  const status = useStatus();
  const [draft, setDraft] = useState("");
  const latest = useRef<HTMLDivElement>(null);
  const count = chat.turns.length;

  useEffect(() => {
    if (count) latest.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }, [count]);

  const send = (question: string) => {
    if (!question.trim() || chat.pending) return;
    chat.send(question.trim());
    setDraft("");
  };

  const windowSize = status.data?.memory.max_interactions ?? 4;
  const answered = chat.turns.filter((t) => t.response);
  const firstRemembered = answered.length > windowSize ? answered.at(-windowSize)?.id : undefined;
  const openai = status.data?.openai;

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center justify-between gap-2 border-b border-zinc-200 bg-white px-4 py-3 sm:px-8">
        <h1 className="font-semibold">Chat</h1>
        <div className="flex gap-1">
          <Button
            variant="ghost"
            onClick={chat.clear}
            disabled={!count || chat.pending || chat.clearing}
          >
            <Trash2 className="size-4" aria-hidden /> Clear
          </Button>
          <Button onClick={chat.startNew} disabled={!count}>
            <Plus className="size-4" aria-hidden /> New conversation
          </Button>
        </div>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-3xl space-y-6 px-4 py-8" aria-live="polite">
          {openai && openai.state !== "connected" && (
            <ErrorNotice message={`Answers are unavailable. ${openai.detail ?? ""}`} />
          )}
          {chat.clearError && <ErrorNotice message={chat.clearError} />}
          {!count && (
            <div className="pt-6 sm:pt-14">
              <h2 className="text-2xl font-semibold tracking-tight text-balance">
                Ask about Transformer, BERT, GPT-3, T5 or RoBERTa
              </h2>
              <p className="mt-2 text-zinc-600">
                Every answer cites the paper and page it came from.
              </p>
              <ul className="mt-6 grid gap-2 sm:grid-cols-2">
                {EXAMPLES.map((example) => (
                  <li key={example}>
                    <button
                      type="button"
                      onClick={() => send(example)}
                      className="h-full w-full rounded-lg border border-zinc-200 bg-white p-4 text-left text-sm transition-colors hover:border-teal-600"
                    >
                      {example}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {chat.turns.map((turn, index) => (
            <Fragment key={turn.id}>
              {turn.id === firstRemembered && (
                <p className="flex items-center gap-3 text-xs text-zinc-500 before:h-px before:flex-1 before:bg-zinc-200 after:h-px after:flex-1 after:bg-zinc-200">
                  Only the {windowSize} exchanges below are remembered
                </p>
              )}
              <div ref={index === count - 1 ? latest : undefined} className="scroll-mt-4 space-y-3">
                <TurnView turn={turn} />
              </div>
            </Fragment>
          ))}
        </div>
      </div>

      <form
        className="border-t border-zinc-200 bg-white px-4 py-4"
        onSubmit={(event) => {
          event.preventDefault();
          send(draft);
        }}
      >
        <div className="mx-auto flex max-w-3xl items-end gap-2 rounded-xl border border-zinc-300 bg-white p-2 focus-within:border-teal-700">
          <textarea
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                send(draft);
              }
            }}
            rows={1}
            maxLength={2000}
            aria-label="Your question"
            placeholder="Ask a question about the papers"
            className="field-sizing-content max-h-40 min-h-10 flex-1 resize-none px-2 py-2 text-[15px] outline-none"
          />
          <Button
            type="submit"
            variant="primary"
            disabled={!draft.trim() || chat.pending}
            aria-label="Send"
            className="size-10 !px-0"
          >
            <ArrowUp className="size-5" aria-hidden />
          </Button>
        </div>
      </form>
    </div>
  );
}

function TurnView({ turn }: { turn: Turn }) {
  const chat = useConversation();
  return (
    <>
      <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-teal-700 px-4 py-2.5 text-[15px] wrap-anywhere whitespace-pre-wrap text-white">
        {turn.question}
      </p>
      {turn.error ? (
        <ErrorNotice
          message={turn.error}
          onRetry={chat.pending ? undefined : () => chat.send(turn.question)}
        />
      ) : turn.response ? (
        <Answer turn={turn} response={turn.response} />
      ) : (
        <Spinner label="Searching the papers and writing an answer" />
      )}
    </>
  );
}

function Answer({ turn, response }: { turn: Turn; response: ChatResponse }) {
  const chat = useConversation();
  const [open, setOpen] = useState(false);
  const [focused, setFocused] = useState<{ number: number } | null>(null);
  const { usage, retrieval_metadata: meta } = response;

  return (
    <Card className="p-4 sm:p-5">
      {!response.answer_found && (
        <p className="mb-3">
          <Badge tone="warn">Not found in the papers</Badge>
        </p>
      )}
      <AnswerText
        text={response.answer}
        onCite={(number) => {
          setFocused({ number });
          setOpen(true);
        }}
      />
      {response.truncated && (
        <p className="mt-3 text-sm text-amber-800">This answer reached the length limit.</p>
      )}
      <Passages
        passages={response.retrieved_passages}
        open={open}
        onToggle={() => setOpen(!open)}
        focused={focused}
      />
      {open && (
        <p className="mt-3 text-xs leading-5 text-zinc-500">
          Searched for “{meta.search_query}”. Used {meta.history_used} earlier exchanges and{" "}
          {meta.feedback_used} feedback notes.{" "}
          {usage.llm_called &&
            `${usage.model}, ${usage.prompt_tokens + usage.completion_tokens} tokens`}
          {usage.estimated_cost_usd !== null && `, about $${usage.estimated_cost_usd.toFixed(4)}`}
          {usage.llm_called && `, ${(response.latency_ms / 1000).toFixed(1)} s.`}
        </p>
      )}
      <Feedback
        sessionId={chat.sessionId}
        answerId={response.answer_id}
        rating={turn.rating}
        onRated={(rating) => chat.rate(turn.id, rating)}
      />
    </Card>
  );
}
