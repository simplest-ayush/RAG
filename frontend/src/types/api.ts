export interface Passage {
  number: number;
  chunk_id: string;
  document_id: string;
  document_title: string;
  source_url: string;
  page_number: number;
  score: number;
  text: string;
  cited: boolean;
}

export interface ChatResponse {
  answer_id: string;
  session_id: string;
  answer: string;
  answer_found: boolean;
  truncated: boolean;
  page_numbers: number[];
  retrieved_passages: Passage[];
  retrieval_metadata: {
    search_query: string;
    top_k: number;
    min_score: number;
    best_score: number | null;
    history_used: number;
    feedback_used: number;
  };
  usage: {
    model: string;
    llm_called: boolean;
    prompt_tokens: number;
    completion_tokens: number;
    estimated_cost_usd: number | null;
  };
  latency_ms: number;
}

export interface FeedbackResponse {
  answer_id: string;
  helpful: boolean;
  comment: string;
}

export interface JobStatus {
  state: "idle" | "running" | "completed" | "failed";
  step: string | null;
  error: string | null;
  finished_at: string | null;
}

export interface PaperDocument {
  document_id: string;
  title: string;
  short_name: string;
  source_url: string;
  status: "pending" | "completed" | "failed";
  page_count: number;
  chunk_count: number;
  indexed: boolean;
  error: string | null;
}

export interface DocumentsResponse {
  documents: PaperDocument[];
  ingestion: JobStatus;
}

export interface ServiceState {
  state: string;
  detail?: string | null;
}

export interface SystemStatus {
  backend: ServiceState;
  openai: ServiceState & { model: string };
  vector_store: ServiceState & {
    vector_count: number;
    dimension: number | null;
    index_type: string | null;
    built_at: string | null;
    chunking: { chunk_size: number; chunk_overlap: number } | null;
  };
  embedding_model: ServiceState & { model: string };
  ingestion: JobStatus & { total: number; completed: number; chunks: number; pages: number };
  memory: { max_interactions: number };
  feedback: { total: number; helpful: number };
}

export type EvaluationMode = "retrieval" | "full";
export type Scores = Record<string, number | null>;

export interface EvaluationResult {
  id: string;
  type: string;
  question: string;
  reference: string;
  search_query: string;
  generated_answer: string | null;
  retrieved: {
    rank: number;
    score: number;
    chunk_id: string;
    document_title: string;
    page_number: number;
    chunk_text: string;
  }[];
  metric_errors: Record<string, string>;
  scores: Scores;
}

export interface EvaluationSummary {
  run_id: string;
  mode: EvaluationMode;
  status: string;
  started_at: string;
  aggregate: Scores;
}

export interface EvaluationResponse {
  questions: { id: string; type: string; question: string; reference: string }[];
  progress: {
    state: "idle" | "running" | "completed" | "failed";
    run_id: string | null;
    completed: number;
    total: number;
    current_question: string | null;
    error: string | null;
  };
  history: EvaluationSummary[];
  run: (EvaluationSummary & { results: EvaluationResult[] }) | null;
}
