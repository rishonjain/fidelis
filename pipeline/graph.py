"""LangGraph pipeline: classify -> parse -> categorise -> metrics -> policy -> memo."""
import os
import time
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from parsers.bureau import parse_bureau
from parsers.pdf import classify, open_pdf, tamper_signals, was_ocr
from parsers.statement import parse_statement
from parsers.income_docs import parse_gst, parse_itr, parse_salary_slip
from pipeline import memo, metrics, policy, tracing
from pipeline.categorise import categorise


class State(TypedDict, total=False):
    documents: list
    applicant: dict
    rules: dict
    overrides: dict
    statements: dict
    bureau: dict
    income_docs: list
    rows: list
    metrics: dict
    flags: list
    checks: list
    memo: dict


INCOME_PARSERS = {"salary_slip": parse_salary_slip, "itr": parse_itr, "gst_return": parse_gst}
ZERO = {"calls": 0, "tokens_in": 0, "tokens_out": 0}


def build_graph(use_llm, retrieve, steps):
    def timed(name, fn):
        def node(state):
            t = time.perf_counter()
            try:
                update, usage = fn(state)
            except Exception as e:
                steps.append({"step": name, "ms": int((time.perf_counter() - t) * 1000), **ZERO, "ok": False,
                              "error": f"{type(e).__name__}: {e}"})
                raise
            steps.append({"step": name, "ms": int((time.perf_counter() - t) * 1000),
                          "tokens_in": usage["tokens_in"], "tokens_out": usage["tokens_out"],
                          "calls": usage["calls"], "ok": True, "error": None, "llm_error": usage.get("error")})
            return update
        return node

    opened = {}  # path -> open PDF, so a scan is OCR'd once per run, not once per step

    def pdf_of(d):
        if d["path"] not in opened:
            opened[d["path"]] = open_pdf(d["path"], d.get("password"))
        return opened[d["path"]]

    def classify_docs(s):
        docs = []
        for d in s["documents"]:
            pdf = pdf_of(d)
            docs.append({**d, "doc_type": classify(pdf), "pages": pdf.page_count, "tamper": tamper_signals(pdf), "ocr": was_ocr(pdf)})
        return {"documents": docs}, ZERO

    def parse_docs(s):
        statements, rows, bureau, income_docs = {}, [], {}, []
        for d in s["documents"]:
            pdf = pdf_of(d)
            if d["doc_type"] == "bank_statement":
                p = parse_statement(pdf)
                for r in p.pop("rows"):
                    rows.append({**r, "doc_id": d["doc_id"]})
                statements[d["doc_id"]] = {**p, "tamper": d["tamper"], "ocr": d.get("ocr", False)}
            elif d["doc_type"] == "bureau_report" and not bureau:
                bureau = {**parse_bureau(pdf), "doc_id": d["doc_id"]}
            elif d["doc_type"] in INCOME_PARSERS:
                income_docs.append({**INCOME_PARSERS[d["doc_type"]](pdf), "doc_type": d["doc_type"], "doc_id": d["doc_id"]})
        return {"statements": statements, "rows": rows, "bureau": bureau, "income_docs": income_docs}, ZERO

    def categorise_rows(s):
        usage = categorise(s["rows"], s["applicant"].get("employer"), use_llm=use_llm)
        return {"rows": s["rows"]}, usage

    def compute_metrics(s):
        m, flags = metrics.compute(s["rows"], s["statements"], s["bureau"], s["applicant"], s.get("overrides"), s["rules"],
                                   s.get("income_docs"))
        return {"metrics": m, "flags": flags}, ZERO

    def check_policy(s):
        return {"checks": policy.check(s["metrics"], s["rules"], retrieve)}, ZERO

    def write_memo(s):
        text, status, problems, usage = memo.narrative(s["metrics"], s["checks"], s["flags"], use_llm)
        return {"memo": memo.build(s["applicant"], s["metrics"], s["checks"], s["flags"], text, status, problems)}, usage

    g = StateGraph(State)
    # Node names must differ from state keys.
    names = [(fn.__name__, fn) for fn in (classify_docs, parse_docs, categorise_rows, compute_metrics,
                                          check_policy, write_memo)]
    for name, fn in names:
        g.add_node(name, timed(name, fn))
    g.add_edge(START, names[0][0])
    for (a, _), (b, _) in zip(names, names[1:]):
        g.add_edge(a, b)
    g.add_edge(names[-1][0], END)
    return g.compile()


def run_pipeline(documents, applicant, rules=None, overrides=None, use_llm=True, retrieve=None):
    """documents: [{doc_id, path, password?}]. Returns (final state, steps)."""
    steps, started, state = [], tracing.now(), {}
    try:
        state = build_graph(use_llm, retrieve, steps).invoke({
            "documents": documents, "applicant": applicant, "rules": rules or policy.DEFAULT_RULES,
            "overrides": overrides or {},
        })
        return state, steps
    finally:
        tracing.send("analyze", started, steps, {
            "llm": use_llm, "documents": [d.get("doc_type") for d in state.get("documents", [])],
            "income_type": state.get("metrics", {}).get("income_type", {}).get("value"),
            "flags": [f["code"] for f in state.get("flags", [])], "ok": all(x["ok"] for x in steps) and bool(state)},
            os.getenv("LLM_MODEL"))


def analyse(rows, statements, bureau, applicant, rules, overrides=None, retrieve=None, old_memo=None, income_docs=None):
    """Recompute numbers, checks and memo from stored data after an officer edit. No LLM call:
    the previous summary is kept only if it still matches the new numbers."""
    m, flags = metrics.compute(rows, statements, bureau, applicant, overrides, rules, income_docs)
    checks = policy.check(m, rules, retrieve)
    text, status, problems = None, "not generated", []
    if old_memo and old_memo.get("narrative"):
        problems = memo.verify(old_memo["narrative"], m, checks)
        text, status = (None, "removed after edit") if problems else (old_memo["narrative"], "verified")
    return {"metrics": m, "flags": flags, "checks": checks,
            "memo": memo.build(applicant, m, checks, flags, text, status, problems)}
