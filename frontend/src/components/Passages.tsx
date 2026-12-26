import { ChevronDown, ExternalLink } from "lucide-react";
import { useEffect, useRef } from "react";
import type { Passage } from "../types/api";
import { Badge } from "./ui";

export function Passages({
  passages,
  open,
  onToggle,
  focused,
}: {
  passages: Passage[];
  open: boolean;
  onToggle: () => void;
  focused: { number: number } | null;
}) {
  const items = useRef(new Map<number, HTMLLIElement>());
  useEffect(() => {
    if (open && focused) items.current.get(focused.number)?.scrollIntoView?.({ block: "nearest" });
  }, [open, focused]);

  if (!passages.length) return null;
  const cited = passages.filter((p) => p.cited).length;
  return (
    <div className="mt-4">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        className="flex items-center gap-1.5 text-sm font-medium text-zinc-700 hover:text-zinc-900"
      >
        <ChevronDown className={`size-4 transition-transform ${open ? "" : "-rotate-90"}`} aria-hidden />
        {cited} cited of {passages.length} retrieved passages
      </button>
      {open && (
        <ul className="mt-3 space-y-2">
          {passages.map((p) => (
            <li
              key={p.chunk_id}
              ref={(node) => {
                if (node) items.current.set(p.number, node);
              }}
              className={`rounded-lg border p-3 ${
                focused?.number === p.number ? "border-teal-600 bg-teal-50/50" : "border-zinc-200"
              }`}
            >
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-semibold">{p.number}</span>
                <a
                  href={`${p.source_url}#page=${p.page_number}`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex min-w-0 items-center gap-1 font-medium text-teal-800 hover:underline"
                >
                  {p.document_title}, page {p.page_number}
                  <ExternalLink className="size-3 shrink-0" aria-hidden />
                </a>
                {p.cited && <Badge tone="good">Cited</Badge>}
                <span className="ml-auto text-xs text-zinc-500 tabular-nums">
                  similarity {p.score.toFixed(2)}
                </span>
              </div>
              <p className="mt-2 max-h-40 overflow-y-auto text-sm leading-6 wrap-anywhere whitespace-pre-line text-zinc-600">
                {p.text}
              </p>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
