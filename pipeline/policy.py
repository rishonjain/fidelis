"""Lender credit policy: hard rules are Python checks; the policy text is only quoted (RAG)."""

DEFAULT_RULES = {
    "max_foir": 0.5,
    "min_score": 700,
    "max_dpd_12m": 29,
    "max_enquiries_6m": 4,
    "min_monthly_income": 20000,
    "max_bounces": 0,
    "se_income_factor": 0.30,  # self-employed: share of median monthly business credits counted as income
    "se_max_foir": 0.45,       # self-employed: stricter FOIR limit, as income is an estimate
}

CHECKS = [
    ("max_foir", "foir", "FOIR", "le"),
    ("min_score", "score", "Bureau score", "ge"),
    ("max_dpd_12m", "max_dpd_12m", "Max days past due (12 months)", "le"),
    ("max_enquiries_6m", "enquiries_6m", "Bureau enquiries (6 months)", "le"),
    ("min_monthly_income", "monthly_income", "Monthly income", "ge"),
    ("max_bounces", "bounces", "Bounces", "le"),
]


def check(metrics, rules, retrieve=None):
    """Returns a list of checks with status pass / fail / review. retrieve(query) -> policy quote or None."""
    out = []
    for rule, metric, label, op in CHECKS:
        if rule not in rules:
            continue
        value, limit = metrics.get(metric, {}).get("value"), rules[rule]
        if rule == "max_foir" and metrics.get("income_type", {}).get("value") == "self_employed":
            limit, label = rules.get("se_max_foir", DEFAULT_RULES["se_max_foir"]), "FOIR (self-employed)"
        if value is None:
            status = "review"
        else:
            status = "pass" if (value <= limit if op == "le" else value >= limit) else "fail"
        out.append({"rule": rule, "label": label, "value": value, "threshold": limit,
                    "op": "≤" if op == "le" else "≥", "status": status,
                    "quote": retrieve(label) if retrieve else None})
    return out


def chunk(text, size=600):
    """Split policy text on blank lines, merging small paragraphs up to ~size characters."""
    parts, cur = [], ""
    for para in [p.strip() for p in text.split("\n\n") if p.strip()]:
        if cur and len(cur) + len(para) > size:
            parts.append(cur)
            cur = para
        else:
            cur = f"{cur}\n\n{para}".strip()
    return parts + ([cur] if cur else [])
