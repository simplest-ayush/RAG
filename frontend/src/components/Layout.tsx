import { Activity, FileText, FlaskConical, MessageSquareText } from "lucide-react";
import { NavLink, Outlet } from "react-router-dom";

const LINKS = [
  { to: "/", label: "Chat", icon: MessageSquareText },
  { to: "/documents", label: "Documents", icon: FileText },
  { to: "/evaluation", label: "Evaluation", icon: FlaskConical },
  { to: "/status", label: "Status", icon: Activity },
];

export function Layout() {
  return (
    <div className="flex h-full flex-col md:flex-row">
      <aside className="flex shrink-0 items-center gap-4 border-b border-zinc-200 bg-white px-4 py-2 md:w-56 md:flex-col md:items-stretch md:gap-6 md:border-r md:border-b-0 md:py-6">
        <p className="hidden px-3 text-base font-semibold tracking-tight md:block">
          Paper Assistant
          <span className="block text-xs font-normal text-zinc-500">
            Answers from five NLP papers
          </span>
        </p>
        <nav aria-label="Main" className="flex flex-1 justify-between gap-1 md:flex-col md:justify-start">
          {LINKS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) =>
                `flex flex-col items-center gap-1 rounded-lg px-3 py-2 text-xs font-medium transition-colors md:flex-row md:gap-3 md:text-sm ${
                  isActive
                    ? "bg-teal-50 text-teal-800"
                    : "text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900"
                }`
              }
            >
              <Icon className="size-4" aria-hidden />
              {label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <main className="min-h-0 min-w-0 flex-1">
        <Outlet />
      </main>
    </div>
  );
}
