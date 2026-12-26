import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../services/api";
import type { EvaluationMode } from "../types/api";

const POLL_MS = 1500;

export const useStatus = () =>
  useQuery({ queryKey: ["status"], queryFn: api.status, refetchInterval: 15_000 });

export const useDocuments = () =>
  useQuery({
    queryKey: ["documents"],
    queryFn: api.documents,
    refetchInterval: (q) => (q.state.data?.ingestion.state === "running" ? POLL_MS : false),
  });

export function useIngestionAction(action: () => Promise<unknown>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: action,
    onSettled: () => {
      void client.invalidateQueries({ queryKey: ["documents"] });
      void client.invalidateQueries({ queryKey: ["status"] });
    },
  });
}

export const useEvaluation = (runId?: string) =>
  useQuery({
    queryKey: ["evaluation", runId ?? "latest"],
    queryFn: () => api.evaluation(runId),
    placeholderData: (previous) => previous,
    refetchInterval: (q) => (q.state.data?.progress.state === "running" ? POLL_MS : false),
  });

export function useRunEvaluation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (mode: EvaluationMode) => api.runEvaluation(mode),
    onSettled: () => client.invalidateQueries({ queryKey: ["evaluation"] }),
  });
}
