/* eslint-disable @typescript-eslint/no-explicit-any */
"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { useScrollReveal, Words } from "@/components/motion";
import { api, caseState, inr, pct, Ref, SEVERITY_TONE, STATIC, READ_ONLY, when } from "@/lib/api";
import { Avatar, Meter, Pill, Stat } from "@/components/ui";

const STEP_NAMES: Record<string, string> = { classify_docs: "Classify", parse_docs: "Parse", categorise_rows: "Categorise",
  compute_metrics: "Metrics", check_policy: "Policy", write_memo: "Memo" };
const num = (x: any) => (x == null ? "—" : String(x));
const METRICS: { key: string; label: string; fmt: (x: any) => string; edit?: boolean }[] = [
  { key: "monthly_income", label: "Monthly income", fmt: inr, edit: true },
  { key: "obligations", label: "Existing EMIs", fmt: inr, edit: true },
  { key: "proposed_emi", label: "Proposed EMI", fmt: inr, edit: true },
  { key: "abb", label: "Avg bank balance", fmt: inr },
  { key: "score", label: "Bureau score", fmt: num },
  { key: "bounces", label: "Bounces", fmt: num },
  { key: "enquiries_6m", label: "Enquiries (6m)", fmt: num },
  { key: "betting_total", label: "Betting debits", fmt: inr },
  { key: "cash_deposits_30d", label: "Cash deposits (30d)", fmt: inr },
];
const TABS = ["Analysis", "Transactions", "Memo", "Activity"] as const;
type Focus = { key?: string; tx?: number; label: string } | null;
// which transaction categories sit behind a metric or flag (mirrors METRIC_CATEGORIES in api/main.py)
const FOCUS_CATEGORIES: Record<string, string[]> = {
  monthly_income: ["salary", "business_credit", "upi_in", "cash_deposit", "transfer_in"], obligations: ["emi"], emi_total: ["emi"], bounces: ["bounce"], betting_total: ["betting"],
  cash_deposits_30d: ["cash_deposit"], bounce: ["bounce"], betting: ["betting"], cash_spike: ["cash_deposit"],
  new_loans: ["loan_disbursal"], uncategorised: ["unknown"], salary_gap: ["salary"], employer_mismatch: ["salary"],
  income_estimated: ["business_credit", "upi_in", "cash_deposit", "transfer_in"], cash_heavy: ["cash_deposit"], uneven_turnover: ["business_credit", "upi_in", "cash_deposit"],
};

