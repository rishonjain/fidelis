/* eslint-disable @typescript-eslint/no-explicit-any */
"use client";
import { useEffect, useState } from "react";
import { api, FLAG_LABELS, STATIC } from "@/lib/api";
import { Meter, Pill } from "@/components/ui";
import { useScrollReveal, Words } from "@/components/motion";

const FIELD_LABELS: Record<string, string> = { monthly_income: "Monthly income", emi_total: "EMIs", foir: "FOIR", bounces: "Bounces",
  abb: "Avg bank balance", score: "Bureau score", max_dpd_12m: "Max DPD" };

export default function Evals() {
  const [r, setR] = useState<any>(null);
  const [seed, setSeed] = useState(7);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [withModel, setWithModel] = useState(true); // static site: two recorded runs, with and without the model
  const run = (s: number, model = withModel) => {
    setBusy(true); setErr("");
    (STATIC ? fetch(model ? "/evals-llm.json" : "/demo/evals.json").then((x) => x.json()) : api(`/evals?n=30&seed=${s}`)).then(setR).catch((e) => setErr(e.message)).finally(() => setBusy(false));
  };
  useEffect(() => { run(7); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useScrollReveal("", ".page-hero > :not(h1), .page-hero ~ .row");
  useScrollReveal("", ".stats .stat, .two > .card", { ready: !!r, base: 120 });

  return (
    <div>
      <section className="hero page-hero">
        <Pill tone="info">Evaluation</Pill>
        <h1 aria-label="Measured, not assumed."><Words>Measured,</Words> <span className="grad"><Words start={1}>not assumed.</Words></span></h1>
        <p>Each run generates fresh synthetic statements and bureau reports with known true values, runs the full
          pipeline on them and scores every field and red flag. CI fails the build if accuracy drops.</p>
      </section>
      <div className="row" style={{ marginBottom: 20 }}>
        {STATIC ? <>
            <div className="seg">
              <button className={withModel ? "on" : ""} onClick={() => { setWithModel(true); run(7, true); }}>With the language model</button>
              <button className={withModel ? "" : "on"} onClick={() => { setWithModel(false); run(7, false); }}>Rules only</button>
            </div>
            <Pill tone="neutral">Recorded runs. Run it locally to generate a new random set.</Pill>
          </>
          : <button className="primary" onClick={() => { const s = seed + 1; setSeed(s); run(s); }} disabled={busy}>{busy ? "Running…" : "Run on a new random set"}</button>}
        <span className="muted small mono">30 cases · seed {seed}</span>
      </div>
      {err && <div className="error">{err}</div>}
      {!r && !err && <div className="skeleton" />}
      {r && (
        <div className="stack">
          <div className="stats">
            <div className="stat"><div className="stat-label">Cases</div><div className="stat-value">{r.cases}</div><div className="stat-sub">Generated for this run</div></div>
            <div className="stat"><div className="stat-label">Avg time per case</div><div className="stat-value">{r.llm ? `${(r.avg_ms_per_case / 1000).toFixed(1)} s` : `${r.avg_ms_per_case} ms`}</div><div className="stat-sub">{r.llm ? "Rules plus hosted model" : "Rules-only pipeline"}</div></div>
            <div className="stat"><div className="stat-label">Field misses</div><div className="stat-value">{r.misses.length}</div><div className="stat-sub">Values outside tolerance</div></div>
            <div className="stat"><div className="stat-label">LLM tokens</div><div className="stat-value">{r.llm_tokens}</div><div className="stat-sub">{r.llm ? "Free hosted model, synthetic data only" : "Model off in this run"}</div></div>
          </div>
          <div className="two">
            <div className="card">
              <h2>Field accuracy <span className="dim small">· pass ≥ {r.thresholds.field_accuracy * 100}%</span></h2>
              {Object.entries(r.field_accuracy).map(([k, v]: any) => (
                <div key={k} className="bar-row">
                  <span>{FIELD_LABELS[k] ?? k}</span>
                  <Meter value={v} limit={r.thresholds.field_accuracy} hot={v < r.thresholds.field_accuracy} />
                  <span className="mono" style={{ textAlign: "right" }}>{(v * 100).toFixed(1)}%</span>
                </div>
              ))}
            </div>
            <div className="card">
              <h2>Red-flag detection</h2>
              <table>
                <thead><tr><th>Flag</th><th className="num">Precision</th><th className="num">Recall</th></tr></thead>
                <tbody>{Object.entries(r.flags).map(([k, v]: any) => (
                  <tr key={k}><td>{FLAG_LABELS[k] ?? k}</td>
                    <td className="num">{v.precision == null ? "—" : `${(v.precision * 100).toFixed(0)}%`}</td>
                    <td className="num">{v.recall == null ? "—" : `${(v.recall * 100).toFixed(0)}%`}</td></tr>
                ))}</tbody>
              </table>
            </div>
          </div>
          <div className="notice small">
            Honest caveat: the generator and the parser were written by the same author, so a perfect score here proves the
            pipeline is internally consistent, not that it handles every real bank&apos;s layout. The real test is a set of
            consented, already-decided files from a lender.
          </div>
        </div>
      )}
    </div>
  );
}
