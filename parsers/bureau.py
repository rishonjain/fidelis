"""Bureau report parser.

shortcut: reads the synthetic CIBIL-style layout only; add a parser per bureau once
real (consented, masked) CIBIL, Experian, CRIF and Equifax samples are available.
"""
import re

from parsers.statement import parse_amount

ACCOUNT = re.compile(r"^(.+?)\s*\|\s*(.+?)\s*\|\s*(\w+)\s*\|\s*EMI\s*([\d,]+\.\d{2})\s*\|\s*Max DPD 12m\s*(\d+)", re.I)


def _join(text):
    """OCR often breaks a table row before each '|'; put those pieces back on one line."""
    return re.sub(r"\s*\n\s*(?=\|)", " ", text)


def parse_bureau(doc):
    text = "\n".join(_join(p.get_text()) for p in doc)
    name = re.search(r"Name\s*:\s*(.+)", text)
    score = re.search(r"Score\s*:\s*(\d{3})", text)
    enq = re.search(r"Enquiries[^:]*:\s*(\d+)", text)  # [^:] also crosses an OCR line break
    accounts = []
    for page_no, page in enumerate(doc, start=1):
        for line in _join(page.get_text()).splitlines():
            m = ACCOUNT.match(line.strip())
            if m:
                accounts.append({"type": m[1], "lender": m[2], "status": m[3], "emi": parse_amount(m[4]),
                                 "dpd": int(m[5]), "page": page_no})
    return {
        "name": name.group(1).strip() if name else None,
        "score": int(score.group(1)) if score else None,
        "enquiries_6m": int(enq.group(1)) if enq else None,
        "accounts": accounts,
    }