export default function CasePage() {
  const { id } = useParams<{ id: string }>();
  const [c, setC] = useState<any>(null);
  const [doc, setDoc] = useState<number | null>(null);
  const [page, setPage] = useState(1);
  const [focus, setFocus] = useState<Focus>(null);
  const [tab, setTab] = useState<(typeof TABS)[number]>("Analysis");
  const [imgLoading, setImgLoading] = useState(true);
  const [error, setError] = useState("");
  const [txRows, setTxRows] = useState<any[]>([]); // static mode draws highlights itself from each row's box

  const load = useCallback(async () => {
    try {
      const data = await api(`/cases/${id}`);
      setC(data);
      setDoc((d) => d ?? data.documents.find((x: any) => x.doc_type === "bank_statement")?.id ?? data.documents[0]?.id ?? null);
    } catch (e) { setError((e as Error).message); }
  }, [id]);
  useEffect(() => { load(); }, [load]);
  useScrollReveal(".split .card, .card.pipeline ~ .card", ".crumbs, .case-title, .pipeline, .split > *", { ready: !!c, base: 60 });
  useEffect(() => { if (STATIC) api(`/cases/${id}/transactions`).then((d) => setTxRows(d.rows)).catch(() => {}); }, [id]);
  useEffect(() => {
    if (!c || !["queued", "processing"].includes(c.status)) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [c, load]);

  const show = (ref: Ref | undefined, f: Focus) => {
    if (ref) { setDoc(ref.doc_id); setPage(ref.page); }
    setFocus(f);
    setImgLoading(true);
  };

  if (error) return <div className="error">{error}</div>;
  if (!c) return <div className="skeleton" style={{ minHeight: 500 }} />;

  const res = c.result;
  const state = caseState({ status: c.status, decision: c.decision,
    fails: res?.checks?.filter((x: any) => x.status === "fail").length ?? 0, flags: res?.flags ?? [] });
  const currentDoc = c.documents.find((d: any) => d.id === doc);
  const docLabel = (d: any) => (d.doc_type === "bureau_report" ? "Bureau report" : d.doc_type === "bank_statement" ? "Bank statement" : d.filename);
  const statement = res?.statements && Object.values(res.statements)[0] as any;
  const q = focus?.tx ? `?tx=${focus.tx}` : focus?.key ? `?focus=${focus.key}` : "";
  const editable = c.status === "ready" && !STATIC;
  const highlights = !STATIC || !focus ? [] : txRows.filter((r) => r.box && r.doc_id === doc && r.page === page &&
    (focus.tx ? r.id === focus.tx : (FOCUS_CATEGORIES[focus.key ?? ""] ?? []).includes(r.category)));

  return (
    <div>
      <Link href="/cases" className="crumbs">← All cases</Link>
      <div className="case-title">
        <Avatar name={c.applicant_name} size={52} />
        <div>
          <div className="row" style={{ gap: 12 }}>
            <h1 aria-label={c.applicant_name}><Words>{c.applicant_name}</Words></h1>
            <Pill tone={state.tone}>{state.label}</Pill>
            <Pill tone="neutral">Case #{c.id}</Pill>
          </div>
          <div className="muted small" style={{ marginTop: 6 }}>
            {[c.declared_employer, statement?.bank, statement?.period?.[0] && `${statement.period[0]} → ${statement.period[1]}`,
              `Proposed EMI ${inr(Number(c.proposed_emi))}`].filter(Boolean).join("  ·  ")}
          </div>
        </div>
        <div className="spacer" />
        {res && <CopyMemo md={res.memo.markdown} />}
        {["ready", "failed"].includes(c.status) && !STATIC && (
          <button className="ghost" onClick={async () => {
            if (!confirm("Re-run the pipeline? Officer category edits are replaced.")) return;
            await api(`/cases/${id}/reprocess`, { method: "POST" }); load();
          }}>Re-run</button>
        )}
      </div>

      <Pipeline steps={c.steps} status={c.status} />
      {c.status === "failed" && <div className="error" style={{ marginTop: 16 }}>Processing failed: {c.error}</div>}

      <div className="split">
        <div className="card viewer">
          <div className="row">
            <div className="tabs">
              {c.documents.map((d: any) => (
                <button key={d.id} className={d.id === doc ? "on" : ""} onClick={() => { setDoc(d.id); setPage(1); setImgLoading(true); }}>
                  {docLabel(d)}
                </button>
              ))}
            </div>
            <div className="spacer" />
            {currentDoc?.pages > 1 && (
              <div className="row" style={{ gap: 6 }}>
                <button className="ghost" disabled={page <= 1} onClick={() => { setPage(page - 1); setImgLoading(true); }} aria-label="Previous page">‹</button>
                <span className="mono small">{page} / {currentDoc.pages}</span>
                <button className="ghost" disabled={page >= currentDoc.pages} onClick={() => { setPage(page + 1); setImgLoading(true); }} aria-label="Next page">›</button>
              </div>
            )}
          </div>
          <div className="page">
            {doc && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={STATIC ? `/demo/pages/${doc}-${page}.jpg` : `/api/documents/${doc}/pages/${page}.png${q}`} alt={`Page ${page} of the ${docLabel(currentDoc ?? {})}`}
                   className={imgLoading ? "loading" : ""} onLoad={() => setImgLoading(false)} onError={() => setImgLoading(false)} />
            )}
            {highlights.map((h) => (
              <div key={h.id} style={{ position: "absolute", left: `${h.box[0]}%`, top: `${h.box[1]}%`, width: `${h.box[2]}%`, height: `${h.box[3]}%`,
                background: "rgba(63, 126, 160, 0.24)", border: "1px solid rgba(34, 81, 107, 0.7)", borderRadius: 2, pointerEvents: "none" }} />
            ))}
          </div>
          <div className="highlight-note">
            {focus ? <>
              <Pill tone="info">Highlighting: {focus.label} · p.{page}</Pill>
              <button className="link small" onClick={() => setFocus(null)}>Clear</button>
            </> : <span>Click any number, flag or transaction to see its source rows here.</span>}
            <div className="spacer" />
            {doc && <a className="ref" href={STATIC ? `/demo/pdfs/${doc}.pdf` : `/api/documents/${doc}/file`} target="_blank" rel="noreferrer">Open PDF ↗</a>}
          </div>
        </div>

        <div>
          <div className="tabs under">
            {TABS.map((t) => <button key={t} className={tab === t ? "on" : ""} onClick={() => setTab(t)}>{t}</button>)}
          </div>
          {!res && <div className="card"><p className="muted">Preparing the file… this page updates by itself.</p></div>}
          {res && tab === "Analysis" && <Analysis c={c} res={res} show={show} focus={focus} editable={editable} reload={load} />}
          {res && tab === "Transactions" && <Transactions id={id} editable={editable} show={show} focus={focus} reload={load} />}
          {res && tab === "Memo" && <Memo memo={res.memo} />}
          {tab === "Activity" && <Activity id={id} steps={c.steps} key={c.updated_at} />}
        </div>
      </div>

      {res && <Decision c={c} reload={load} />}
    </div>
  );
}

