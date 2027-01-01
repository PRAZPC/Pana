export type Doc = {
  id: string;
  title: string;
  date: string;
  kind: string;
  pages: number;
};
export type Note = {
  id: number;
  text: string;
  date: string | null;
  category: string;
  revision: number;
};
export type Question = {
  id: number;
  text: string;
  original: string | null;
  revision: number;
  stale: boolean;
  done: boolean;
  links: string[];
};
export type Source = {
  id: string;
  title: string;
  date: string | null;
  kind: string;
  label: string;
  excerpt: string;
  context: string;
  section?: string;
  columns?: string[];
  cells?: string[];
  doc: string | null;
  page: number;
  start: number;
  end: number;
  note: number | null;
  revision?: number | null;
};
export type Status = {
  model: string;
  case: string;
  demo: boolean;
  version: number[];
  appointment: { date: string; source: Source } | null;
};
export type Answer = {
  context_scope?: string;
  mode?: string;
  parts?: { text: string; links: string[]; origin?: "qwen" | "verified" }[];
  condition?: string;
  choices?: string[];
  request_id?: string;
  error?: string | null;
  outcome?:
    | "supported"
    | "comparison"
    | "partial"
    | "unknown"
    | "decision"
    | "mixed"
    | "history"
    | "clarify"
    | "error";
  topic?: string;
  lead?: string;
  lead_sources?: string[];
  details?: { text: string; source: string }[];
  partial?: boolean;
  explanation?: string;
  guide?: Source | null;
  state: string;
  heading: string;
  uncertainty: string;
  sources: Source[];
  suggested_question: string;
  trend: { source: string; date: string; value: string; unit: string }[];
};
export async function api<T>(
  url: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const r = await fetch("/api/" + url, {
    method,
    signal,
    body: JSON.stringify(body),
    headers: body ? { "Content-Type": "application/json" } : {},
    cache: "no-store",
  }).catch((error: unknown) => {
    if (signal?.aborted) throw error;
    throw new Error(
      "I can’t reach your notebook. Check that Pana is running on this laptop.",
    );
  });
  if (!r.ok)
    throw new Error(
      (await r.json().catch(() => null))?.detail ||
        "Couldn’t reach your notebook. Please try again.",
    );
  return r.status === 204 ? (undefined as T) : await r.json();
}
export function date(d: string | null) {
  return d
    ? new Date(d + "T12:00:00").toLocaleDateString("en-GB", {
        day: "numeric",
        month: "long",
        year: "numeric",
      })
    : "Date not entered";
}
