"""Run the pipeline on synthetic cases and score it against the known true values.

python -m evals.run [--n 20] [--seed 7] [--llm] [--scan]
--scan turns every PDF into an image-only JPEG scan first, so OCR runs; the tamper flag is not scored then,
because a scan has no producer or dates to check. Exits 1 if accuracy falls below the thresholds, so CI fails on regressions.
"""
import argparse
import json
import fitz
import shutil
import sys
import tempfile
import time
from pathlib import Path

from evals.synthetic import generate
from pipeline.graph import run_pipeline

FIELDS = {  # metric -> (truth key, tolerance)
    "monthly_income": ("monthly_income", 1),
    "emi_total": ("emi_total", 1),
    "foir": ("foir", 0.001),
    "bounces": ("bounces", 0),
    "abb": ("abb", 1),
    "score": ("score", 0),
    "max_dpd_12m": ("max_dpd", 0),
}
FLAGS = {"name_mismatch": "name_mismatch", "betting": "betting", "cash_spike": "cash_spike",
         "pdf_tamper": "tampered", "bounces": "bounce",
         "income_estimated": "self_employed", "uneven_turnover": "lumpy", "cash_heavy": "cash_heavy",
         "new_loans": "lender_credit"}
MIN_FIELD_ACC, MIN_FLAG_RECALL, MIN_FLAG_PRECISION = 0.95, 0.9, 0.9


def to_scan(src, dst, password=None):
    """Image-only copy of a PDF, as a scanner or phone camera makes it (JPEG pages, no text, no metadata)."""
    pdf = fitz.open(src)
    if pdf.needs_pass:
        pdf.authenticate(password)
    scan = fitz.open()
    for p in pdf:
        page = scan.new_page(width=p.rect.width, height=p.rect.height)
        page.insert_image(page.rect, stream=p.get_pixmap(dpi=200).tobytes("jpg", jpg_quality=80))
    scan.save(dst, deflate=True)
    return str(dst)


def evaluate(n=20, seed=7, use_llm=False, scan=False, self_employed=0.0):
    """Generate n synthetic cases, run the pipeline on each, and score it. Returns the report dict."""
    out = Path(tempfile.mkdtemp(prefix="evals-"))
    ids = generate(n, seed, out, self_employed)
    field_hits = {f: 0 for f in FIELDS}
    flag_counts = {f: {"tp": 0, "fp": 0, "fn": 0} for f in FLAGS}
    misses, ms, tokens, step_ms = [], [], 0, {}
    for cid in ids:
        t = json.loads((out / cid / "truth.json").read_text())
        docs = [{"doc_id": 1, "path": str(out / cid / "statement.pdf"), "password": t["password"]},
                {"doc_id": 2, "path": str(out / cid / "bureau.pdf")}]
        if scan:  # the scans are unlocked, so no password
            docs = [{"doc_id": d["doc_id"], "path": to_scan(d["path"], out / cid / f"scan{d['doc_id']}.pdf", d.get("password"))}
                    for d in docs]
        # half the cases declare their income type; the rest make the pipeline work it out from the statement
        applicant = {"name": t["name"], "employer": t["employer"], "proposed_emi": t["proposed_emi"],
                     "income_type": t["income_type"] if int(cid[-3:]) % 2 == 0 else None}
        start = time.perf_counter()
        state, steps = run_pipeline(docs, applicant, use_llm=use_llm)
        ms.append((time.perf_counter() - start) * 1000)
        tokens += sum(s["tokens_in"] + s["tokens_out"] for s in steps)
        for st in steps:
            step_ms.setdefault(st["step"], []).append(st["ms"])
        m = state["metrics"]
        for f, (key, tol) in FIELDS.items():
            got, want = m[f]["value"], t[key]
            if got is not None and abs(got - want) <= tol:
                field_hits[f] += 1
            else:
                misses.append({"case": cid, "field": f, "got": got, "want": want})
        found = {fl["code"] for fl in state["flags"]}
        for code, truth_key in FLAGS.items():
            if scan and code == "pdf_tamper":
                continue
            actual, pred = t["flags"][truth_key], code in found
            if actual or pred:
                flag_counts[code]["tp" if actual and pred else "fp" if pred else "fn"] += 1

    shutil.rmtree(out, ignore_errors=True)
    n = len(ids)
    report = {
        "cases": n, "llm": use_llm, "scan": scan, "self_employed_share": self_employed,
        "field_accuracy": {f: round(h / n, 3) for f, h in field_hits.items()},
        "flags": {c: {"recall": round(v["tp"] / (v["tp"] + v["fn"]), 3) if v["tp"] + v["fn"] else None,
                      "precision": round(v["tp"] / (v["tp"] + v["fp"]), 3) if v["tp"] + v["fp"] else None}
                  for c, v in flag_counts.items()},
        "avg_ms_per_case": round(sum(ms) / n),
        "avg_ms_per_step": {k: round(sum(v) / len(v)) for k, v in step_ms.items()},
        "llm_tokens": tokens,
        "misses": misses[:30],
        "thresholds": {"field_accuracy": MIN_FIELD_ACC, "flag_recall": MIN_FLAG_RECALL, "flag_precision": MIN_FLAG_PRECISION},
    }
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--llm", action="store_true", help="use the local LLM (default: rules only)")
    ap.add_argument("--self-employed", type=float, default=0.0, help="share of self-employed cases, 0 to 1")
    ap.add_argument("--scan", action="store_true", help="scan every PDF to an image first, so OCR runs")
    ap.add_argument("--report", default="evals/report.json")
    a = ap.parse_args()
    report = evaluate(a.n, a.seed, a.llm, a.scan, a.self_employed)
    misses = report["misses"]
    Path(a.report).write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "misses"}, indent=2))
    if misses:
        print(f"{len(misses)} field misses, first few:", misses[:5])

    failed = [f for f, acc in report["field_accuracy"].items() if acc < MIN_FIELD_ACC]
    failed += [f"{c} recall" for c, v in report["flags"].items() if v["recall"] is not None and v["recall"] < MIN_FLAG_RECALL]
    failed += [f"{c} precision" for c, v in report["flags"].items()
               if v["precision"] is not None and v["precision"] < MIN_FLAG_PRECISION]
    if failed:
        print("BELOW THRESHOLD:", ", ".join(failed))
        sys.exit(1)
    print("evals passed")


if __name__ == "__main__":
    main()