function Pipeline({ steps, status }: { steps: any[]; status: string }) {
  const latest = steps.slice(0, 6).reverse();
  const names = Object.keys(STEP_NAMES);
  const busy = ["queued", "processing"].includes(status);
  const total = latest.reduce((s, x) => s + x.ms, 0);
  const tokens = latest.reduce((s, x) => s + x.tokens_in + x.tokens_out, 0);
  return (
    <div className="card pipeline">
      {names.map((n, i) => {
        const s = busy ? null : latest.find((x) => x.step === n);
        return (
          <div key={n} style={{ display: "contents" }}>
            <div className="step">
              <span className={`dot ${!s ? "wait" : s.ok ? "" : "fail"}`}>{!s ? "•" : s.ok ? "✓" : "!"}</span>
              <div><div className="name">{STEP_NAMES[n]}</div><div className="ms">{s ? `${s.ms} ms` : busy ? "running" : "—"}</div></div>
            </div>
            {i < names.length - 1 && <div className="link-line" />}
          </div>
        );
      })}
      <div style={{ marginLeft: 20 }}>{!busy && latest.length > 0 && <Pill tone="info">{total} ms · {tokens} tokens</Pill>}</div>
    </div>
  );
}

function Analysis({ c, res, show, focus, editable, reload }: any) {
  const m = res.metrics;
  const foirCheck = res.checks.find((x: any) => x.rule === "max_foir");
  const limit = foirCheck?.threshold ?? 0.5;
  const hot = m.foir.value != null && m.foir.value > limit;
  const [editing, setEditing] = useState<string | null>(null);
  return (
    <div className="stack">
      <div className="card">
        <div className="foir-hero">
          <div>
            <div className="eyebrow">Fixed obligations to income</div>
            <div className="big" style={hot ? { color: "var(--warn)" } : undefined}>{pct(m.foir.value)}</div>
            <div className="formula">({inr(m.obligations.value)} EMIs + {inr(m.proposed_emi.value)} proposed) ÷ {inr(m.monthly_income.value)} income</div>
          </div>
          <div className="spacer" />
          <Pill tone={m.foir.value == null ? "neutral" : hot ? "bad" : "good"}>{hot ? "Over" : "Within"} policy · limit {pct(limit)}</Pill>
        </div>
        <Meter big value={m.foir.value} limit={limit} hot={hot} scale={["0%", `Policy max ${pct(limit).replace(".0", "")}`, "100%"]} />
      </div>

      <div className="metric-grid">
        {METRICS.map(({ key, label, fmt, edit }) => {
          const mv = m[key];
          if (!mv) return null;
          return (
            <Stat key={key} label={label} value={fmt(mv.value)} active={focus?.key === key}
                  sub={mv.refs?.length ? `Source p.${mv.refs.map((r: Ref) => r.page).filter((p: number, i: number, a: number[]) => a.indexOf(p) === i).slice(0, 4).join(", ")}` : key === "proposed_emi" ? "Entered at upload" : "No matching rows"}
                  onClick={mv.refs?.length ? () => show(mv.refs[0], { key, label }) : undefined}>
              {mv.overridden && <div className="overridden">Officer value · computed {fmt(mv.overridden.original)}</div>}
              {editable && edit && (
                <button className="link small" style={{ marginTop: 6 }} onClick={(e) => { e.stopPropagation(); setEditing(key); }}>Override</button>
              )}
            </Stat>
          );
        })}
      </div>
      {editing && <Override id={c.id} field={editing} label={METRICS.find((x) => x.key === editing)!.label}
                            current={m[editing]} done={() => { setEditing(null); reload(); }} />}

      <div className="two">
        <div className="card">
          <h2>Policy checks</h2>
          {res.checks.map((ch: any) => (
            <div key={ch.rule} className="check" title={ch.quote ?? undefined}>
              <span className="label">{ch.label} <span className="dim">{ch.op} {ch.rule === "max_foir" ? pct(ch.threshold) : ch.rule === "min_monthly_income" ? inr(ch.threshold) : ch.threshold}</span></span>
              <span className="mono muted small">{ch.rule === "max_foir" ? pct(ch.value) : ch.rule === "min_monthly_income" ? inr(ch.value) : num(ch.value)}</span>
              <Pill tone={ch.status === "pass" ? "good" : ch.status === "fail" ? "bad" : "warn"}>{ch.status}</Pill>
            </div>
          ))}
        </div>
        <div className="card">
          <h2>Red flags</h2>
          {res.flags.length === 0 && <p className="muted">None found. Nothing unusual in the statements or bureau report.</p>}
          {res.flags.map((f: any, i: number) => (
            <div key={i} className={`flag sev-${f.severity} ${focus?.key === f.code ? "active" : ""}`}
                 onClick={() => f.refs[0] && show(f.refs[0], { key: f.code, label: f.message })}>
              <span className="ico">{f.severity === "low" ? "i" : "!"}</span>
              <span className="body">{f.message}</span>
              {f.refs[0] ? <span className="ref">p.{f.refs[0].page}</span> : <Pill tone={SEVERITY_TONE[f.severity]}>{f.severity}</Pill>}
            </div>
          ))}
        </div>
      </div>

      <Summary res={res} />
    </div>
  );
}

