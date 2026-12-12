"""Income documents: salary slips, income-tax returns (ITR) and GST returns.

Fields are found by their labels ("Net Pay", "Total Income", "Taxable value"), with the common variants of each, so
the exact layout matters less than for statements.
shortcut: tested on synthetic documents only; check against consented, masked ITR-V, GSTR-3B and payslip PDFs
from real lenders before relying on it.
"""
import re

from parsers.statement import parse_amount

AMT = r"(?:Rs\.?|INR|₹)?\s*([\d,]+(?:\.\d{1,2})?)"
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
MONTH = rf"({'|'.join(MONTHS)})[A-Z]*[\s\-']*(\d{{4}}|\d{{2}})\b"


def _text(doc):
    return "\n".join(p.get_text() for p in doc)


def _amount(text, *labels):
    for label in labels:
        m = re.search(rf"{label}\s*[:\-]?\s*{AMT}", text, re.I)
        if m:
            return parse_amount(m.group(1))
    return None


def _label(text, *labels):
    for label in labels:
        m = re.search(rf"{label}\s*:\s*(.+)", text, re.I)
        if m:
            return m.group(1).strip()
    return None


def month_key(s):
    """'Oct 2026', 'October 2026', 'OCT-26' -> '2026-10'; None if no month is found."""
    m = re.search(MONTH, (s or "").upper())
    if not m:
        return None
    year = int(m.group(2))
    return f"{year + 2000 if year < 100 else year}-{MONTHS.index(m.group(1)) + 1:02d}"


def parse_salary_slip(doc):
    t = _text(doc)
    return {
        "employee": _label(t, "Employee Name", "Name of Employee", "Name"),
        "employer": _label(t, "Employer", "Company Name", "Company"),
        "month": next((month_key(line) for line in t.splitlines()
                       if re.search(r"MONTH|PERIOD|SLIP FOR", line, re.I) and month_key(line)), None),
        "gross_pay": _amount(t, "Gross Earnings", "Gross Pay", "Gross Salary", "Total Earnings"),
        "net_pay": _amount(t, "Net Pay", "Net Salary", "Take Home Pay", "Net Amount Payable"),
    }


def parse_itr(doc):
    t = _text(doc)
    form = re.search(r"\bITR\s*-?\s*(\d)\b", t, re.I)
    ay = re.search(r"Assessment Year\s*:?\s*(\d{4})\s*-\s*(\d{2,4})", t, re.I)
    return {
        "name": _label(t, "Name of the Assessee", "Assessee Name", "Name"),
        "form": f"ITR-{form.group(1)}" if form else None,
        "assessment_year": f"{ay.group(1)}-{ay.group(2)[-2:]}" if ay else None,
        "gross_total_income": _amount(t, "Gross Total Income"),
        "total_income": _amount(t, r"(?<!Gross )Total Income"),  # "Gross Total Income" is a different line
        "turnover": _amount(t, "Gross Turnover", "Gross Receipts", "Turnover"),
    }


def parse_gst(doc):
    """One GSTR-3B (a 'Tax period' and a 'Total taxable value') or a summary table with one month per line."""
    t = _text(doc)
    gstin = re.search(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b", t)
    months = {}
    for line in t.splitlines():
        m, a = re.search(MONTH, line.upper()), re.search(rf"{AMT}\s*$", line.strip())
        if m and a and "PERIOD" not in line.upper():
            months[month_key(line)] = parse_amount(a.group(1))
    if not months:
        single = month_key(_label(t, "Tax Period", "Return Period", "Period") or "")
        value = _amount(t, "Total Taxable Value", "Taxable Outward Supplies", "Taxable Value")
        if single and value is not None:
            months[single] = value
    return {"gstin": gstin.group(0) if gstin else None, "legal_name": _label(t, "Legal Name", "Trade Name"),
            "taxable_by_month": dict(sorted(months.items()))}
