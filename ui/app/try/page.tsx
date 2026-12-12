/* eslint-disable @typescript-eslint/no-explicit-any */
"use client";
import { useEffect, useState } from "react";
import { MemoCard } from "@/components/MemoCard";
import { Pill } from "@/components/ui";
import { useScrollReveal, Words } from "@/components/motion";
import { FLAG_LABELS, inr, pct, SEVERITY_TONE } from "@/lib/api";

// Why the model didn't answer, in words a visitor can act on (codes come from pipeline/llm.py `why`).
const LLM_WHY: Record<string, string> = {
  rate_limited: "Language model rate-limited (free tier): rules-only result",
  auth: "Language model key or credit problem: rules-only result",
  model_unavailable: "Language model not found: rules-only result",
  timeout: "Language model timed out: rules-only result",
};
const llmLabel = (l: any) => l?.used ? `Language model: ${l.model_labels} rows labelled · ${l.tokens} tokens${l.error ? `, summary unavailable (${l.error.replace("_", " ")})` : ""}`
  : l?.configured ? LLM_WHY[l.error] ?? "Language model unavailable: rules-only result" : "Rules-only";
const SAMPLES = [
  { label: "Clean file", note: "Priya Das · passes every check", urls: ["/demo/pdfs/21.pdf", "/demo/pdfs/22.pdf"], name: "Priya Das", employer: "Zenith Fintech", emi: "4800" },
  { label: "File with a red flag", note: "Shreya Patel · the statement is in another name", urls: ["/demo/pdfs/23.pdf", "/demo/pdfs/24.pdf"], name: "Shreya Patel", employer: "Meridian Retail Pvt Ltd", emi: "20300" },
  { label: "Self-employed file", note: "Aditya Reddy · no salary, income worked out from business credits", urls: ["/samples/self-employed-statement.pdf", "/samples/self-employed-bureau.pdf"], name: "Aditya Reddy", employer: "Reddy Enterprises", emi: "12900" },
];
const MONEY = ["monthly_income", "monthly_turnover", "emi_total", "abb", "betting_total", "cash_deposits_30d"];
const LABELS: Record<string, string> = { monthly_income: "Monthly income", monthly_turnover: "Monthly business credits", emi_total: "Existing EMIs", foir: "FOIR", abb: "Avg bank balance",
  score: "Bureau score", bounces: "Bounces", betting_total: "Betting debits", cash_deposits_30d: "Cash deposits (30d)", enquiries_6m: "Enquiries (6m)", max_dpd_12m: "Max DPD (12m)" };

// The request is a single call, so these steps advance on a timer that roughly follows the pipeline; the last one waits for the reply.
const STAGES = ["Reading the PDFs", "Finding the transaction table", "Labelling transactions (rules, then the language model)",
  "Computing income, EMIs and FOIR", "Checking the credit policy", "Writing and verifying the summary"];

function Processing({ files }: { files: File[] }) {
  const [t, setT] = useState(0);
  useEffect(() => { const id = setInterval(() => setT((x) => x + 1), 1000); return () => clearInterval(id); }, []);
  const stage = Math.min(Math.floor(t / 2), STAGES.length - 1);
  return (
    <div className="card stack" role="status" aria-live="polite">
      <div className="row"><span className="spinner" aria-hidden /><h2 style={{ margin: 0 }}>Analysing {files.length} file{files.length > 1 ? "s" : ""}…</h2>
        <div className="spacer" /><span className="muted small">{t}s</span></div>
      <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
        {STAGES.map((label, i) => (
          <li key={label} className="row" style={{ padding: "6px 0", opacity: i > stage ? 0.4 : 1 }}>
            <span style={{ width: 18, textAlign: "center", color: "var(--accent)" }}>{i < stage ? "✓" : i === stage ? "›" : "·"}</span>
            <span style={{ fontWeight: i === stage ? 600 : 400 }}>{label}</span>
          </li>
        ))}
      </ul>
      <div className="muted small">Usually 5 to 15 seconds. Free language models can be slower at busy times; if one doesn&apos;t answer, you get the rules-only result instead.</div>
    </div>
  );
}