function Summary({ res }: { res: any }) {
  const memo = res.memo;
  const m = res.metrics;
  if (memo.narrative) {
    return (
      <div className="card">
        <div className="row"><h2 style={{ margin: 0 }}>Analyst summary · model-written</h2><Pill tone="good">Verified: every number matches</Pill></div>
        <p className="summary">{memo.narrative}</p>
      </div>
    );
  }
  const fails = res.checks.filter((x: any) => x.status === "fail").map((x: any) => x.label.toLowerCase());
  const serious = res.flags.filter((f: any) => f.severity !== "low").map((f: any) => f.message.toLowerCase());
  const se = m.income_type?.value === "self_employed";
  const text = `${se ? "The applicant is self-employed; estimated monthly income, from business credits, is" : "The applicant's median salary credit is"} ${inr(m.monthly_income.value)} a month, with ${inr(m.obligations.value)} in existing EMIs. ` +
    `The proposed EMI of ${inr(m.proposed_emi.value)} puts FOIR at ${pct(m.foir.value)}. ` +
    (fails.length ? `Policy checks that fail: ${fails.join(", ")}. ` : "All policy checks pass. ") +
    (serious.length ? `Needs attention: ${serious.slice(0, 3).join("; ")}.` : "No serious red flags.");
  return (
    <div className="card">
      <div className="row">
        <h2 style={{ margin: 0 }}>Analyst summary</h2>
        <Pill tone="neutral" title={memo.narrative_problems?.join("; ") || undefined}>
          {memo.narrative_status === "removed" ? "LLM summary removed: failed number check" : "Written from computed values (language model off)"}
        </Pill>
      </div>
      <p className="summary">{text}</p>
    </div>
  );
}

