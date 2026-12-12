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


SE_FACTOR = 0.30  # default share of business credits counted as income; the lender sets it (policy se_income_factor)
NOT_INCOME = {"loan_disbursal", "refund", "own_transfer"}  # credits that are not business turnover


def _statement_months(statements):
    months = []
    for s in statements.values():
        if s.get("period") and s["period"][0]:
            d, end = to_date(s["period"][0]).replace(day=1), to_date(s["period"][1])
            while d <= end:
                months.append(d.strftime("%Y-%m"))
                d = (d + timedelta(days=32)).replace(day=1)
    return sorted(set(months))


def compute(rows, statements, bureau, applicant, overrides=None, rules=None, income_docs=None):
    """rows: categorised transactions with doc_id. statements: {doc_id: parse meta}.
    income_docs: parsed salary slips, ITRs and GST returns. Returns (metrics, flags)."""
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

    # Income type: declared by the officer or applicant, otherwise read from the statement. Salaried income is the
    # median salary credit. Self-employed income is a share of the median monthly business credits (banking turnover),
    # because there is no salary line to read; it is an estimate and is flagged for ITR or GST confirmation.
    declared = (applicant.get("income_type") or "").lower().replace("-", "_")
    income_type = declared if declared in ("salaried", "self_employed") else ("salaried" if len(by_month) >= 3 else "self_employed")
    m["income_type"] = {"value": income_type, "refs": [], "detail": {"declared": declared in ("salaried", "self_employed")}}
    turnover_rows, turnover, turnover_by_month, factor = [], {}, {}, None
    if income_type == "self_employed":
        factor = float((rules or {}).get("se_income_factor", SE_FACTOR))
        turnover_rows = [r for r in rows if _f(r["credit"]) > 0 and r["category"] not in NOT_INCOME]
        for r in turnover_rows:
            turnover_by_month[_month(r["date"])] = turnover_by_month.get(_month(r["date"]), 0.0) + _f(r["credit"])
        span = _statement_months(statements) or sorted(turnover_by_month)
        turnover = {mo: round(turnover_by_month.get(mo, 0.0), 2) for mo in span}  # a month with no credits counts as zero
        median_turnover = statistics.median(turnover.values()) if turnover else None
        m["monthly_turnover"] = {"value": median_turnover, "refs": _refs(turnover_rows),
                                 "detail": {"by_month": turnover, "excluded": sorted(NOT_INCOME)}}
        m["income_factor"] = {"value": factor, "refs": []}
        m["monthly_income"] = {"value": round(median_turnover * factor, 2) if median_turnover is not None else None,
                               "refs": _refs(turnover_rows),
                               "detail": {"basis": "business_turnover", "by_month": turnover,
                                          "rule": "median monthly business credits x income factor"}}
        cash_in = sum(_f(r["credit"]) for r in turnover_rows if r["category"] == "cash_deposit")
        total_in = sum(_f(r["credit"]) for r in turnover_rows)
        m["cash_share_of_credits"] = {"value": round(cash_in / total_in, 4) if total_in else 0.0,
                                      "refs": _refs([r for r in turnover_rows if r["category"] == "cash_deposit"])}

    # Income documents. An ITR replaces the self-employed estimate (declared income beats a factor); slips and GST
    # returns only cross-check the bank statement, since the statement is harder to fake than a PDF the applicant made.
    docs = income_docs or []
    first_page = lambda d: [{"doc_id": d["doc_id"], "page": 1}]
    doc_gaps = []  # (message, refs) where a document and the statement disagree
    itr = next((d for d in docs if d["doc_type"] == "itr" and d.get("total_income")), None)
    if income_type == "self_employed" and itr:
        m["monthly_income"] = {"value": round(itr["total_income"] / 12, 2), "refs": first_page(itr),
                               "detail": {"basis": "itr", "assessment_year": itr.get("assessment_year"),
                                          "annual_total_income": itr["total_income"],
                                          "bank_estimate": m["monthly_income"]["value"]}}
        bank_year = (m["monthly_turnover"]["value"] or 0) * 12
        if itr.get("turnover") and bank_year and abs(itr["turnover"] - bank_year) > 0.3 * bank_year:
            doc_gaps.append((f"ITR turnover {itr['turnover']:,.0f} vs about {bank_year:,.0f} a year in business credits",
                             first_page(itr)))
    for d in docs:
        if d["doc_type"] == "gst_return" and d.get("taxable_by_month") and turnover:
            gst_month, bank_month = statistics.median(d["taxable_by_month"].values()), m["monthly_turnover"]["value"]
            if bank_month and abs(gst_month - bank_month) > 0.3 * bank_month:
                doc_gaps.append((f"GST taxable value {gst_month:,.0f} a month vs {bank_month:,.0f} in business credits",
                                 first_page(d)))
        if d["doc_type"] == "salary_slip" and d.get("net_pay") and income and abs(d["net_pay"] - income) > 0.1 * income:
            doc_gaps.append((f"Salary slip net pay {d['net_pay']:,.0f} vs {income:,.0f} median salary credit", first_page(d)))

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
        if s.get("balance_repaired"):
            e = s["balance_repaired"]
            flag("balance_repaired", "medium", f"{len(e)} balance figure(s) misread by OCR were corrected from the running "
                 "balance; check them against the page image", [{"doc_id": doc_id, "page": x["page"]} for x in e[:6]])
        if s.get("balance_errors"):
            e = s["balance_errors"]
            flag("balance_mismatch", "high", f"{len(e)} rows where the running balance does not add up",
                 [{"doc_id": doc_id, "page": x["page"]} for x in e[:6]])
    if bureau.get("name") and not names_match(name, bureau["name"]):
        flag("name_mismatch", "high", f"Bureau name '{bureau['name']}' does not match applicant '{name}'", m["score"]["refs"])
    employer = (applicant.get("employer") or "").upper().split()
    if income_type == "salaried" and salary and employer and not any(employer[0] in r["narration"].upper() for r in salary):
        flag("employer_mismatch", "medium", f"Salary credits do not mention declared employer '{applicant['employer']}'",
             _refs(salary, 3))
    for message, refs in doc_gaps:
        flag("income_docs_mismatch", "medium", f"Income document and bank statement disagree: {message}", refs)
    if income_type == "self_employed" and m["monthly_income"]["detail"].get("basis") != "itr":  # an ITR is not an estimate
        pct_f = round(factor * 100)
        flag("income_estimated", "medium",
             f"Self-employed: monthly income is estimated at {pct_f}% of median monthly business credits; "
             "confirm with ITR or GST returns", m["monthly_income"]["refs"][:3])
    if income_type == "self_employed":
        if not m["income_type"]["detail"]["declared"]:
            flag("income_type_inferred", "low", "No salary credits found, so the applicant was treated as self-employed")
        vals = list(turnover.values())
        if vals and statistics.median(vals) and min(vals) < 0.4 * statistics.median(vals):
            flag("uneven_turnover", "medium", "Business credits swing a lot between months; check seasonality or a gap in trading",
                 m["monthly_turnover"]["refs"][:3])
        if m["cash_share_of_credits"]["value"] > 0.4:
            flag("cash_heavy", "medium", "Over 40% of business credits are cash deposits, which are hard to verify",
                 m["cash_share_of_credits"]["refs"][:3])
    elif not salary:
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
    if income_type != "self_employed" and inc and m["cash_deposits_30d"]["value"] >= 0.5 * inc:
        flag("cash_spike", "medium", "Cash deposits in the last 30 days are at least half a month's income", _refs(cash))
    unknown = [r for r in rows if r["category"] == "unknown"]
    if unknown:
        flag("uncategorised", "low", f"{len(unknown)} transaction(s) could not be categorised", _refs(unknown, 3))
    return m, flags