export default function Try() {
  const [files, setFiles] = useState<File[]>([]);
  const [form, setForm] = useState({ name: "", employer: "", emi: "", password: "", income_type: "" });
  const [ok, setOk] = useState(false);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [res, setRes] = useState<any>(null);

  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm({ ...form, [k]: e.target.value });
  const add = (list: FileList | null) => {
    if (!list) return;
    const pdfs = Array.from(list).filter((f) => f.name.toLowerCase().endsWith(".pdf"));
    setError(pdfs.length < list.length ? "Only PDF files are accepted." : "");
    setFiles((p) => [...p, ...pdfs].slice(0, 4));
  };
  const sample = async (s: (typeof SAMPLES)[number]) => {
    setError(""); setRes(null);
    const got = await Promise.all(s.urls.map(async (u, i) => new File([await (await fetch(u)).blob()], i ? "bureau.pdf" : "statement.pdf", { type: "application/pdf" })));
    setFiles(got); setForm({ ...form, name: s.name, employer: s.employer, emi: s.emi, password: "", income_type: "" }); setOk(true);
  };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!files.length) return setError("Add at least a bank statement PDF.");
    const body = new FormData();
    files.forEach((f) => body.append("files", f));
    Object.entries({ name: form.name, employer: form.employer, emi: form.emi || "0", password: form.password, income_type: form.income_type }).forEach(([k, v]) => body.append(k, v));
    setBusy(true); setError("");
    try {
      const r = await fetch("/api/analyze", { method: "POST", body });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || "Something went wrong. Try again.");
      setRes(j); window.scrollTo(0, 0);
    } catch (err) { setError((err as Error).message); }
    setBusy(false);
  };

  return (
    <div className="stack" style={{ maxWidth: 980, margin: "0 auto" }}>
      <div style={{ marginTop: 48 }}>
        <Pill tone="info">Try it · no sign-up</Pill>
        <h1 style={{ margin: "12px 0 8px", fontSize: 40, letterSpacing: "-0.03em" }} aria-label="Upload a file. Get the memo."><Words>Upload a file.</Words> <Words start={3}>Get the memo.</Words></h1>
        <p className="muted" style={{ maxWidth: 640 }}>Drop in a bank statement and, if you have it, a credit bureau report. Fidelis reads them,
          works out income, EMIs and FOIR, checks them against a default credit policy and flags what an officer should look at.</p>
      </div>

      {busy && <Processing files={files} />}

      {!res && !busy && (
        <form className="card stack" onSubmit={submit}>
          <div>
            <div className="eyebrow">No files handy? Start from a synthetic sample</div>
            <div className="row" style={{ marginTop: 8, flexWrap: "wrap" }}>
              {SAMPLES.map((s) => (
                <button key={s.label} type="button" className="ghost" onClick={() => sample(s)} title={s.note}>{s.label}</button>
              ))}
            </div>
          </div>
          <div className="row" style={{ alignItems: "stretch" }}>
            <label className="field" style={{ flex: 2 }}>Applicant name (as on the application)
              <input value={form.name} onChange={set("name")} required minLength={2} maxLength={120} />
            </label>
            <label className="field" style={{ flex: 1 }}>Proposed EMI (Rs)
              <input value={form.emi} onChange={set("emi")} type="number" min={0} step={1} required />
            </label>
          </div>
          <div className="row" style={{ alignItems: "stretch" }}>
            <label className="field" style={{ flex: 2 }}>Declared employer or business
              <input value={form.employer} onChange={set("employer")} maxLength={120} />
            </label>
            <label className="field" style={{ flex: 1 }}>How the applicant earns
              <select value={form.income_type} onChange={set("income_type")}>
                <option value="">Read it from the statement</option>
                <option value="salaried">Salaried</option>
                <option value="self_employed">Self-employed</option>
              </select>
            </label>
          </div>
          <div className={`dropzone ${over ? "over" : ""}`}
               onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
               onDrop={(e) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files); }}>
            <p>Drag PDFs here, or <label className="link" style={{ color: "var(--accent)", cursor: "pointer" }}>choose files
              <input type="file" accept="application/pdf" multiple hidden onChange={(e) => add(e.target.files)} /></label></p>
            <p className="muted small">Up to 4 PDFs, 4 MB in total. Scanned statements are read by OCR (up to 3 pages, and slower).</p>
          </div>
          {files.length > 0 && (
            <ul>{files.map((f, i) => (
              <li key={i} className="row">{f.name} <span className="muted small">{(f.size / 1024).toFixed(0)} KB</span>
                <button type="button" className="link" onClick={() => setFiles(files.filter((_, j) => j !== i))}>Remove</button></li>
            ))}</ul>
          )}
          <label className="field">PDF password (if locked)
            <input value={form.password} onChange={set("password")} type="password" autoComplete="off" />
            <span className="muted small">Used once to open the file and never stored.</span>
          </label>
          <label className="row" style={{ alignItems: "flex-start", gap: 10 }}>
            <input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} style={{ marginTop: 4 }} />
            <span className="small">These files are synthetic, or masked and shared with consent. I won&apos;t upload real borrowers&apos; documents to a public demo.</span>
          </label>
          {error && <div className="error" role="alert">{error}</div>}
          <div className="row">
            <button className="primary" disabled={busy || !ok}>{busy ? "Reading files…" : "Analyse"}</button>
            <span className="muted small">Nothing is stored. Account numbers, PAN and phone numbers are masked before the language model sees any text.</span>
          </div>
        </form>
      )}

      {res && <Result res={res} form={form} reset={() => { setRes(null); setFiles([]); }} />}
    </div>
  );
}

