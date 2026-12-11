"""Generic column-based bank statement parser.

Finds the header row (Date / Narration / Debit / Credit / Balance and common aliases),
then reads rows by word position. Amounts must have two decimals, which keeps UPI
reference numbers in the narration.
"""
import re
from datetime import date, datetime

from parsers.pdf import lines, was_ocr

ALIASES = {
    "date": {"date", "txn", "tran"},
    "narration": {"narration", "description", "particulars", "details", "remarks"},
    "debit": {"debit", "withdrawal", "withdrawals", "dr"},
    "credit": {"credit", "deposit", "deposits", "cr"},
    "balance": {"balance"},
}
AMOUNT = re.compile(r"^-?[\d,]+\.\d{2}(cr|dr)?$", re.I)
DATE_FORMATS = ("%d-%m-%Y", "%d/%m/%Y", "%d-%m-%y", "%d/%m/%y", "%d-%b-%Y", "%d-%b-%y", "%d.%m.%Y")


def parse_date(s):
    for f in DATE_FORMATS:
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            pass
    return None


def parse_amount(s):
    s = s.strip().lower().replace(",", "")
    s = s.removesuffix("cr").removesuffix("dr")
    return float(s) if s else 0.0


SHORT = {"txn", "tran", "dr", "cr"}  # too short to prefix-match: "Dr" must not match "Drawn"


def _matches(key, names):
    # exact, or a longer header that starts with the alias ("Withdrawal Amt." -> withdrawal)
    return key in names or any(key.startswith(n) for n in names - SHORT)


def _header(ws):
    cols = {}
    for x0, x1, w in ws:
        key = re.sub(r"[^a-z]", "", w.lower())
        for col, names in ALIASES.items():
            if col in cols:
                continue
            if _matches(key, names) or (col == "balance" and key.endswith("balance")):  # "Closing Balance"
                cols[col] = (x0 + x1) / 2
                break
    return cols if {"date", "narration", "balance"} <= cols.keys() and ({"debit", "credit"} & cols.keys()) else None


def parse_statement(doc):
    """Returns dict(holder, bank, period, opening_balance, rows, balance_errors)."""
    first = doc[0].get_text() if doc.page_count else ""
    holder = re.search(r"(?:Account Holder|Customer Name|Name)\s*:?\s*(.+)", first, re.I)
    bank = next((l.strip() for l in first.splitlines() if "BANK" in l.upper()), None)
    period = re.search(r"(\d{2}[-/]\d{2}[-/]\d{2,4})\s*(?:to|-)\s*(\d{2}[-/]\d{2}[-/]\d{2,4})", first, re.I)

    rows, cols, skipped = [], None, []
    for pno, page in enumerate(doc, start=1):
        for _y, ws in lines(page):
            h = _header(ws)
            if h:
                cols = h
                continue
            if not cols:
                continue
            row = {"date": None, "narration": [], "debit": 0.0, "credit": 0.0, "balance": None, "page": pno}
            amount_cols = [c for c in ("debit", "credit", "balance") if c in cols]
            for x0, x1, w in ws:
                cx = (x0 + x1) / 2
                if row["date"] is None and cx < cols["narration"] and parse_date(w):
                    row["date"] = parse_date(w)
                elif AMOUNT.match(w) and cx > cols["narration"]:
                    c = min(amount_cols, key=lambda c: abs(cols[c] - cx))
                    row[c] = parse_amount(w)
                elif cx >= cols["date"] and not parse_date(w):
                    row["narration"].append(w)
            if row["date"] and row["balance"] is not None:
                row["narration"] = " ".join(row["narration"])
                rows.append(row)
            elif rows and row["narration"] and row["balance"] is None and not row["date"]:
                rows[-1]["narration"] += " " + " ".join(row["narration"])  # wrapped narration line
            elif row["date"]:  # starts like a transaction but we couldn't read it: surface it, never drop silently
                skipped.append({"page": pno, "text": " ".join(w for _a, _b, w in ws)[:140]})

    opening = None
    if rows and "OPENING BALANCE" in rows[0]["narration"].upper():
        opening = rows.pop(0)["balance"]
    elif rows:
        opening = round(rows[0]["balance"] + rows[0]["debit"] - rows[0]["credit"], 2)

    errors, repaired, prev = [], [], opening
    ocr = was_ocr(doc)
    for i, r in enumerate(rows):
        r["idx"] = i
        if prev is not None and abs(prev - r["debit"] + r["credit"] - r["balance"]) > 0.01:
            want = round(prev - r["debit"] + r["credit"], 2)
            nxt = rows[i + 1] if i + 1 < len(rows) else None
            # OCR can drop digits from one printed balance. If the next row still follows from the computed balance,
            # this one cell is the misread. Only for scans: on a text PDF the same mismatch may be a real edit.
            if ocr and nxt and abs(want - nxt["debit"] + nxt["credit"] - nxt["balance"]) <= 0.01:
                repaired.append({"idx": i, "page": r["page"], "read": r["balance"], "used": want})
                r["balance"] = want
            else:
                errors.append({"idx": i, "page": r["page"], "expected": want, "found": r["balance"]})
        prev = r["balance"]

    start = parse_date(period.group(1)) if period else (rows[0]["date"] if rows else None)
    end = parse_date(period.group(2)) if period else (rows[-1]["date"] if rows else None)
    return {
        "holder": holder.group(1).strip() if holder else None,
        "bank": bank,
        "period": [start.isoformat() if start else None, end.isoformat() if end else None],
        "opening_balance": opening,
        "rows": rows,
        "balance_errors": errors,
        "balance_repaired": repaired,
        "skipped": skipped,
    }


def to_date(v):
    return v if isinstance(v, date) else date.fromisoformat(v)
