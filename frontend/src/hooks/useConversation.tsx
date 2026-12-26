import { useMutation } from "@tanstack/react-query";
import { createContext, type ReactNode, useContext, useEffect, useState } from "react";
import { api } from "../services/api";
import {
  loadConversation,
  newConversation,
  type Rating,
  saveConversation,
  type Turn,
} from "../services/conversation";

function useConversationState() {
  const [conversation, setConversation] = useState(loadConversation);
  useEffect(() => saveConversation(conversation), [conversation]);

  // Replies are applied only if their session is still open, so a late answer cannot
  // appear in a different conversation.
  const updateTurn = (sessionId: string, id: string, change: Partial<Turn>) =>
    setConversation((current) =>
      current.sessionId === sessionId
        ? { ...current, turns: current.turns.map((t) => (t.id === id ? { ...t, ...change } : t)) }
        : current,
    );

  const ask = useMutation({
    mutationFn: (v: { sessionId: string; id: string; question: string }) =>
      api.chat(v.question, v.sessionId),
    onSuccess: (response, v) => updateTurn(v.sessionId, v.id, { response }),
    onError: (error, v) => updateTurn(v.sessionId, v.id, { error: error.message }),
  });

  const clear = useMutation({
    mutationFn: (sessionId: string) => api.clearHistory(sessionId),
    onSuccess: (_, sessionId) =>
      setConversation((c) => (c.sessionId === sessionId ? { ...c, turns: [] } : c)),
  });

  const { sessionId, turns } = conversation;
  const pending = turns.some((t) => !t.response && !t.error);

  return {
    sessionId,
    turns,
    pending,
    send(question: string) {
      if (pending) return;
      const id = crypto.randomUUID();
      // Asking again replaces failed attempts instead of piling them up.
      setConversation((c) => ({
        ...c,
        turns: [...c.turns.filter((t) => !t.error), { id, question }],
      }));
      ask.mutate({ sessionId, id, question });
    },
    startNew: () => setConversation(newConversation()),
    clear: () => clear.mutate(sessionId),
    clearing: clear.isPending,
    clearError: clear.error?.message,
    rate: (id: string, rating: Rating) => updateTurn(sessionId, id, { rating }),
  };
}

const Context = createContext<ReturnType<typeof useConversationState> | null>(null);

/** Lives above the router so an answer still arrives after switching pages. */
export function ConversationProvider({ children }: { children: ReactNode }) {
  return <Context value={useConversationState()}>{children}</Context>;
}

export function useConversation() {
  const value = useContext(Context);
  if (!value) throw new Error("useConversation needs a ConversationProvider");
  return value;
}
