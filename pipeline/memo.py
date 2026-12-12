"""Credit memo: structured sections from computed values, plus an optional LLM summary that
is kept only if every number in it matches a computed value and it makes no decision."""
import json
import re

from pipeline import llm

BANNED = re.compile(r"\b(approv\w*|reject\w*|declin\w*|recommend\w*|sanction\w*|religio\w*|caste|gender|"
                    r"male|female|married|unmarried|widow\w*|pregnan\w*)\b", re.I)


def inr(x):
    """Indian digit grouping: 12,34,567.00"""
    if x is None:
        return "—"
    neg, x = x < 0, abs(float(x))
    whole, frac = f"{x:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    while len(head) > 2:
        tail = f"{head[-2:]},{tail}"
        head = head[:-2]
    return f"{'-' if neg else ''}Rs {head + ',' if head else ''}{tail}.{frac}"


def pct(x):
    return "—" if x is None else f"{x * 100:.1f}%"


MONEY_KEYS = {"monthly_income", "monthly_turnover", "emi_total", "bureau_emi_total", "obligations", "proposed_emi", "abb",
              "betting_total", "cash_deposits_30d"}


def _fmt(key, value):
    if value is None or isinstance(value, str):
        return value
    if key in MONEY_KEYS:
        return inr(value)
    if key in ("foir", "cash_share_of_credits", "income_factor"):
        return pct(value)
    return value


def _v(m, k):
    return m.get(k, {}).get("value")


def _income_lines(m):
    by_month = m["monthly_income"].get("detail", {}).get("by_month", {})
    detail = m["monthly_income"].get("detail", {})
    if detail.get("basis") == "itr":
        return [f"Self-employed. Monthly income from the ITR (AY {detail.get('assessment_year') or 'n/a'}): "
                f"{inr(_v(m, 'monthly_income'))}, one-twelfth of total income {inr(detail['annual_total_income'])}",
                f"Bank-statement estimate for comparison: {inr(detail.get('bank_estimate'))}"]
    if _v(m, "income_type") == "self_employed":
        return ([f"Self-employed. Estimated monthly income: {inr(_v(m, 'monthly_income'))} "
                 f"({pct(_v(m, 'income_factor'))} of median monthly business credits, {inr(_v(m, 'monthly_turnover'))})",
                 f"Cash deposits are {pct(_v(m, 'cash_share_of_credits'))} of business credits"] +
                [f"Business credits {k}: {inr(v)}" for k, v in by_month.items()])
    return ([f"Monthly income (median salary credit): {inr(_v(m, 'monthly_income'))}"] +
            [f"{k}: {inr(v)}" for k, v in by_month.items()])


def sections(applicant, m, checks, flags):
    s = [
        ("Applicant", [f"Name: {applicant.get('name')}", f"Declared employer: {applicant.get('employer') or '—'}"]),
        ("Income", _income_lines(m)),
        ("Obligations", [f"EMIs seen in statements: {inr(_v(m, 'emi_total'))}",
                         f"Active EMIs in bureau report: {inr(_v(m, 'bureau_emi_total'))}",
                         f"Obligations used: {inr(_v(m, 'obligations'))}"] +
         [f"{l['narration']}: {inr(l['amount'])}" for l in m["emi_total"].get("detail", {}).get("loans", [])]),
        ("Affordability", [f"Proposed EMI: {inr(_v(m, 'proposed_emi'))}", f"FOIR: {pct(_v(m, 'foir'))}"]),
        ("Banking conduct", [f"Average bank balance: {inr(_v(m, 'abb'))}", f"Bounces: {_v(m, 'bounces')}",
                             f"Betting debits: {inr(_v(m, 'betting_total'))}",
                             f"Cash deposits, last 30 days: {inr(_v(m, 'cash_deposits_30d'))}"]),
        ("Bureau", [f"Score: {_v(m, 'score') or '—'}", f"Enquiries (6 months): {_v(m, 'enquiries_6m')}",
                    f"Max DPD (12 months): {_v(m, 'max_dpd_12m')}"]),
        ("Policy checks", [f"[{c['status'].upper()}] {c['label']}: {c['value']} (limit {c['op']} {c['threshold']})"
                           for c in checks]),
        ("Red flags", [f"[{f['severity'].upper()}] {f['message']}" for f in flags] or ["None found"]),
        ("Open questions for the officer", [f"Ask about: {f['message']}" for f in flags if f["severity"] != "low"]
         or ["None"]),
    ]
    return [{"title": t, "lines": ls} for t, ls in s]


