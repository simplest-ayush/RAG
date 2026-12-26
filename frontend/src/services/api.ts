import type {
  ChatResponse,
  DocumentsResponse,
  EvaluationMode,
  EvaluationResponse,
  FeedbackResponse,
  JobStatus,
  SystemStatus,
} from "../types/api";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("The backend cannot be reached. Check that it is running.", "network", 0);
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    // The dev proxy answers 5xx without our JSON error body when the backend is down.
    const message = data?.error?.message ?? "The backend cannot be reached. Check that it is running.";
    throw new ApiError(message, data?.error?.code ?? "unavailable", response.status);
  }
  return data as T;
}

export const api = {
  chat: (question: string, sessionId: string) =>
    request<ChatResponse>("/chat", "POST", { question, session_id: sessionId }),
  clearHistory: (sessionId: string) => request<unknown>(`/chat/${sessionId}/history`, "DELETE"),
  feedback: (body: { session_id: string; answer_id: string; helpful: boolean; comment: string }) =>
    request<FeedbackResponse>("/feedback", "POST", body),
  documents: () => request<DocumentsResponse>("/documents"),
  runIngestion: () => request<JobStatus>("/ingestion/run", "POST"),
  rebuildIndex: () => request<JobStatus>("/vector-store/rebuild", "POST", {}),
  status: () => request<SystemStatus>("/system/status"),
  evaluation: (runId?: string) =>
    request<EvaluationResponse>(
      `/evaluation/results${runId ? `?run_id=${encodeURIComponent(runId)}` : ""}`,
    ),
  runEvaluation: (mode: EvaluationMode) =>
    request<{ run_id: string }>("/evaluation/run", "POST", { mode }),
  exportUrl: (runId: string, format: "json" | "csv") =>
    `/api/evaluation/results/export?format=${format}&run_id=${encodeURIComponent(runId)}`,
};