function Override({ id, field, label, current, done }: any) {
  const [value, setValue] = useState(String(current.value ?? ""));
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const save = async () => {
    try {
      await api(`/cases/${id}/override`, { method: "POST", body: JSON.stringify({ field, value: Number(value), reason }) });
      done();
    } catch (e) { setErr((e as Error).message); }
  };
  const clear = async () => { await api(`/cases/${id}/override/${field}`, { method: "DELETE" }); done(); };
  return (
    <div className="card stack">
      <h2>Override {label.toLowerCase()}</h2>
      <p className="muted small">Your value replaces the computed one in FOIR and the policy checks. The reason goes in the audit log.</p>
      <div className="row">
        <input type="number" value={value} onChange={(e) => setValue(e.target.value)} aria-label={`New ${label}`} style={{ width: 160 }} />
        <input placeholder="Reason (required)" value={reason} onChange={(e) => setReason(e.target.value)} style={{ flex: 1 }} />
        <button className="primary" onClick={save} disabled={reason.trim().length < 3 || value === ""}>Save</button>
        {current.overridden && <button className="ghost" onClick={clear}>Use computed value</button>}
        <button className="ghost" onClick={done}>Cancel</button>
      </div>
      {err && <div className="error">{err}</div>}
    </div>
  );
}

