/* eslint-disable @typescript-eslint/no-explicit-any */
"use client";
import { useCallback, useEffect, useState } from "react";
import { api, pct, peek, STATIC, when } from "@/lib/api";
import { useScrollReveal, Words } from "@/components/motion";

const RULE_LABELS: Record<string, string> = {
  max_foir: "Max FOIR (0–1)",
  min_score: "Min bureau score",
  max_dpd_12m: "Max DPD in 12 months",
  max_enquiries_6m: "Max enquiries in 6 months",
  min_monthly_income: "Min monthly income (Rs)",
  max_bounces: "Max bounces",
  se_income_factor: "Self-employed: share of business credits counted as income (0–1)",
  se_max_foir: "Self-employed: max FOIR (0–1)",
};

export default function Admin() {
  const [m, setM] = useState<any>(() => peek("/admin/metrics") ?? null);
  const [error, setError] = useState("");
  useEffect(() => { api("/admin/metrics").then(setM).catch((e) => setError(e.message)); }, []);
  useScrollReveal(".stack > .card", ".metric", { ready: !!m, base: 150 });
  if (error) return <div className="error">{error}</div>;
  return (
    <div className="stack">
      <h1 style={{ margin: "48px 0 8px", fontSize: 40, letterSpacing: "-0.03em" }} aria-label="Monitoring"><Words>Monitoring</Words></h1>
      {m && <Metrics m={m} />}
      {!STATIC && <PolicyEditor />}
      {!STATIC && <Users />}
    </div>
  );
}

function Metrics({ m }: any) {
  const count = (rows: any[], key: string) => Object.fromEntries(rows.map((r) => [r[key] ?? "none", r.n]));
  const status = count(m.cases_by_status, "status");
  return (
    <div className="card stack">
      <h2>Monitoring (last 30 days)</h2>
      {m.static && <div className="muted small">A recorded snapshot of the 30 demo cases, not live traffic. The live Try it page stores nothing, so it has no monitoring data.</div>}
      <div className="grid">
        <div className="metric"><div className="label">Language model</div>
          <div className="value">{m.llm_available ? "On" : "Off"}</div>
          <div className="muted small">{m.recorded_with ? `Demo processed with ${m.recorded_with}` : m.llm_available ? "" : "Rules-only mode: categories and memo still work"}</div></div>
        <div className="metric"><div className="label">Avg time per case</div>
          <div className="value">{m.per_case?.avg_ms != null ? `${(m.per_case.avg_ms / 1000).toFixed(1)} s` : "—"}</div></div>
        <div className="metric"><div className="label">Avg LLM tokens per case</div>
          <div className="value">{m.per_case?.avg_tokens ?? "—"}</div></div>
        <div className="metric"><div className="label">Override rate</div>
          <div className="value">{m.override_rate != null ? `${m.override_rate}%` : "—"}</div>
          <div className="muted small">Cases where an officer changed a number</div></div>
        <div className="metric"><div className="label">Officer category fixes</div><div className="value">{m.officer_recategorised}</div></div>
        <div className="metric"><div className="label">Cases</div>
          <div className="small">{Object.entries(status).map(([k, v]) => `${k}: ${v}`).join(" · ") || "—"}</div></div>
      </div>
      <h3>Pipeline steps</h3>
      <table>
        <thead><tr><th>Step</th><th className="num">Runs</th><th className="num">Avg</th><th className="num">p95</th>
          <th className="num">LLM calls</th><th className="num">Tokens in/out</th><th className="num">Failures</th></tr></thead>
        <tbody>{m.steps.map((s: any) => (
          <tr key={s.step}><td>{s.step}</td><td className="num">{s.runs}</td><td className="num">{s.avg_ms} ms</td>
            <td className="num">{s.p95_ms} ms</td><td className="num">{s.llm_calls}</td>
            <td className="num">{s.tokens_in}/{s.tokens_out}</td><td className="num">{s.fail_pct}%</td></tr>
        ))}</tbody>
      </table>
      <div className="row" style={{ alignItems: "flex-start" }}>
        <div style={{ flex: 1 }}><h3>Red flags raised</h3>
          <table><tbody>{m.flags.map((f: any) => <tr key={f.code}><td>{f.code}</td><td className="num">{f.n}</td></tr>)}</tbody></table></div>
        <div style={{ flex: 1 }}><h3>Category source</h3>
          <table><tbody>{m.categories_by_source.map((f: any) => <tr key={f.category_source}><td>{f.category_source}</td>
            <td className="num">{f.n}</td></tr>)}</tbody></table></div>
        <div style={{ flex: 1 }}><h3>Decisions</h3>
          <table><tbody>{m.decisions.map((f: any) => <tr key={f.decision}><td>{f.decision}</td><td className="num">{f.n}</td></tr>)}</tbody></table></div>
      </div>
    </div>
  );
}

