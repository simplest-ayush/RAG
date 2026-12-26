import { Download, Play, Search } from "lucide-react";
import { useState } from "react";
import { AnswerText } from "../components/AnswerText";
import { Badge, Button, Card, ErrorNotice, Page, Spinner } from "../components/ui";
import { useEvaluation, useRunEvaluation, useStatus } from "../hooks/queries";
import { api } from "../services/api";
import type { EvaluationResult } from "../types/api";

const METRICS: Record<string, string> = {
  overall: "Overall",
  document_recall: "Document recall",
  document_precision: "Document precision",
  evidence_recall: "Evidence recall",
  reciprocal_rank: "Reciprocal rank",
  answer_correctness: "Answer correctness",
  contextual_awareness: "Contextual awareness",
  citation_presence: "Has citations",
  faithfulness: "Faithfulness (RAGAS)",
  answer_relevancy: "Answer relevancy (RAGAS)",
  context_precision: "Context precision (RAGAS)",
  context_recall: "Context recall (RAGAS)",
  response_quality: "Response quality",
};

const format = (value: number | null | undefined) =>
  value === null || value === undefined ? "n/a" : value.toFixed(2);

export function EvaluationPage() {
  const [runId, setRunId] = useState<string>();
  const { data, error, refetch } = useEvaluation(runId);
  const status = useStatus();
  const start = useRunEvaluation();
  const running = data?.progress.state === "running";
  const noKey = status.data?.openai.state === "not_configured";
  const run = data?.run;
  const results = new Map(run?.results.map((r) => [r.id, r]));

  const launch = (mode: "retrieval" | "full") =>
    start.mutate(mode, { onSuccess: ({ run_id }) => setSelectedWhenDone(run_id) });
  // The new run is saved only when it finishes, so it is selected at that point.
  const [awaiting, setSelectedWhenDone] = useState<string>();
  if (awaiting && data?.history.some((h) => h.run_id === awaiting)) {
    setRunId(awaiting);
    setSelectedWhenDone(undefined);
  }

  return (
    <Page
      title="Evaluation"
      description="Ten fixed questions with known answers, run against the live system."
      actions={
        <>
          <Button onClick={() => launch("retrieval")} disabled={running || start.isPending}>
            <Search className="size-4" aria-hidden /> Test retrieval
          </Button>
          <Button
            variant="primary"
            onClick={() => launch("full")}
            disabled={running || start.isPending || noKey}
          >
            <Play className="size-4" aria-hidden /> Run full evaluation
          </Button>
        </>
      }
    >
      {noKey && (
        <p className="text-sm text-zinc-600">
          The full evaluation needs an OpenAI API key. Retrieval can be tested without one.
        </p>
      )}
      {error && <ErrorNotice message={error.message} onRetry={() => void refetch()} />}
      {start.error && <ErrorNotice message={start.error.message} />}
      {data?.progress.state === "failed" && data.progress.error && (
        <ErrorNotice message={data.progress.error} />
      )}
      {!data && !error && <Spinner label="Loading results" />}

      {running && (
        <Card className="space-y-3 p-5">
          <Spinner
            label={`${data.progress.completed} of ${data.progress.total} questions done`}
          />
          <progress
            className="h-2 w-full accent-teal-700"
            aria-label="Evaluation progress"
            max={data.progress.total || 1}
            value={data.progress.completed}
          />
        </Card>
      )}

      {run && (
        <Card className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="flex flex-wrap items-center gap-2 font-semibold">
              Average scores
              <Badge>{run.mode === "full" ? "Full run" : "Retrieval only"}</Badge>
              {run.status !== "completed" && <Badge tone="bad">Incomplete</Badge>}
            </h2>
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <select
                aria-label="Evaluation run"
                value={run.run_id}
                onChange={(e) => setRunId(e.target.value)}
                className="rounded-lg border border-zinc-300 bg-white px-2 py-2"
              >
                {data?.history.map((h) => (
                  <option key={h.run_id} value={h.run_id}>
                    {new Date(h.started_at).toLocaleString()} ({h.mode})
                  </option>
                ))}
              </select>
              {(["csv", "json"] as const).map((type) => (
                <a
                  key={type}
                  href={api.exportUrl(run.run_id, type)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-300 px-3 py-2 font-medium hover:bg-zinc-100"
                >
                  <Download className="size-4" aria-hidden /> {type.toUpperCase()}
                </a>
              ))}
            </div>
          </div>
          <dl className="mt-5 grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-3 lg:grid-cols-4">
            {Object.entries(METRICS)
              .filter(([key]) => run.aggregate[key] !== null && run.aggregate[key] !== undefined)
              .map(([key, label]) => (
                <div key={key}>
                  <dt className="text-sm text-zinc-600">{label}</dt>
                  <dd className="mt-1 text-2xl font-semibold tabular-nums">
                    {format(run.aggregate[key])}
                  </dd>
                </div>
              ))}
          </dl>
        </Card>
      )}

      {data && (
        <Card>
          <ul className="divide-y divide-zinc-200">
            {data.questions.map((q) => {
              const result = results.get(q.id);
              return (
                <li key={q.id}>
                  <details className="group">
                    <summary className="flex cursor-pointer items-start gap-3 p-4 hover:bg-zinc-50 sm:px-5">
                      <span className="w-8 shrink-0 text-sm font-semibold text-zinc-500">{q.id}</span>
                      <span className="min-w-0 flex-1">
                        <span className="block text-[15px]">{q.question}</span>
                        <span className="text-xs text-zinc-500">{q.type}</span>
                      </span>
                      <span className="text-sm font-semibold tabular-nums">
                        {result ? format(result.scores.overall) : "Not run"}
                      </span>
                    </summary>
                    <div className="space-y-4 px-4 pb-5 text-sm sm:pl-16">
                      <Field label="Reference answer">{q.reference}</Field>
                      {result && <ResultDetail result={result} />}
                    </div>
                  </details>
                </li>
              );
            })}
          </ul>
        </Card>
      )}
    </Page>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <h3 className="font-medium text-zinc-900">{label}</h3>
      <div className="mt-1 leading-6 text-zinc-600">{children}</div>
    </div>
  );
}

function ResultDetail({ result }: { result: EvaluationResult }) {
  const errors = Object.entries(result.metric_errors);
  return (
    <>
      <Field label="Generated answer">
        {result.generated_answer ? (
          <AnswerText text={result.generated_answer} />
        ) : (
          "Not generated in a retrieval-only run."
        )}
      </Field>
      <Field label="Scores">
        <ul className="flex flex-wrap gap-x-5 gap-y-1 tabular-nums">
          {Object.entries(METRICS)
            .filter(([key]) => result.scores[key] !== null && result.scores[key] !== undefined)
            .map(([key, label]) => (
              <li key={key}>
                {label} <strong className="text-zinc-900">{format(result.scores[key])}</strong>
              </li>
            ))}
        </ul>
        {errors.length > 0 && (
          <p className="mt-1 text-amber-800">
            Not scored: {errors.map(([k, e]) => `${METRICS[k] ?? k} (${e})`).join(", ")}
          </p>
        )}
      </Field>
      <Field label="Retrieved passages">
        <ul className="space-y-1">
          {result.retrieved.map((p) => (
            <li key={p.chunk_id}>
              <details>
                <summary className="cursor-pointer">
                  {p.rank}. {p.document_title}, page {p.page_number}{" "}
                  <span className="tabular-nums">({p.score.toFixed(2)})</span>
                </summary>
                <p className="mt-1 border-l-2 border-zinc-200 pl-3 wrap-anywhere whitespace-pre-line">
                  {p.chunk_text}
                </p>
              </details>
            </li>
          ))}
        </ul>
      </Field>
    </>
  );
}
