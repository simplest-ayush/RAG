import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** Renders an answer and turns [1] markers into buttons that open the matching passage. */
export function AnswerText({
  text,
  onCite,
}: {
  text: string;
  onCite?: (passageNumber: number) => void;
}) {
  const linked = onCite ? text.replace(/\[(\d+)\](?!\()/g, "[$1](#passage-$1)") : text;
  return (
    <div className="answer">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a({ href, children }) {
            const number = href?.match(/^#passage-(\d+)$/)?.[1];
            if (number && onCite) {
              return (
                <button
                  type="button"
                  onClick={() => onCite(Number(number))}
                  aria-label={`Show source ${number}`}
                  className="mx-0.5 rounded bg-teal-50 px-1.5 text-xs font-semibold text-teal-800 ring-1 ring-teal-200 ring-inset hover:bg-teal-100"
                >
                  {number}
                </button>
              );
            }
            return (
              <a href={href} target="_blank" rel="noreferrer" className="text-teal-800 underline">
                {children}
              </a>
            );
          },
        }}
      >
        {linked}
      </ReactMarkdown>
    </div>
  );
}
