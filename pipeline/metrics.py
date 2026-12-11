"""Underwriting numbers, computed in Python only. Every value carries source refs (doc_id, page)."""
import re
import statistics
from collections import defaultdict
from datetime import timedelta

from parsers.statement import to_date


def _f(x):
    return float(x or 0)


def _refs(rows, limit=12):
    seen = []
    for r in rows:
        ref = {"doc_id": r["doc_id"], "page": r["page"]}
        if ref not in seen:
            seen.append(ref)
    return seen[:limit]


def name_tokens(name):
    # OCR reads a capital I as a lowercase l (and back), so the two count as one letter here
    return set(re.findall(r"[A-Z]+", (name or "").upper().replace("I", "L")))


def names_match(a, b):
    ta, tb = name_tokens(a), name_tokens(b)
    return not ta or not tb or ta <= tb or tb <= ta


def _month(d):
    return to_date(d).strftime("%Y-%m")


def _abb(rows, opening, start, end):
    """Average of end-of-day balances for every calendar day in the period."""
    if not rows or start is None or end is None:
        return None
    by_day = {}
    for r in rows:
        by_day[to_date(r["date"])] = _f(r["balance"])
    day, end, bal, total, n = to_date(start), to_date(end), _f(opening), 0.0, 0
    while day <= end:
        bal = by_day.get(day, bal)
        total += bal
        n += 1
        day += timedelta(days=1)
    return round(total / n, 2) if n else None


