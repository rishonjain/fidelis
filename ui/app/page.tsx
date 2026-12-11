/* eslint-disable @typescript-eslint/no-explicit-any */
"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api, caseState, inr, pct } from "@/lib/api";
import { CountUp, Meter, Pill } from "@/components/ui";

const PAINS = [
  ["Statements arrive locked and unlike each other.", "Password-protected PDFs, a different column layout for every bank, and pages that don't add up."],
  ["Income hides in the narrations.", "Salary credits, EMIs, bounces and betting apps are buried among hundreds of UPI lines."],
  ["Every file is checked differently.", "FOIR is worked out by hand, and the same policy is applied unevenly across branches and analysts."],
  ["Memos are written by hand.", "Hours per file, numbers re-keyed from PDFs, and no trail from the memo back to the page."],
];

const PRODUCTS = [
  { name: "Underwriter", tag: "A senior analyst's checks, on every file.",
    body: "Computes income, existing EMIs, FOIR, average balance and bureau conduct in code, tests each against your credit policy and drafts the memo. Every figure links to the statement page it came from.",
    proof: "avg_ms", proofLabel: "Per file in the live demo" },
  { name: "Statement Reader", tag: "Bank statements and bureau reports, read and checked.",
    body: "Unlocks password-protected PDFs, finds the column layout, reads every row and re-checks the running balance. Flags PDFs edited after they were issued and names that don't match the application.",
    proof: "transactions", proofLabel: "Transactions read in the demo" },
  { name: "Officer Console", tag: "The officer stays in charge.",
    body: "Override a number with a reason, recategorise a transaction, record approve, refer or reject. Decided files lock, and every action lands in the audit log.",
    proof: "flags", proofLabel: "Red flags raised for review" },
  { name: "API & MCP tools", tag: "Plug it into your stack and your assistant.",
    body: "A REST API for your loan system, plus read-only MCP tools so an assistant can answer “what would FOIR be at a ₹15,000 EMI?” without touching the file.",
    fixed: "5", proofLabel: "Read-only MCP tools" },
  { name: "Document Chaser", tag: "Collects what's missing, on WhatsApp.", soon: true,
    body: "Messages the borrower in Hindi or their own language when a statement month or the bureau consent is missing, checks each upload as it lands, and hands over a complete file.",
    fixed: "—", proofLabel: "On the roadmap" },
];

const AUDIENCES = [
  { name: "NBFCs", line: "Personal and consumer loans to salaried borrowers.",
    ticks: ["Salary-account statements from any bank layout", "FOIR, score, DPD and enquiry checks against your policy", "A cited memo in seconds, in your template"] },
  { name: "Digital lenders", line: "App-based lending at volume, with a regulated partner.",
    ticks: ["The regulated lender makes and records every decision", "Reasons and overrides kept in an audit log", "API and MCP access for your own tools"] },
  { name: "Small finance & co-op banks", line: "Consistent credit checks across every branch.",
    ticks: ["Runs on your own servers; no data leaves", "Optional local language model, no outside API calls", "The same policy applied to every file"] },
];

const DOCS = [
  ["Bank statements", "Text PDFs, password-protected or not, any column layout.", true],
  ["Credit bureau reports", "Score, accounts, EMIs, DPD and enquiries.", true],
  ["PDF integrity", "Editing-tool metadata and the running-balance trail.", true],
  ["Payslips & Form 16", "Employer, gross and net pay cross-checked against credits.", false],
  ["ITR & GST returns", "For self-employed and small-business borrowers.", false],
  ["UPI & Account Aggregator", "PhonePe, Google Pay and Paytm histories; AA consent feeds.", false],
];

const TRUST = [
  ["The officer decides", "The system never approves or rejects. It prepares the file; a person signs."],
  ["Built for RBI's digital lending rules", "Decisions, reasons and overrides are recorded against a named officer."],
  ["Built with the DPDP Act in mind", "PAN, Aadhaar and account numbers are masked before the model or logs see them."],
  ["Runs inside your walls", "Docker on your servers, an optional local model, data stays in India."],
  ["No protected attributes", "Gender, religion, caste and marital status are never read or used."],
];