function PolicyEditor() {
  const [p, setP] = useState<any>(() => peek("/admin/policy") ?? null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const load = useCallback(() => api("/admin/policy").then(setP), []);
  useEffect(() => { load(); }, [load]);
  if (!p) return null;
  const save = async () => {
    setErr("");
    setMsg("Saving… (embedding the policy text can take a minute)");
    try {
      const r = await api("/admin/policy", { method: "PUT", body: JSON.stringify({ rules: p.rules, text: p.text }) });
      setMsg(`Saved. ${r.chunks} policy passages${r.embedded ? ", embedded for search" : ", keyword search only (model offline)"}.`);
      load();
    } catch (e) { setErr((e as Error).message); setMsg(""); }
  };
  return (
    <div className="card stack">
      <h2>Credit policy</h2>
      <p className="muted small">Rules are checked in code. The text is only quoted next to each check. New values apply
        to cases processed or edited after saving. Last updated {when(p.updated_at)}.</p>
      <div className="grid">
        {Object.entries(RULE_LABELS).map(([k, label]) => (
          <label key={k} className="field">{label}
            <input type="number" step="any" value={p.rules[k] ?? ""}
                   onChange={(e) => setP({ ...p, rules: { ...p.rules, [k]: e.target.value === "" ? undefined : Number(e.target.value) } })} />
          </label>
        ))}
      </div>
      <label className="field">Policy text (paste the lender&apos;s credit policy; separate sections with blank lines)
        <textarea style={{ minHeight: 160 }} value={p.text} onChange={(e) => setP({ ...p, text: e.target.value })} />
      </label>
      <div className="row">
        <button onClick={save}>Save policy</button>
        <span className="muted small">{msg} Max FOIR currently {pct(p.rules.max_foir)}.</span>
      </div>
      {err && <div className="error">{err}</div>}
    </div>
  );
}

function Users() {
  const [users, setUsers] = useState<any[]>(() => peek("/admin/users") ?? []);
  const [form, setForm] = useState({ email: "", password: "", role: "officer" });
  const [err, setErr] = useState("");
  const load = useCallback(() => api("/admin/users").then(setUsers), []);
  useEffect(() => { load(); }, [load]);
  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    try {
      await api("/admin/users", { method: "POST", body: JSON.stringify(form) });
      setForm({ email: "", password: "", role: "officer" });
      load();
    } catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="card stack">
      <h2>Users</h2>
      <table><thead><tr><th>Email</th><th>Role</th><th>Added</th></tr></thead>
        <tbody>{users.map((u) => <tr key={u.id}><td>{u.email}</td><td>{u.role}</td><td className="muted">{when(u.created_at)}</td></tr>)}</tbody>
      </table>
      <form className="row" onSubmit={add}>
        <input type="email" placeholder="Email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
        <input type="password" placeholder="Password (10+ characters)" minLength={10} required value={form.password}
               onChange={(e) => setForm({ ...form, password: e.target.value })} autoComplete="new-password" />
        <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
          <option value="officer">Officer</option><option value="admin">Admin</option>
        </select>
        <button>Add user</button>
      </form>
      {err && <div className="error">{err}</div>}
    </div>
  );
}
