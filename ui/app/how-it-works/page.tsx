"use client";
import { useScrollReveal, Words } from "@/components/motion";
import { Pill } from "@/components/ui";

const STEPS = [
  ["Classify", "Recognises bank statements, bureau reports and salary slips from page text, reading scanned pages with OCR (Tesseract). Flags PDFs that were edited after creation.", "rules"],
  ["Parse", "Finds the Date / Narration / Debit / Credit / Balance header and reads rows by position. Checks the running balance on every row.", "PyMuPDF"],
  ["Categorise", "Labels salary, EMIs, bounces, betting, cash and UPI with rules. A language model (local or hosted) labels only what rules can't, with PII masked.", "rules + LLM"],
  ["Metrics", "Income, EMIs, FOIR, average balance and bounces are computed in Python, never by the model. Salaried income is the median salary credit; self-employed income is a share of median monthly business credits, flagged for ITR or GST confirmation. Every value keeps its source page.", "Python"],
  ["Policy", "The lender's limits are hard checks in code. The policy text is only retrieved (pgvector) to quote next to each check.", "RAG"],
  ["Memo", "A structured memo plus an optional model-written summary that is dropped if any number in it doesn't match.", "verified"],
];
const GUARDRAILS = [
  ["No decisions", "The system never approves or rejects. The officer records a decision and a reason, and the case locks."],
  ["Numbers come from code", "The model never does arithmetic. FOIR, income and EMIs are computed in Python and checked against the balance trail."],
  ["Every number is cited", "Click any figure to see the rows on the statement page it came from."],
  ["Summary fact-check", "Any number in the model's summary that isn't a computed value, or any decision word, removes the summary."],
  ["Privacy", "PAN, Aadhaar, phone and account numbers are masked before the model or logs see them. PDF passwords are never stored."],
  ["No protected attributes", "Gender, religion, caste, age and marital status are never extracted or used."],
  ["Audit trail", "Every view, override, category fix and decision is logged with who, when and why."],
  ["Cost cap", "At most a handful of model calls per case; per-step time and tokens are tracked on the Monitoring page."],
];
const STACK = ["Python", "FastAPI", "LangGraph", "Postgres + pgvector", "Ollama or any OpenAI-compatible LLM", "Tesseract OCR", "MCP server", "Next.js", "Docker", "Caddy"];

export default function HowItWorks() {
  useScrollReveal(".flow .node, .section-title, .stats .stat, .chips, .mcp-card", ".page-hero > :not(h1)");
  return (
    <div>
      <section className="hero page-hero">
        <Pill tone="info">Architecture</Pill>
        <h1 aria-label="Six steps from PDF to a cited memo."><Words>Six steps from PDF</Words> <span className="grad"><Words start={4}>to a cited memo.</Words></span></h1>
        <p>A LangGraph pipeline runs in a background worker. The language model is optional: with it off, every number,
          check and flag still works, because none of them depend on it.</p>
      </section>
      <div className="flow">
        {STEPS.map(([title, body, tag], i) => (
          <div key={title} className="node" style={{ animationDelay: `${i * 60}ms` }}>
            <div><div className="n">STEP 0{i + 1}</div><h3>{title}</h3></div>
            <p>{body}</p>
            <Pill tone="neutral">{tag}</Pill>
          </div>
        ))}
      </div>

      <h2 className="section-title">Guardrails</h2>
      <div className="stats">
        {GUARDRAILS.map(([t, b]) => (
          <div key={t} className="stat">
            <div style={{ fontWeight: 600, marginBottom: 6 }}>{t}</div>
            <div className="muted" style={{ fontSize: 13, lineHeight: 1.5 }}>{b}</div>
          </div>
        ))}
      </div>

      <h2 className="section-title">Stack</h2>
      <div className="chips">{STACK.map((s) => <Pill key={s} tone="info">{s}</Pill>)}</div>

      <h2 className="section-title">MCP tools</h2>
      <div className="card mono small mcp-card" style={{ lineHeight: 1.9 }}>
        list_cases(status) · get_case_summary(case_id) · recompute_foir(case_id, proposed_emi) · check_policy(case_id) · list_red_flags(case_id)
        <div className="muted" style={{ fontFamily: "var(--font-sans)", marginTop: 8 }}>Read-only. An assistant can answer “what would FOIR be at ₹15,000?” without changing the case.</div>
      </div>
    </div>
  );
}
