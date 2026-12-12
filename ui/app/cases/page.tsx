/* eslint-disable @typescript-eslint/no-explicit-any */
"use client";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { api, caseState, FLAG_LABELS, inrShort, pct, peek, SEVERITY_TONE, STATIC } from "@/lib/api";
import { Avatar, CountUp, Meter, Pill } from "@/components/ui";
import { useScrollReveal, Words } from "@/components/motion";

const GROUPS = [["all", "All"], ["clean", "Clean"], ["review", "Needs review"], ["decided", "Decided"]] as const;
const FOIR_LIMIT = 0.5;

export default function Cases() {
  const [rows, setRows] = useState<any[] | null>(() => peek("/cases") ?? null);
  const [stats, setStats] = useState<any>(() => peek("/stats") ?? null);
  const [group, setGroup] = useState<string>("all");
  const [q, setQ] = useState("");
  const [error, setError] = useState("");
  const [resetting, setResetting] = useState(false);
  useScrollReveal("", ".hero > :not(h1):not(.aurora), .toolbar");

  const load = () => {
    api("/cases").then(setRows).catch((e) => setError(e.message));
    api("/stats").then(setStats).catch(() => {});
  };
  useEffect(() => {
    load();
    const t = setInterval(load, 6000);
    return () => clearInterval(t);
  }, []);

  const enriched = useMemo(() => (rows ?? []).map((r) => ({ ...r, state: caseState(r) })), [rows]);
  const counts = useMemo(() => {
    const c: Record<string, number> = { all: enriched.length, clean: 0, review: 0, decided: 0 };
    enriched.forEach((r) => { if (r.state.group in c) c[r.state.group]++; });
    return c;
  }, [enriched]);
  const shown = enriched.filter((r) => (group === "all" || r.state.group === group) &&
    (!q || `${r.applicant_name} ${r.declared_employer ?? ""}`.toLowerCase().includes(q.toLowerCase())));

  const reset = async () => {
    if (!confirm("Reset the demo? This deletes all cases and re-seeds 30 synthetic ones.")) return;
    setResetting(true);
    try { await api("/demo/reset", { method: "POST" }); load(); } finally { setResetting(false); }
  };

  return (
    <div>
      <section className="band hero">
        <div className="aurora" aria-hidden><i /><i /><i /></div>
        <Pill tone="info">Demo · 30 synthetic loan files</Pill>
        <h1 aria-label="The underwriting queue. Open any file to see the memo.">
          <Words>The underwriting queue.</Words><br />
          <span className="grad"><Words start={3}>Open any file to see the memo.</Words></span>
        </h1>
        <p>Every file below was read, checked against the credit policy and drafted by the pipeline. Click a number on
          any memo to see the statement rows behind it.</p>
        <div className="figures">
          <Fig label="Files prepared" value={stats?.cases} />
          <Fig label="Avg prep time" value={stats?.avg_ms} fmt={(n) => `${(n / 1000).toFixed(2)}s`} />
          <Fig label="Transactions read" value={stats?.transactions} fmt={(n) => Math.round(n).toLocaleString("en-IN")} />
          <Fig label="Red flags raised" value={stats?.flags} />
        </div>
      </section>

      <div className="toolbar">
        <div className="seg" role="tablist">
          {GROUPS.map(([k, label]) => (
            <button key={k} role="tab" aria-selected={group === k} className={group === k ? "on" : ""} onClick={() => setGroup(k)}>
              {label}<span className="count">{counts[k]}</span>
            </button>
          ))}
        </div>
        <div className="spacer" />
        <input placeholder="Search applicant or employer" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search" />
        {stats?.demo && !STATIC && <button className="ghost" onClick={reset} disabled={resetting}>{resetting ? "Resetting…" : "Reset demo"}</button>}
        {!STATIC && <Link href="/cases/new" className="button">New case</Link>}
      </div>

      {error && <div className="error">{error}</div>}
      <div className="cases">
        {!rows && !error && Array.from({ length: 6 }).map((_, i) => <div key={i} className="skeleton" />)}
        {shown.map((r, i) => <CaseCard key={r.id} r={r} i={i} />)}
      </div>
      {rows && shown.length === 0 && (
        <div className="empty">{rows.length === 0 ? "No cases yet — the demo data is being prepared." : "No cases match this filter."}</div>
      )}
    </div>
  );
}

function Fig({ label, value, fmt }: { label: string; value?: number | null; fmt?: (n: number) => string }) {
  return <span className="fig"><b>{value == null ? "—" : <CountUp value={Number(value)} format={fmt} />}</b>{label}</span>;
}

function CaseCard({ r, i }: { r: any; i: number }) {
  const hot = r.foir != null && r.foir > FOIR_LIMIT;
  const sub = [r.declared_employer, r.bank && r.bank.replace(/\b(\w)(\w*)/g, (_: string, a: string, b: string) => a + b.toLowerCase())]
    .filter(Boolean).join(" · ");
  return (
    <Link href={`/cases/${r.id}`} className="case-card" style={{ animationDelay: `${Math.min(i, 12) * 35}ms` }}>
      <div className="file-line">
        <span className="eyebrow">Credit memo · <span className="id">FILE-{String(r.id).padStart(4, "0")}</span></span>
        <div className="spacer" />
        <Pill tone={r.state.tone}>{r.state.label}</Pill>
      </div>
      <div className="case-head">
        <div className="who">
          <div className="name">{r.applicant_name}</div>
          <div className="sub">{sub || "—"}</div>
        </div>
        <Avatar name={r.applicant_name} size={36} />
      </div>
      <div>
        <div className="foir-line">
          <span className="eyebrow">FOIR</span>
          <span className="v" style={hot ? { color: "var(--warn)" } : undefined}>{pct(r.foir)}</span>
        </div>
        <Meter value={r.foir} limit={FOIR_LIMIT} hot={hot} scale={["0%", `Policy max ${pct(FOIR_LIMIT).replace(".0", "")}`, "100%"]} />
      </div>
      <div className="minis">
        <div className="mini"><div className="k">Income</div><div className="v">{inrShort(r.income)}</div></div>
        <div className="mini"><div className="k">Score</div><div className="v">{r.score ?? "—"}</div></div>
        <div className="mini"><div className="k">Policy fails</div><div className="v">{r.fails}</div></div>
      </div>
      <div className="chips">
        {r.flags.length === 0 && <Pill tone="good">No red flags</Pill>}
        {r.flags.slice(0, 3).map((f: any, j: number) => (
          <Pill key={j} tone={SEVERITY_TONE[f.severity]}>{FLAG_LABELS[f.code] ?? f.code}</Pill>
        ))}
        {r.flags.length > 3 && <Pill tone="neutral">+{r.flags.length - 3}</Pill>}
      </div>
    </Link>
  );
}