def _allowed_numbers(m, checks):
    nums = set(range(0, 13))
    for v in m.values():
        val = v.get("value")
        if isinstance(val, (int, float)):
            nums.update({val, round(val, 2), round(val)})
        for x in (v.get("detail") or {}).get("by_month", {}).values():
            nums.add(x)
        for l in (v.get("detail") or {}).get("loans", []):
            nums.add(l["amount"])
    if _v(m, "foir") is not None:
        nums.update({round(_v(m, "foir") * 100, 1), round(_v(m, "foir") * 100), round(_v(m, "foir"), 2)})
    for k in ("income_factor", "cash_share_of_credits"):
        if _v(m, k) is not None:
            nums.update({round(_v(m, k) * 100, 1), round(_v(m, k) * 100)})
    for c in checks:
        if isinstance(c["threshold"], (int, float)):
            nums.update({c["threshold"], c["threshold"] * 100})
    return nums


FIELD_NAME = re.compile(r"\b[a-z]+(?:_[a-z0-9]+)+\b")
TIME_SPAN = re.compile(r"\b\d+\s*(?:-\s*)?(?:day|week|month|year)s?\b", re.I)


def verify(text, m, checks):
    """Returns a list of problems; empty means the narrative can be shown."""
    problems = []
    allowed = _allowed_numbers(m, checks)
    text = TIME_SPAN.sub("", FIELD_NAME.sub("", text))  # "30 days" and field names like cash_deposits_30d are not figures
    for hit in re.finditer(r"\d[\d,]*(?:\.\d+)?", text):
        raw = hit.group()
        n = float(raw.replace(",", ""))
        if not any(abs(n - a) <= max(0.5, 0.005 * abs(a)) for a in allowed):
            near = text[max(0, hit.start() - 25):hit.end() + 15].replace("\n", " ")
            problems.append(f"number {raw} does not match any computed value (near: ...{near}...)")
    for w in BANNED.findall(text):
        problems.append(f"forbidden word '{w}'")
    return problems


SYSTEM = ("You write a 3-4 sentence summary of a loan file for an Indian credit officer. Use only the facts "
          "given, and copy numbers exactly. Do not recommend, approve or reject. Do not mention gender, "
          "religion, caste, age or marital status. Refer to the person as 'the applicant'. Use plain words, "
          "never field names with underscores.")


def narrative(m, checks, flags, use_llm=True):
    """Returns (text or None, status, problems, usage)."""
    usage = {"calls": 0, "tokens_in": 0, "tokens_out": 0}
    if not use_llm:
        return None, "not generated", [], usage
    facts = {k: _fmt(k, v.get("value")) for k, v in m.items()}  # the model copies these, so give it the readable form
    facts["policy_checks"] = [{c["label"]: c["status"]} for c in checks]
    facts["red_flags"] = [f["message"] for f in flags if f["severity"] != "low"]
    text, usage = llm.chat(SYSTEM, llm.mask_pii(json.dumps(facts, default=str)))
    if not text:
        return None, "LLM unavailable", [], usage
    problems = verify(text, m, checks)
    return (None, "removed", problems, usage) if problems else (text.strip(), "verified", [], usage)


def build(applicant, m, checks, flags, narrative_text=None, status="not generated", problems=()):
    secs = sections(applicant, m, checks, flags)
    md = "\n\n".join(f"## {s['title']}\n" + "\n".join(f"- {l}" for l in s["lines"]) for s in secs)
    if narrative_text:
        md = f"## Summary\n{narrative_text}\n\n" + md
    return {"sections": secs, "markdown": md, "narrative": narrative_text, "narrative_status": status,
            "narrative_problems": list(problems)}
