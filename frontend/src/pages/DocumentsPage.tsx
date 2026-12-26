import { Download, ExternalLink, RefreshCw } from "lucide-react";
import { Badge, Button, Card, ErrorNotice, Page, Spinner } from "../components/ui";
import { useDocuments, useIngestionAction } from "../hooks/queries";
import { api } from "../services/api";

export function DocumentsPage() {
  const { data, error, refetch } = useDocuments();
  const ingest = useIngestionAction(api.runIngestion);
  const rebuild = useIngestionAction(api.rebuildIndex);
  const running = data?.ingestion.state === "running";
  const busy = running || ingest.isPending || rebuild.isPending;
  const actionError = ingest.error ?? rebuild.error;

  return (
    <Page
      title="Documents"
      description="The five papers the assistant can answer from, and how much of each is indexed."
      actions={
        <>
          <Button onClick={() => ingest.mutate()} disabled={busy}>
            <Download className="size-4" aria-hidden /> Run ingestion
          </Button>
          <Button variant="primary" onClick={() => rebuild.mutate()} disabled={busy}>
            <RefreshCw className="size-4" aria-hidden /> Rebuild index
          </Button>
        </>
      }
    >
      {error && <ErrorNotice message={error.message} onRetry={() => void refetch()} />}
      {actionError && <ErrorNotice message={actionError.message} />}
      {data?.ingestion.error && <ErrorNotice message={data.ingestion.error} />}
      {running && <Spinner label={`Working: ${data.ingestion.step ?? "starting"}`} />}
      {!data && !error && <Spinner label="Loading documents" />}
      {data && (
        <Card>
          <ul className="divide-y divide-zinc-200">
            {data.documents.map((doc) => (
              <li
                key={doc.document_id}
                className="grid gap-3 p-4 sm:grid-cols-[1fr_auto] sm:items-center sm:p-5"
              >
                <div className="min-w-0">
                  <h2 className="font-medium text-balance">{doc.title}</h2>
                  <a
                    href={doc.source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-1 inline-flex items-center gap-1 text-sm break-all text-teal-800 hover:underline"
                  >
                    {doc.source_url}
                    <ExternalLink className="size-3 shrink-0" aria-hidden />
                  </a>
                  {doc.error && <p className="mt-1 text-sm text-red-700">{doc.error}</p>}
                </div>
                <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-zinc-600 tabular-nums">
                  <span>{doc.page_count} pages</span>
                  <span>{doc.chunk_count} chunks</span>
                  <Badge
                    tone={
                      doc.status === "completed" ? "good" : doc.status === "failed" ? "bad" : "neutral"
                    }
                  >
                    {{ completed: "Ingested", failed: "Failed", pending: "Pending" }[doc.status]}
                  </Badge>
                  <Badge tone={doc.indexed ? "good" : "neutral"}>
                    {doc.indexed ? "Indexed" : "Not indexed"}
                  </Badge>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </Page>
  );
}
