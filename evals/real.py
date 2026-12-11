"""Diagnose real (non-synthetic) statements and bureau reports. There is no ground truth here, so it reports
what a human must check: was the table found, how many rows were read, which transaction-looking lines
were skipped, does the running balance add up, and what the pipeline concluded.

python -m evals.real path/to/folder_or_file [--password SECRET] [--json out.json]
Per-file passwords: put them in a `passwords.json` next to the files, e.g. {"hdfc_jan.pdf": "ABCD0101"}.
Keep real files outside the repo (they are personal data) and delete them when you are done.
"""
import argparse
import json
import sys
from pathlib import Path

from parsers.pdf import LockedPDF, classify, open_pdf, tamper_signals, was_ocr
from parsers.statement import parse_statement
from pipeline.graph import run_pipeline


def diagnose(path, password=None):
    out = {"file": path.name}
    try:
        doc = open_pdf(str(path), password)
    except LockedPDF:
        return {**out, "verdict": "LOCKED", "note": "needs a password (--password or passwords.json)"}
    except RuntimeError as e:  # scan, but OCR is not installed
        return {**out, "verdict": "SCANNED", "note": str(e)}
    except Exception as e:  # corrupt or not a PDF
        return {**out, "verdict": "UNREADABLE", "note": str(e)[:120]}
    kind = classify(doc)
    out.update(type=kind, pages=doc.page_count, tamper=tamper_signals(doc), ocr=was_ocr(doc))
    chars = sum(len(p.get_text().strip()) for p in doc)
    if chars < 50 * doc.page_count:
        return {**out, "verdict": "SCANNED", "note": "no readable text even after OCR (blank, photo, or handwriting)"}
    if kind != "bank_statement":
        return {**out, "verdict": "SKIPPED", "note": f"classified as {kind}; only bank statements are checked here"}
    s = parse_statement(doc)
    n = len(s["rows"])
    out.update(bank=s["bank"], holder=s["holder"], period=s["period"], rows=n,
               skipped=len(s["skipped"]), skipped_samples=s["skipped"][:5], balance_errors=len(s["balance_errors"]))
    if n == 0:
        # first lines of page 1 help to see which header it could not recognise
        out["head"] = [l.strip() for l in doc[0].get_text().splitlines() if l.strip()][:25]
        return {**out, "verdict": "FAIL", "note": "no table found: header not recognised"}
    bad = out["skipped"] + out["balance_errors"]
    out["verdict"] = "OK" if bad == 0 else "CHECK"
    out["note"] = "" if bad == 0 else "rows skipped or balance does not add up; compare against the PDF by eye"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target")
    ap.add_argument("--password")
    ap.add_argument("--json")
    ap.add_argument("--pipeline", action="store_true", help="also run the full pipeline and show the headline numbers")
    a = ap.parse_args()
    t = Path(a.target).expanduser()
    if not t.exists():
        sys.exit(f"no such file or folder: {t}\nCreate it and copy the statements in, e.g. mkdir -p ~/real-statements")
    files = sorted(t.glob("*.pdf")) if t.is_dir() else [t]
    pw = json.loads((t / "passwords.json").read_text()) if t.is_dir() and (t / "passwords.json").exists() else {}
    if not files:
        sys.exit("no PDFs found")
    results = []
    for f in files:
        r = diagnose(f, pw.get(f.name, a.password))
        if a.pipeline and r["verdict"] in ("OK", "CHECK"):
            state, _ = run_pipeline([{"doc_id": 1, "path": str(f), "password": pw.get(f.name, a.password)}],
                                    {"name": r["holder"] or "", "employer": "", "proposed_emi": 0}, use_llm=False)
            m = state["metrics"]
            r["pipeline"] = {k: m[k]["value"] for k in ("monthly_income", "obligations", "abb", "bounces")}
            r["flags"] = [fl["code"] for fl in state["flags"]]
        results.append(r)
        print(f"{r['verdict']:<10} {r['file']}{'  [OCR]' if r.get('ocr') else ''}  " + (f"rows={r.get('rows')} skipped={r.get('skipped')} "
              f"balance_errors={r.get('balance_errors')}" if "rows" in r else r.get("note", "")))
        for x in r.get("skipped_samples", []):
            print(f"           skipped p.{x['page']}: {x['text']}")
        if r.get("head"):
            print("           page 1 begins:", " | ".join(r["head"][:12]))
        if "pipeline" in r:
            print("          ", r["pipeline"], r["flags"])
    counts = {v: sum(1 for r in results if r["verdict"] == v) for v in sorted({r["verdict"] for r in results})}
    print("\nsummary:", counts)
    if a.json:
        Path(a.json).write_text(json.dumps(results, indent=2, default=str))


if __name__ == "__main__":
    main()