const STEPS = [
  ["Statement Reader", "Read and verified", "The statement and bureau report are unlocked, read row by row and balance-checked."],
  ["Underwriter", "Measured against policy", "Income, EMIs and FOIR are computed in code and tested against the credit policy."],
  ["Underwriter", "Risks surfaced", "Bounces, cash spikes and mismatches are raised, each cited to its page."],
  ["Officer Console", "Decided by a person", "The credit officer reviews the memo, adjusts with reasons and records the decision."],
];

export default function Product() {
  const [stats, setStats] = useState<any>(null);
  const [file, setFile] = useState<any>(null);
  const [aud, setAud] = useState(0);

  useEffect(() => {
    api("/stats").then(setStats).catch(() => {});
    api("/cases").then((rows: any[]) => {
      const pick = rows.find((r) => r.status === "ready" && caseState(r).group === "review" && r.flags.length) ?? rows[0];
      if (pick) api(`/cases/${pick.id}`).then(setFile).catch(() => {});
    }).catch(() => {});
  }, []);

  const live = (key: string) => (stats?.[key] == null ? "—" : key === "avg_ms"
    ? <><CountUp value={stats.avg_ms} /> ms</> : <CountUp value={stats[key]} format={(n) => Math.round(n).toLocaleString("en-IN")} />);

  return (
    <div>
      <section className="band hero">
        <Pill tone="info">AI pre-underwriting for Indian lenders</Pill>
        <h1>Underwrite any salaried borrower<br /><span className="grad">in seconds, not hours.</span></h1>
        <p>Fidelis turns bank statements and bureau reports into decision-ready credit memos for NBFCs,
          digital lenders and banks. Every number is cited to its page. Your credit officer makes every call.</p>
        <div className="row" style={{ marginTop: 32 }}>
          <Link href="/cases" className="button light">Open the live demo</Link>
          <Link href="/how-it-works" className="button outline">How it works</Link>
        </div>
        <div className="figures">
          <span className="fig"><b>{live("cases")}</b>Files in the demo</span>
          <span className="fig"><b>{live("avg_ms")}</b>Avg prep per file</span>
          <span className="fig"><b>{live("transactions")}</b>Transactions read</span>
          <span className="fig" style={{ opacity: .7 }}>All data synthetic</span>
        </div>
      </section>

      <section className="section">
        <div className="kicker">The problem</div>
        <h2 className="big">Retail credit in India breaks in four places.</h2>
        <div className="pains">
          {PAINS.map(([t, b], i) => (
            <div key={t}><span className="n-mono">0{i + 1}</span><h3>{t}</h3><p>{b}</p></div>
          ))}
        </div>
      </section>

      <section className="section">
        <div className="kicker">The suite</div>
        <h2 className="big">One pipeline, from the statement PDF to a signed decision.</h2>
        <p className="lede">Start with the Underwriter on its own, or run the whole suite. Each part does one job and
          hands a checked result to the next.</p>
        <div className="products">
          {PRODUCTS.map((p, i) => (
            <div key={p.name} className={`product ${p.soon ? "soon" : ""}`}>
              <span className="n-mono">0{i + 1}</span>
              <div>
                <h3>{p.name}</h3>
                <div className="tagline">{p.tag}</div>
                {p.soon && <div style={{ marginTop: 10 }}><Pill tone="neutral">On the roadmap</Pill></div>}
              </div>
              <p>{p.body}</p>
              <div className="proof">
                <b>{p.fixed ?? live(p.proof!)}</b>
                <span className="eyebrow">{p.proofLabel}</span>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="section">
        <div className="kicker">Follow one file</div>
        <h2 className="big">From a locked PDF to a memo the officer can sign.</h2>
        <div className="story">
          <ol>
            {STEPS.map(([prod, h, b], i) => (
              <li key={h}><span className="n-mono">STEP 0{i + 1} · {prod.toUpperCase()}</span><h3>{h}</h3><p>{b}</p></li>
            ))}
            <li><Link href={file ? `/cases/${file.id}` : "/cases"} className="button">Open this file in the demo</Link></li>
          </ol>
          <MemoCard c={file} />
        </div>
      </section>

      <section className="section">
        <div className="kicker">Who it&apos;s for</div>
        <h2 className="big">Built for the lenders who read Indian bank statements every day.</h2>
        <div className="aud">
          <div className="aud-list">
            {AUDIENCES.map((a, i) => (
              <button key={a.name} className={aud === i ? "on" : ""} onClick={() => setAud(i)}>
                <span className="n-mono">0{i + 1}</span>{a.name}
              </button>
            ))}
          </div>
          <div className="card">
            <h2>{AUDIENCES[aud].name}</h2>
            <p style={{ fontSize: 18, margin: 0 }}>{AUDIENCES[aud].line}</p>
            <ul className="ticks">{AUDIENCES[aud].ticks.map((t) => <li key={t}>{t}</li>)}</ul>
          </div>
        </div>
      </section>

      <section className="section">
        <div className="kicker">Documents</div>
        <h2 className="big">What it reads today, and what comes next.</h2>
        <div className="docs">
          {DOCS.map(([t, b, now]) => (
            <div key={t as string}>
              <div className="row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
                <h3 style={{ margin: 0 }}>{t}</h3>
                <Pill tone={now ? "good" : "neutral"}>{now ? "Reads today" : "Roadmap"}</Pill>
              </div>
              <p>{b}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="section">
        <div className="kicker">Control & compliance</div>
        <h2 className="big">Runs inside your credit policy, not around it.</h2>
        <div className="trust">
          {TRUST.map(([t, b], i) => (
            <div key={t}><span className="n-mono">{["i", "ii", "iii", "iv", "v"][i]}.</span><h3>{t}</h3><p>{b}</p></div>
          ))}
        </div>
        <p className="muted small" style={{ marginTop: 20 }}>A showcase project: no certification is claimed, and the
          demo runs on synthetic data only.</p>
      </section>

      <section className="cta">
        <h2>See a file go from PDF to memo.</h2>
        <p style={{ color: "rgba(255,255,255,.75)", fontSize: 17, margin: "14px 0 28px" }}>Thirty synthetic loan files are
          ready to open. Click any number to see where it came from.</p>
        <div className="row">
          <Link href="/cases" className="button light">Open the live demo</Link>
          <Link href="/evals" className="button outline">See the evals</Link>
        </div>
      </section>
    </div>
  );
}

function MemoCard({ c }: { c: any }) {
  if (!c?.result) return <div className="skeleton" style={{ minHeight: 420 }} />;
  const m = c.result.metrics;
  const foirCheck = c.result.checks.find((x: any) => x.rule === "max_foir");
  const limit = foirCheck?.threshold ?? 0.5;
  const hot = m.foir.value > limit;
  const st = caseState({ status: c.status, decision: c.decision, fails: c.result.checks.filter((x: any) => x.status === "fail").length, flags: c.result.flags });
  return (
    <div className="card memo-card">
      <div className="file-line">
        <span className="eyebrow">Draft memo · <span style={{ color: "var(--accent)" }}>FILE-{String(c.id).padStart(4, "0")}</span></span>
        <div className="spacer" />
        <Pill tone={st.tone}>{st.label}</Pill>
      </div>
      <div className="serif" style={{ fontSize: 26, marginTop: 14 }}>{c.applicant_name}</div>
      <div className="eyebrow" style={{ marginTop: 4 }}>{c.declared_employer} · Proposed EMI {inr(Number(c.proposed_emi))}</div>
      <div className="rec">
        <b style={hot ? { color: "var(--warn)" } : undefined}>{pct(m.foir.value)}</b>
        <span className="eyebrow">FOIR · income {inr(m.monthly_income.value)}</span>
      </div>
      <Meter value={m.foir.value} limit={limit} hot={hot} scale={["0%", `Policy max ${pct(limit).replace(".0", "")}`, "100%"]} />
      <div style={{ marginTop: 18 }}>
        {c.result.checks.slice(0, 4).map((ch: any) => (
          <div key={ch.rule} className="check">
            <span className="label">{ch.label}</span>
            <Pill tone={ch.status === "pass" ? "good" : ch.status === "fail" ? "bad" : "warn"}>{ch.status}</Pill>
          </div>
        ))}
      </div>
      <div style={{ marginTop: 14 }}>
        {c.result.flags.slice(0, 2).map((f: any, i: number) => (
          <div key={i} className={`flag sev-${f.severity}`} style={{ cursor: "default" }}>
            <span className="ico">{f.severity === "low" ? "i" : "!"}</span>
            <span className="body">{f.message}</span>
            {f.refs[0] && <span className="ref">p.{f.refs[0].page}</span>}
          </div>
        ))}
      </div>
      <div className="eyebrow" style={{ marginTop: 10 }}>Live from the demo · synthetic applicant</div>
    </div>
  );
}