function Result({ res, form, reset }: { res: any; form: any; reset: () => void }) {
  const m = res.metrics;
  const c = { applicant_name: form.name, declared_employer: form.employer || "Employer not stated", proposed_emi: form.emi || 0, status: "ready", decision: null, result: res };
  const page = (refs: any[]) => (refs?.length ? `p.${refs[0].page}` : "");
  useScrollReveal(".try-r > .card", ".try-r > .row, .try-r .two > *, .try-r > .card", { base: 60 });
  return (
    <div className="stack try-r">
      <div className="row">
        <button className="ghost" onClick={reset}>← Try another file</button>
        <Pill tone={res.llm?.used ? "good" : "neutral"}>{llmLabel(res.llm)}</Pill>
        <span className="muted small">{res.documents.map((d: any) => `${d.filename} (${d.doc_type.replace("_", " ")}, ${d.pages} pp)`).join(" · ")} · {res.transactions} transactions read</span>
      </div>
      <div className="two">
        <MemoCard c={c} footer={res.llm?.used ? "Your file · rules plus language model, nothing stored" : "Your file · rules-only, nothing stored"} />
        <div className="card stack">
          <h2>Numbers</h2>
          <div className="grid">
            {Object.keys(LABELS).filter((k) => m[k] && m[k].value != null).map((k) => (
              <div className="metric" key={k}>
                <div className="label">{k === "monthly_income" && m.income_type?.value === "self_employed" ? "Est. monthly income" : LABELS[k]}</div>
                <div className="value">{k === "foir" ? pct(m[k].value) : MONEY.includes(k) ? inr(m[k].value) : m[k].value}</div>
                <div className="muted small">{page(m[k].refs) ? `Source ${page(m[k].refs)}` : "Computed"}</div>
              </div>
            ))}
          </div>
        </div>
      </div>
      <div className="two">
        <div className="card stack">
          <h2>Policy checks</h2>
          {res.checks.map((ch: any) => (
            <div key={ch.rule} className="check">
              <span className="label">{ch.label} <span className="muted small">{ch.op} {ch.rule === "max_foir" ? pct(ch.threshold) : ch.threshold}</span></span>
              <span>{ch.rule === "max_foir" ? pct(ch.value) : ch.value}</span>
              <Pill tone={ch.status === "pass" ? "good" : ch.status === "fail" ? "bad" : "warn"}>{ch.status}</Pill>
            </div>
          ))}
          <div className="muted small">Default policy. A lender sets its own limits.</div>
        </div>
        <div className="card stack">
          <h2>Red flags</h2>
          {res.flags.length === 0 && <div className="muted">None raised.</div>}
          {res.flags.map((f: any, i: number) => (
            <div key={i} className={`flag sev-${f.severity}`} style={{ cursor: "default" }}>
              <span className="ico">{f.severity === "low" ? "i" : "!"}</span>
              <span className="body"><b>{FLAG_LABELS[f.code] ?? f.code}.</b> {f.message}</span>
              <Pill tone={SEVERITY_TONE[f.severity]}>{f.severity}</Pill>
              {f.refs?.[0] && <span className="ref">p.{f.refs[0].page}</span>}
            </div>
          ))}
        </div>
      </div>
      {["verified", "removed"].includes(res.memo?.narrative_status) && (
        <div className="card stack">
          <h2>Written summary <Pill tone={res.memo.narrative ? "good" : "warn"}>{res.memo.narrative ? "Numbers verified" : "Removed: failed the number check"}</Pill></h2>
          {res.memo.narrative ? <p className="serif" style={{ fontSize: 18, lineHeight: 1.55, margin: 0 }}>{res.memo.narrative}</p>
            : <p className="muted">The model&apos;s summary quoted a number that didn&apos;t match the computed values, so it was dropped.</p>}
          <div className="muted small">Written by the language model from the computed numbers only, then checked figure by figure.</div>
        </div>
      )}
      <p className="muted small">The system prepares the file; a credit officer decides. This result is a draft, not a lending decision.</p>
    </div>
  );
}
