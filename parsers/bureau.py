"""Bureau report parser.

Reads two shapes: one account per line with '|' between fields (the synthetic layout), and the account blocks real
reports use, one labelled field per line ("Account Type:", "Member Name:", "Account Status:", ...). Labels cover the
usual wording of CIBIL, Experian, CRIF High Mark and Equifax.
shortcut: the block labels come from public report descriptions, not real reports; check against consented, masked
samples from each bureau and add the labels they actually print.
"""
import re

from parsers.statement import parse_amount

ACCOUNT = re.compile(r"^(.+?)\s*\|\s*(.+?)\s*\|\s*(\w+)\s*\|\s*EMI\s*([\d,]+\.\d{2})\s*\|\s*Max DPD 12m\s*(\d+)", re.I)
BUREAUS = {"CIBIL": "CIBIL", "TRANSUNION": "CIBIL", "EXPERIAN": "Experian", "CRIF": "CRIF High Mark",
           "HIGH MARK": "CRIF High Mark", "EQUIFAX": "Equifax"}
SCORE = r"(?:CIBIL\s*(?:TransUnion\s*)?Score|Experian\s*Credit\s*Score|CRIF\s*(?:High\s*Mark\s*)?Score|PERFORM\s*CONSUMER\s*\d?\.?\d?\s*Score|Equifax\s*Risk\s*Score|Credit\s*Score|Score)\s*[:\-]?\s*(\d{3})\b"
FIELDS = {  # block field -> labels used across bureaus
    "type": r"Account\s*Type|Type\s*of\s*Loan|Loan\s*Type",
    "lender": r"Member\s*Name|Lender(?:\s*Name)?|Institution|Credit\s*Grantor|Reported\s*By",
    "status": r"Account\s*Status|Status",
    "emi": r"EMI(?:\s*Amount)?|Installment\s*Amount|Instalment\s*Amount|Monthly\s*Payment",
    "dpd": r"Max(?:imum)?\s*DPD[^:]*|DPD[^:]*|Days\s*Past\s*Due[^:]*|Payment\s*History[^:]*",
}
OPEN = re.compile(r"^(active|open|current|standard|std)\b", re.I)


def _join(text):
    """OCR often breaks a table row before each '|'; put those pieces back on one line."""
    return re.sub(r"\s*\n\s*(?=\|)", " ", text)


def _dpd(value):
    """'30', '000|030|STD|XXX' or '0 0 60' -> the largest days-past-due number; codes like STD or XXX count as 0."""
    return max([int(n) for n in re.findall(r"\b\d{1,3}\b", value)] or [0])


def _blocks(lines, page_no):
    accounts, cur = [], None
    for line in lines:
        m = re.match(rf"^\s*({'|'.join(FIELDS.values())})\s*[:\-]\s*(.+)$", line, re.I)
        if not m:
            continue
        label, value = m[1], m[2].strip()
        field = next(f for f, pat in FIELDS.items() if re.fullmatch(pat, label, re.I))
        if field == "type":
            cur = {"type": value, "lender": None, "status": "Unknown", "emi": 0.0, "dpd": 0, "page": page_no}
            accounts.append(cur)
        elif cur is not None:
            if field == "emi":
                amt = re.search(r"[\d,]+(?:\.\d{1,2})?", value)
                cur["emi"] = parse_amount(amt.group(0)) if amt else 0.0
            elif field == "dpd":
                cur["dpd"] = max(cur["dpd"], _dpd(value))
            elif field == "status":
                cur["status"] = "Active" if OPEN.match(value) else value.split()[0].title()
            else:
                cur[field] = value
    return accounts


def parse_bureau(doc):
    text = "\n".join(_join(p.get_text()) for p in doc)
    upper = text.upper()
    name = re.search(r"(?:Consumer\s*Name|Name)\s*:\s*(.+)", text, re.I)
    score = re.search(SCORE, text, re.I)
    enq = re.search(r"Enquiries[^:]*:\s*(\d+)", text, re.I)  # [^:] also crosses an OCR line break
    accounts = []
    for page_no, page in enumerate(doc, start=1):
        lines = [line.strip() for line in _join(page.get_text()).splitlines()]
        piped = [ACCOUNT.match(line) for line in lines]
        accounts += [{"type": m[1], "lender": m[2], "status": m[3], "emi": parse_amount(m[4]), "dpd": int(m[5]),
                      "page": page_no} for m in piped if m]
        if not any(piped):
            accounts += _blocks(lines, page_no)
    return {
        "bureau": next((v for k, v in BUREAUS.items() if k in upper), None),
        "name": name.group(1).strip() if name else None,
        "score": int(score.group(1)) if score else None,
        "enquiries_6m": int(enq.group(1)) if enq else None,
        "accounts": accounts,
    }
