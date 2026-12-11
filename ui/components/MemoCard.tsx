/* eslint-disable @typescript-eslint/no-explicit-any */
import { Meter, Pill } from "@/components/ui";
import { caseState, inr, pct } from "@/lib/api";

/** Draft memo summary for one file. `c` is a case-shaped object: {id?, applicant_name, declared_employer, proposed_emi, status, decision, result}. */
export function MemoCard({ c, footer = "Live from the demo · synthetic applicant" }: { c: any; footer?: string }) {
  if (!c?.result) return <div className="skeleton" style={{ minHeight: 420 }} />;
  const m = c.result.metrics;
  const foirCheck = c.result.checks.find((x: any) => x.rule === "max_foir");
  const limit = foirCheck?.threshold ?? 0.5;
  const hot = m.foir.value > limit;
  const st = caseState({ status: c.status, decision: c.decision, fails: c.result.checks.filter((x: any) => x.status === "fail").length, flags: c.result.flags });
  return (
    <div className="card memo-card">
      <div className="file-line">
        <span className="eyebrow">Draft memo{c.id != null && <> · <span style={{ color: "var(--accent)" }}>FILE-{String(c.id).padStart(4, "0")}</span></>}</span>
        <div className="spacer" />
        <Pill tone={st.tone}>{st.label}</Pill>
      </div>
      <div className="serif" style={{ fontSize: 26, marginTop: 14 }}>{c.applicant_name}</div>
      <div className="eyebrow" style={{ marginTop: 4 }}>{c.declared_employer} · Proposed EMI {inr(Number(c.proposed_emi))}</div>
      <div className="rec">
        <b style={hot ? { color: "var(--warn)" } : undefined}>{pct(m.foir.value)}</b>
        <span className="eyebrow">FOIR · {m.income_type?.value === "self_employed" ? "est. income" : "income"} {inr(m.monthly_income.value)}</span>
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
      <div className="eyebrow" style={{ marginTop: 10 }}>{footer}</div>
    </div>
  );
}
