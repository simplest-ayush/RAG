import type { ReactNode } from "react";
import { Badge, Card, ErrorNotice, Page, Spinner, type Tone } from "../components/ui";
import { useStatus } from "../hooks/queries";

const STATES: Record<string, [string, Tone]> = {
  ok: ["Running", "good"],
  connected: ["Connected", "good"],
  ready: ["Ready", "good"],
  completed: ["Complete", "good"],
  running: ["In progress", "warn"],
  not_loaded: ["Loading", "warn"],
  not_configured: ["API key missing", "warn"],
  outdated: ["Rebuild needed", "warn"],
  idle: ["Not started", "neutral"],
  missing: ["Not built", "neutral"],
  corrupted: ["Damaged", "bad"],
  failed: ["Failed", "bad"],
  error: ["Error", "bad"],
};

function Row({ name, state, children }: { name: string; state: string; children?: ReactNode }) {
  const [label, tone] = STATES[state] ?? [state, "neutral" as Tone];
  return (
    <li className="grid gap-2 p-4 sm:grid-cols-[12rem_1fr_auto] sm:items-center sm:p-5">
      <h2 className="font-medium">{name}</h2>
      <p className="min-w-0 text-sm wrap-anywhere text-zinc-600">{children}</p>
      <div>
        <Badge tone={tone}>{label}</Badge>
      </div>
    </li>
  );
}

export function StatusPage() {
  const { data, error, refetch } = useStatus();
  return (
    <Page title="Status" description="Live state of each part of the system, checked every 15 seconds.">
      {error && <ErrorNotice message={error.message} onRetry={() => void refetch()} />}
      {!data && !error && <Spinner label="Checking the system" />}
      {data && !error && (
        <Card>
          <ul className="divide-y divide-zinc-200">
            <Row name="Backend" state={data.backend.state}>
              Keeps the last {data.memory.max_interactions} exchanges per conversation.{" "}
              {data.feedback.total} answers rated, {data.feedback.helpful} helpful.
            </Row>
            <Row name="OpenAI" state={data.openai.state}>
              {data.openai.detail ?? `Model ${data.openai.model}`}
            </Row>
            <Row name="Vector database" state={data.vector_store.state}>
              {data.vector_store.detail ??
                `FAISS ${data.vector_store.index_type}, ${data.vector_store.vector_count} vectors of ${data.vector_store.dimension} dimensions`}
            </Row>
            <Row name="Embedding model" state={data.embedding_model.state}>
              {data.embedding_model.detail ?? data.embedding_model.model}
            </Row>
            <Row name="Document ingestion" state={data.ingestion.state}>
              {data.ingestion.error ??
                `${data.ingestion.completed} of ${data.ingestion.total} papers, ${data.ingestion.pages} pages, ${data.ingestion.chunks} chunks`}
            </Row>
          </ul>
        </Card>
      )}
    </Page>
  );
}
