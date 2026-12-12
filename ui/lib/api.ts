/* eslint-disable @typescript-eslint/no-explicit-any */
/** Static showcase: no backend. Every GET reads a JSON file written by api/export_static.py. */
export const STATIC = process.env.NEXT_PUBLIC_STATIC === "1";
export const READ_ONLY = "This is the read-only showcase. Run the project locally to upload files, override numbers and record decisions.";

// Last result of each GET, kept across page changes (the module lives as long as the tab). Pages start from it so a
// revisit shows at once, then refresh as before; polling still fetches every time.
const seen = new Map<string, any>();
export const peek = <T = any>(path: string): T | undefined => seen.get(path);
const keep = (path: string, opts: RequestInit, data: any) => { if (!opts.method || opts.method === "GET") seen.set(path, data); return data; };

export async function api<T = any>(path: string, opts: RequestInit = {}): Promise<T> {
  if (STATIC) {
    if (opts.method && opts.method !== "GET") throw new Error(READ_ONLY);
    const res = await fetch(`/demo/${path.split("?")[0].replace(/^\//, "").replaceAll("/", "-")}.json`);
    if (!res.ok) throw new Error("Not found");
    return keep(path, opts, await res.json());
  }
  const isForm = opts.body instanceof FormData;
  const res = await fetch(`/api${path}`, {
    ...opts,
    credentials: "same-origin",
    headers: isForm ? opts.headers : { "Content-Type": "application/json", ...(opts.headers || {}) },
  });
  if (!res.ok) {
    let msg = res.statusText || `Request failed (HTTP ${res.status})`; // HTTP/2 has no status text
    try {
      const j = await res.json();
      msg = (typeof j.detail === "string" ? j.detail : j.detail?.[0]?.msg || JSON.stringify(j.detail)) || msg;
    } catch {}
    throw new Error(msg);
  }
  return keep(path, opts, await res.json());
}

const rupee = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
export const inr = (x: number | null | undefined) => (x == null ? "—" : rupee.format(x));
/** Compact Indian units: ₹1.08L, ₹42.5K, ₹1.2Cr */
export const inrShort = (x: number | null | undefined) => {
  if (x == null) return "—";
  if (x >= 1e7) return `₹${(x / 1e7).toFixed(2)}Cr`;
  if (x >= 1e5) return `₹${(x / 1e5).toFixed(2)}L`;
  if (x >= 1e3) return `₹${(x / 1e3).toFixed(1)}K`;
  return `₹${Math.round(x)}`;
};
export const pct = (x: number | null | undefined) => (x == null ? "—" : `${(x * 100).toFixed(1)}%`);
export const when = (s: string) => new Date(s).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });

export type Ref = { doc_id: number; page: number };

export const FLAG_LABELS: Record<string, string> = {
  bounces: "Bounce", betting: "Betting", cash_spike: "Cash spike", name_mismatch: "Name mismatch",
  pdf_tamper: "PDF edited", balance_mismatch: "Balance error", unparsed_lines: "Unread lines", ocr_read: "Read by OCR", employer_mismatch: "Employer mismatch",
  no_salary: "No salary", salary_gap: "Salary gap", new_loans: "New loans", uncategorised: "Uncategorised",
  income_docs_mismatch: "Income document disagrees with statement", income_estimated: "Income estimated", income_type_inferred: "Income type inferred", uneven_turnover: "Uneven turnover",
  cash_heavy: "Cash-heavy credits", balance_repaired: "Balance repaired",
};

export type Tone = "good" | "warn" | "bad" | "info" | "neutral";
export const SEVERITY_TONE: Record<string, Tone> = { high: "bad", medium: "warn", low: "neutral" };

/** Dashboard status for a case: what an officer should do with it. */
export function caseState(c: { status: string; decision: string | null; fails: number; flags: { severity: string }[] }):
  { label: string; tone: Tone; group: string } {
  if (c.status === "decided") {
    const tone: Tone = c.decision === "approve" ? "good" : c.decision === "reject" ? "bad" : "info";
    return { label: `Decided · ${c.decision}`, tone, group: "decided" };
  }
  if (c.status === "failed") return { label: "Failed", tone: "bad", group: "review" };
  if (c.status !== "ready") return { label: "Preparing…", tone: "info", group: "all" };
  const high = c.flags.some((f) => f.severity === "high" || f.severity === "medium");
  if (c.fails > 0 || high) return { label: "Needs review", tone: "warn", group: "review" };
  return { label: "Clean file", tone: "good", group: "clean" };
}

export const initials = (name: string) => name.split(/\s+/).map((p) => p[0]).join("").slice(0, 2).toUpperCase();
