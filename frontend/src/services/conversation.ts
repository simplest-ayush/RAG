import type { ChatResponse } from "../types/api";

export interface Rating {
  helpful: boolean;
  comment: string;
}

export interface Turn {
  id: string;
  question: string;
  response?: ChatResponse;
  error?: string;
  rating?: Rating;
}

export interface Conversation {
  sessionId: string;
  turns: Turn[];
}

const KEY = "paper-assistant.conversation";

export const newConversation = (): Conversation => ({
  sessionId: crypto.randomUUID(),
  turns: [],
});

/** The server keeps only the memory window, so the browser keeps the visible transcript. */
export function loadConversation(): Conversation {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "") as Conversation;
    if (typeof saved.sessionId === "string" && Array.isArray(saved.turns)) {
      // A question that was in flight when the page closed will never get its answer here.
      return { ...saved, turns: saved.turns.filter((t) => t.response || t.error) };
    }
  } catch {
    // Missing or damaged storage: start fresh.
  }
  return newConversation();
}

export function saveConversation(conversation: Conversation): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(conversation));
  } catch {
    // Storage full or blocked: the conversation still works until the page is closed.
  }
}
