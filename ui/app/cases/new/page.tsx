"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, READ_ONLY, STATIC } from "@/lib/api";

export default function NewCase() {
  if (STATIC) return <div className="card" style={{ maxWidth: 720, marginTop: 48 }}><h1>New case</h1><p className="muted">{READ_ONLY}</p></div>;
  return <NewCaseForm />;
}

function NewCaseForm() {
  const router = useRouter();
  const [files, setFiles] = useState<File[]>([]);
  const [over, setOver] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const add = (list: FileList | null) => {
    if (!list) return;
    const pdfs = Array.from(list).filter((f) => f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf"));
    if (pdfs.length < list.length) setError("Only PDF files are accepted.");
    setFiles((prev) => [...prev, ...pdfs].slice(0, 10));
  };

  const submit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!files.length) return setError("Add at least one PDF.");
    const form = new FormData(e.currentTarget);
    form.delete("files");
    files.forEach((f) => form.append("files", f));
    setBusy(true);
    setError("");
    try {
      const { id } = await api<{ id: number }>("/cases", { method: "POST", body: form });
      router.push(`/cases/${id}`);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  };

  return (
    <form className="card stack" style={{ maxWidth: 720, marginTop: 48 }} onSubmit={submit}>
      <h1>New case</h1>
      <p className="muted">Upload the applicant&apos;s bank statements and credit bureau report. Use only files the
        applicant has consented to share.</p>
      {error && <div className="error" role="alert">{error}</div>}
      <div className="row" style={{ alignItems: "stretch" }}>
        <label className="field" style={{ flex: 2 }}>Applicant name (as on PAN)
          <input name="applicant_name" required minLength={2} maxLength={120} />
        </label>
        <label className="field" style={{ flex: 1 }}>Proposed EMI (Rs)
          <input name="proposed_emi" type="number" min={0} step={1} required />
        </label>
      </div>
      <div className="row" style={{ alignItems: "stretch" }}>
        <label className="field" style={{ flex: 2 }}>Declared employer or business
          <input name="declared_employer" maxLength={120} />
        </label>
        <label className="field" style={{ flex: 1 }}>How the applicant earns
          <select name="income_type" defaultValue="">
            <option value="">Read it from the statement</option>
            <option value="salaried">Salaried</option>
            <option value="self_employed">Self-employed</option>
          </select>
        </label>
      </div>
      <div className={`dropzone ${over ? "over" : ""}`}
           onDragOver={(e) => { e.preventDefault(); setOver(true); }}
           onDragLeave={() => setOver(false)}
           onDrop={(e) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files); }}>
        <p>Drag PDFs here, or <label className="link" style={{ color: "var(--accent)", cursor: "pointer" }}>
          choose files<input type="file" name="files" accept="application/pdf" multiple hidden
                             onChange={(e) => add(e.target.files)} /></label></p>
        <p className="muted small">Up to 10 PDFs, 20 MB each</p>
      </div>
      {files.length > 0 && (
        <ul>
          {files.map((f, i) => (
            <li key={i} className="row">
              {f.name} <span className="muted small">{(f.size / 1024).toFixed(0)} KB</span>
              <button type="button" className="link" onClick={() => setFiles(files.filter((_, j) => j !== i))}>Remove</button>
            </li>
          ))}
        </ul>
      )}
      <label className="field">PDF password (if the statement is locked)
        <input name="pdf_password" type="password" autoComplete="off" />
        <span className="muted small">Used once to unlock the file and never stored.</span>
      </label>
      <div className="row">
        <button className="primary" disabled={busy}>{busy ? "Uploading…" : "Create case"}</button>
      </div>
    </form>
  );
}