function Transactions({ id, editable, show, focus, reload }: any) {
  const [data, setData] = useState<any>(null);
  const [cat, setCat] = useState("");
  const [q, setQ] = useState("");
  const [pending, setPending] = useState<{ id: number; category: string; reason: string } | null>(null);
  const [err, setErr] = useState("");
  const loadTx = useCallback(() => api(`/cases/${id}/transactions`).then(setData), [id]);
  useEffect(() => { loadTx(); }, [loadTx]);
  if (!data) return <div className="skeleton" />;
  const rows = data.rows.filter((r: any) => (!cat || r.category === cat) && (!q || r.narration.toLowerCase().includes(q.toLowerCase())));
  const save = async () => {
    if (!pending) return;
    try {
      await api(`/cases/${id}/transactions/${pending.id}`, { method: "PATCH", body: JSON.stringify({ category: pending.category, reason: pending.reason }) });
      setPending(null); await loadTx(); reload();
    } catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="card stack">
      <div className="row">
        <input placeholder="Search narration" value={q} onChange={(e) => setQ(e.target.value)} style={{ flex: 1 }} />
        <select value={cat} onChange={(e) => setCat(e.target.value)} aria-label="Filter by category">
          <option value="">All categories</option>
          {data.labels.map((l: string) => <option key={l}>{l}</option>)}
        </select>
        <span className="muted small mono">{rows.length}/{data.rows.length}</span>
      </div>
      {err && <div className="error">{err}</div>}
      <div className="scroll">
        <table>
          <thead><tr><th>Date</th><th>Narration</th><th className="num">Amount</th><th>Category</th></tr></thead>
          <tbody>
            {rows.map((r: any) => (
              <tr key={r.id} className={`clickable ${focus?.tx === r.id ? "active" : ""}`}
                  onClick={() => show({ doc_id: r.doc_id, page: r.page }, { tx: r.id, label: r.narration.slice(0, 32) })}>
                <td className="mono small">{r.date}</td>
                <td className="small">{r.narration}</td>
                <td className="num small" style={{ color: r.credit ? "var(--good)" : undefined }}>{r.credit ? `+${inr(r.credit)}` : `−${inr(r.debit)}`}</td>
                <td onClick={(e) => e.stopPropagation()}>
                  {editable ? (
                    <select value={pending && pending.id === r.id ? pending.category : r.category}
                            onChange={(e) => setPending({ id: r.id, category: e.target.value, reason: "" })}>
                      {data.labels.map((l: string) => <option key={l}>{l}</option>)}
                    </select>
                  ) : <Pill>{r.category}</Pill>}
                  <div className="dim small" style={{ marginTop: 4 }}>by {r.category_source}</div>
                  {pending && pending.id === r.id && (
                    <div className="row" style={{ marginTop: 8, gap: 6 }}>
                      <input placeholder="Reason" value={pending.reason} onChange={(e) => setPending((p) => p && { ...p, reason: e.target.value })} />
                      <button onClick={save} disabled={pending.reason.trim().length < 3}>Save</button>
                      <button className="ghost" onClick={() => setPending(null)}>✕</button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Memo({ memo }: any) {
  return (
    <div className="card stack">
      {memo.sections.map((s: any) => (
        <div key={s.title}>
          <div className="eyebrow" style={{ marginBottom: 8 }}>{s.title}</div>
          {s.lines.map((l: string, i: number) => <div key={i} style={{ padding: "3px 0" }}>{l}</div>)}
        </div>
      ))}
    </div>
  );
}

function Activity({ id, steps }: { id: string; steps: any[] }) {
  const [rows, setRows] = useState<any[] | null>(null);
  useEffect(() => { api(`/cases/${id}/audit`).then(setRows); }, [id]);
  return (
    <div className="stack">
      <div className="card">
        <h2>Audit log</h2>
        {!rows ? <p className="muted">Loading…</p> : (
          <table><tbody>{rows.map((r, i) => (
            <tr key={i}><td className="small muted" style={{ whiteSpace: "nowrap" }}>{when(r.at)}</td><td>{r.action}</td>
              <td className="small muted">{r.detail?.reason ?? r.detail?.decision ?? (r.detail?.field ? `${r.detail.field}: ${r.detail.from} → ${r.detail.to}` : "")}</td></tr>
          ))}</tbody></table>
        )}
      </div>
      <div className="card">
        <h2>Pipeline runs</h2>
        <table>
          <thead><tr><th>Step</th><th className="num">Time</th><th className="num">Tokens</th><th>Status</th></tr></thead>
          <tbody>{steps.map((s, i) => (
            <tr key={i}><td>{STEP_NAMES[s.step] ?? s.step}</td><td className="num">{s.ms} ms</td><td className="num">{s.tokens_in + s.tokens_out}</td>
              <td>{s.ok ? <Pill tone="good">ok</Pill> : <Pill tone="bad" title={s.error}>failed</Pill>}</td></tr>
          ))}</tbody>
        </table>
      </div>
    </div>
  );
}

function CopyMemo({ md }: { md: string }) {
  const [ok, setOk] = useState(false);
  return <button className="ghost" onClick={async () => { await navigator.clipboard.writeText(md); setOk(true); setTimeout(() => setOk(false), 1500); }}>{ok ? "Copied ✓" : "Copy memo"}</button>;
}

function Decision({ c, reload }: any) {
  const [decision, setDecision] = useState("refer");
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  if (c.status === "decided") {
    return (
      <div className="card decision">
        <div><h2 style={{ margin: 0 }}>Officer decision</h2><div className="muted small">Recorded and locked</div></div>
        <Pill tone={c.decision === "approve" ? "good" : c.decision === "reject" ? "bad" : "info"}>{c.decision}</Pill>
        <span style={{ flex: 1 }}>{c.decision_reason}</span>
      </div>
    );
  }
  if (c.status !== "ready") return null;
  if (STATIC) return <div className="card decision"><div><h2 style={{ margin: 0 }}>Officer decision</h2><div className="muted small">{READ_ONLY}</div></div></div>;
  const submit = async () => {
    if (!confirm(`Record "${decision}"? Decisions can't be changed.`)) return;
    try {
      await api(`/cases/${c.id}/decision`, { method: "POST", body: JSON.stringify({ decision, reason }) });
      reload();
    } catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="card decision">
      <div><h2 style={{ margin: 0 }}>Officer decision</h2><div className="muted small">The system never recommends. You decide.</div></div>
      <div className="seg">
        {["approve", "refer", "reject"].map((d) => (
          <button key={d} className={decision === d ? "on" : ""} onClick={() => setDecision(d)}>{d[0].toUpperCase() + d.slice(1)}</button>
        ))}
      </div>
      <input placeholder="Reason (required) — e.g. ask for salary slips to explain the cash deposit" value={reason} onChange={(e) => setReason(e.target.value)} />
      <button className="primary" onClick={submit} disabled={reason.trim().length < 5}>Record decision</button>
      {err && <div className="error" style={{ width: "100%" }}>{err}</div>}
    </div>
  );
}