def compute(rows, statements, bureau, applicant, overrides=None):
    """rows: categorised transactions with doc_id. statements: {doc_id: parse meta}. Returns (metrics, flags)."""
    overrides = overrides or {}
    m, flags = {}, []

    def flag(code, severity, message, refs=()):
        flags.append({"code": code, "severity": severity, "message": message, "refs": list(refs)})

    salary = [r for r in rows if r["category"] == "salary"]
    by_month = defaultdict(float)
    for r in salary:
        by_month[_month(r["date"])] += _f(r["credit"])
    income = statistics.median(by_month.values()) if by_month else None
    m["monthly_income"] = {"value": income, "refs": _refs(salary), "detail": {"by_month": dict(sorted(by_month.items()))}}

    # Recurring EMIs: same narration (long reference numbers removed) in 2+ different months.
    groups = defaultdict(list)
    for r in rows:
        if r["category"] == "emi":
            groups[re.sub(r"\d{6,}", "", r["narration"].upper()).strip()].append(r)
    loans = []
    for key, rs in groups.items():
        if len({_month(r["date"]) for r in rs}) >= 2:
            loans.append({"narration": key, "amount": statistics.median(_f(r["debit"]) for r in rs),
                          "refs": _refs(rs, 3)})
    emi_rows = [r for rs in groups.values() for r in rs]
    m["emi_total"] = {"value": sum(l["amount"] for l in loans), "refs": _refs(emi_rows), "detail": {"loans": loans}}

    active = [a for a in bureau.get("accounts", []) if a["status"].lower() == "active"]
    bureau_refs = [{"doc_id": bureau["doc_id"], "page": a["page"]} for a in active] if bureau.get("doc_id") else []
    m["bureau_emi_total"] = {"value": sum(a["emi"] for a in active) if bureau else None, "refs": bureau_refs[:12]}
    m["obligations"] = {"value": max(m["emi_total"]["value"], m["bureau_emi_total"]["value"] or 0),
                        "refs": m["emi_total"]["refs"] + bureau_refs[:6],
                        "detail": {"rule": "higher of statement EMIs and bureau active EMIs"}}
    m["proposed_emi"] = {"value": _f(applicant.get("proposed_emi")), "refs": []}

    for field in ("monthly_income", "obligations", "proposed_emi"):
        if field in overrides:
            m[field]["overridden"] = {"original": m[field]["value"], **overrides[field]}
            m[field]["value"] = float(overrides[field]["value"])

    inc = m["monthly_income"]["value"]
    m["foir"] = {"value": round((m["obligations"]["value"] + m["proposed_emi"]["value"]) / inc, 4) if inc else None,
                 "refs": [], "detail": {"formula": "(obligations + proposed EMI) / monthly income"}}

    abb, abb_refs = 0.0, []
    for doc_id, s in statements.items():
        doc_rows = [r for r in rows if r["doc_id"] == doc_id]
        a = _abb(doc_rows, s.get("opening_balance"), *(s.get("period") or [None, None]))
        if a is not None:
            abb += a
            abb_refs.append({"doc_id": doc_id, "page": 1})
    m["abb"] = {"value": round(abb, 2) if abb_refs else None, "refs": abb_refs,
                "detail": {"rule": "average end-of-day balance over the statement period, summed across accounts"}}

    bounces = [r for r in rows if r["category"] == "bounce"]
    m["bounces"] = {"value": len(bounces), "refs": _refs(bounces)}
    bets = [r for r in rows if r["category"] == "betting"]
    m["betting_total"] = {"value": round(sum(_f(r["debit"]) for r in bets), 2), "refs": _refs(bets)}

    last = max((to_date(r["date"]) for r in rows), default=None)
    cash = [r for r in rows if r["category"] == "cash_deposit" and last and to_date(r["date"]) > last - timedelta(days=30)]
    m["cash_deposits_30d"] = {"value": round(sum(_f(r["credit"]) for r in cash), 2), "refs": _refs(cash)}

    m["score"] = {"value": bureau.get("score"), "refs": bureau_refs[:1] or ([{"doc_id": bureau["doc_id"], "page": 1}] if bureau.get("doc_id") else [])}
    m["enquiries_6m"] = {"value": bureau.get("enquiries_6m"), "refs": m["score"]["refs"]}
    m["max_dpd_12m"] = {"value": max((a["dpd"] for a in bureau.get("accounts", [])), default=0) if bureau else None,
                        "refs": bureau_refs[:6]}

    # Red flags. Severity only orders the officer's attention; nothing here decides the case.
    name = applicant.get("name")
    for doc_id, s in statements.items():
        if s.get("holder") and not names_match(name, s["holder"]):
            flag("name_mismatch", "high", f"Statement holder '{s['holder']}' does not match applicant '{name}'",
                 [{"doc_id": doc_id, "page": 1}])
        for t in s.get("tamper", []):
            flag("pdf_tamper", "high", f"Statement PDF {t}", [{"doc_id": doc_id, "page": 1}])
        if s.get("ocr"):
            flag("ocr_read", "low", "Statement is a scan read by OCR; check key figures against the page image",
                 [{"doc_id": doc_id, "page": 1}])
        if s.get("skipped"):
            flag("unparsed_lines", "medium", f"{len(s['skipped'])} lines look like transactions but could not be read; "
                 "income and obligations may be understated",
                 [{"doc_id": doc_id, "page": x["page"]} for x in s["skipped"][:6]])
        if s.get("balance_errors"):
            e = s["balance_errors"]
            flag("balance_mismatch", "high", f"{len(e)} rows where the running balance does not add up",
                 [{"doc_id": doc_id, "page": x["page"]} for x in e[:6]])
    if bureau.get("name") and not names_match(name, bureau["name"]):
        flag("name_mismatch", "high", f"Bureau name '{bureau['name']}' does not match applicant '{name}'", m["score"]["refs"])
    employer = (applicant.get("employer") or "").upper().split()
    if salary and employer and not any(employer[0] in r["narration"].upper() for r in salary):
        flag("employer_mismatch", "medium", f"Salary credits do not mention declared employer '{applicant['employer']}'",
             _refs(salary, 3))
    if not salary:
        flag("no_salary", "high", "No salary credits found")
    else:
        months = set()
        for doc_id, s in statements.items():
            if s.get("period") and s["period"][0]:
                d, end = to_date(s["period"][0]).replace(day=1), to_date(s["period"][1])
                while d <= end:
                    months.add(d.strftime("%Y-%m"))
                    d = (d + timedelta(days=32)).replace(day=1)
        missing = sorted(months - set(by_month))
        if missing:
            flag("salary_gap", "medium", f"No salary credit in {', '.join(missing)}")
    if bounces:
        flag("bounces", "high", f"{len(bounces)} bounce or return charge(s)", _refs(bounces))
    if bets:
        flag("betting", "medium", f"Real-money gaming or betting debits of Rs {m['betting_total']['value']:,.2f}", _refs(bets))
    disb = [r for r in rows if r["category"] == "loan_disbursal"]
    if disb:
        flag("new_loans", "medium", f"{len(disb)} credit(s) from digital lenders", _refs(disb))
    if inc and m["cash_deposits_30d"]["value"] >= 0.5 * inc:
        flag("cash_spike", "medium", "Cash deposits in the last 30 days are at least half a month's income", _refs(cash))
    unknown = [r for r in rows if r["category"] == "unknown"]
    if unknown:
        flag("uncategorised", "low", f"{len(unknown)} transaction(s) could not be categorised", _refs(unknown, 3))
    return m, flags
