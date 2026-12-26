import { useMutation } from "@tanstack/react-query";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import { useState } from "react";
import { api } from "../services/api";
import type { Rating } from "../services/conversation";
import { Button } from "./ui";

export function Feedback({
  sessionId,
  answerId,
  rating,
  onRated,
}: {
  sessionId: string;
  answerId: string;
  rating?: Rating;
  onRated: (rating: Rating) => void;
}) {
  const [comment, setComment] = useState(rating?.comment ?? "");
  const [editing, setEditing] = useState(false);
  const save = useMutation({
    mutationFn: (r: Rating) => api.feedback({ session_id: sessionId, answer_id: answerId, ...r }),
    onSuccess: ({ helpful, comment }) => onRated({ helpful, comment }),
  });

  const choose = (helpful: boolean) => {
    save.mutate({ helpful, comment: rating?.comment ?? "" });
    setEditing(true);
  };
  const style = (active: boolean) => (active ? "bg-teal-50 text-teal-800" : "");

  return (
    <div className="mt-4 border-t border-zinc-100 pt-3">
      <div className="flex flex-wrap items-center gap-1">
        <Button
          variant="ghost"
          aria-pressed={rating?.helpful === true}
          className={style(rating?.helpful === true)}
          disabled={save.isPending}
          onClick={() => choose(true)}
        >
          <ThumbsUp className="size-4" aria-hidden /> Helpful
        </Button>
        <Button
          variant="ghost"
          aria-pressed={rating?.helpful === false}
          className={style(rating?.helpful === false)}
          disabled={save.isPending}
          onClick={() => choose(false)}
        >
          <ThumbsDown className="size-4" aria-hidden /> Not helpful
        </Button>
        {rating && !editing && (
          <span role="status" className="ml-1 text-sm text-zinc-500">
            {rating.comment ? "Saved. Your note will shape the next answers." : "Saved."}
          </span>
        )}
      </div>
      {editing && rating && (
        <form
          className="mt-2 flex flex-wrap gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            save.mutate({ helpful: rating.helpful, comment }, { onSuccess: () => setEditing(false) });
          }}
        >
          <input
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            maxLength={500}
            aria-label="Feedback note"
            placeholder="What should change? For example: shorter, more maths"
            className="min-w-52 flex-1 rounded-lg border border-zinc-300 px-3 py-2 text-sm"
          />
          <Button type="submit" disabled={save.isPending || !comment.trim()}>
            Save note
          </Button>
          <Button variant="ghost" onClick={() => setEditing(false)}>
            Skip
          </Button>
        </form>
      )}
      {save.error && (
        <p role="alert" className="mt-2 text-sm text-red-700">
          {save.error.message}
        </p>
      )}
    </div>
  );
}
