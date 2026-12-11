"""Synthetic Indian bank statements and bureau reports with known true values.

Fake people and fake numbers only. Used for evals, tests and demos.
Run: python -m evals.synthetic --n 20 --seed 7 --out data/synthetic
"""
import argparse
import json
import random
import statistics
from datetime import date, timedelta
from pathlib import Path

import fitz

FIRST = ["Rahul", "Priya", "Amit", "Sneha", "Vikram", "Anjali", "Rohan", "Kavya", "Arjun", "Meera", "Sanjay", "Pooja",
         "Aditya", "Ishita", "Karan", "Divya", "Nikhil", "Shreya", "Farhan", "Neha", "Harpreet", "Lakshmi", "Tanvi", "Manoj"]
LAST = ["Sharma", "Patel", "Iyer", "Reddy", "Nair", "Gupta", "Singh", "Das", "Kulkarni", "Menon", "Joshi", "Khan",
        "Banerjee", "Rao", "Chopra", "Pillai"]
EMPLOYERS = ["INFOTECH SOLUTIONS PVT LTD", "GREENLEAF FOODS LTD", "NOVA LOGISTICS", "SUNRISE TEXTILES", "BLUEWAVE SOFTWARE",
             "ORBIT PHARMA LTD", "KESTREL AUTO PARTS", "LOTUS HOSPITALITY", "MERIDIAN RETAIL PVT LTD", "ZENITH FINTECH"]
BANKS = ["STATE BANK OF INDIA", "HDFC BANK", "ICICI BANK", "AXIS BANK", "KOTAK MAHINDRA BANK"]
LENDERS = ["BAJAJ FINANCE", "TATA CAPITAL", "KREDITBEE", "MONEYVIEW", "HDB FINANCIAL"]
MERCHANTS = ["SWIGGY", "ZOMATO", "BIGBASKET", "AMAZON", "FLIPKART", "JIO", "BESCOM", "IRCTC", "UBER", "DMART"]
BETTING = ["DREAM11", "MPL", "MY11CIRCLE"]
LOAN_TYPES = ["Personal Loan", "Two-Wheeler Loan", "Consumer Durable Loan"]
BUSINESS = ["Traders", "Enterprises", "Agencies", "Works", "Stores"]
CLIENTS = ["ORION RETAIL", "BLUEPEAK EXPORTS", "CITYMART", "AURORA FOODS", "VISTA PROJECTS", "PRIME DISTRIBUTORS",
           "GLOBAL SUPPLIES", "SUNRAY HOMES"]
SE_FACTOR = 0.30  # the pipeline's default income factor; truth for these cases is computed with it

# Column right edges for amounts, left edges for text (A4 points).
X_DATE, X_NARR, R_DEBIT, R_CREDIT, R_BAL = 40, 105, 420, 490, 560
FONT, SIZE, LINE = "helv", 7, 11


def money(x):
    return f"{x:,.2f}"


def add_months(d, n):
    m = d.month - 1 + n
    return date(d.year + m // 12, m % 12 + 1, 1)


def ref(rng, n=12):
    return "".join(rng.choice("0123456789") for _ in range(n))


def make_case(rng, i, start, self_employed=False):
    first, last = rng.choice(FIRST), rng.choice(LAST)
    name = f"{first} {last}"
    employer = f"{last.upper()} {rng.choice(BUSINESS).upper()}" if self_employed else rng.choice(EMPLOYERS)
    salary = rng.randrange(25000, 150001, 500)
    emis = [
        {
            "lender": rng.choice(LENDERS),
            "loan": f"LN{rng.randrange(10000, 99999)}",
            "amount": rng.randrange(1500, max(2000, int(salary * 0.15)), 100),
            "type": rng.choice(LOAN_TYPES),
        }
        for _ in range(rng.choice([0, 1, 1, 2, 2, 3]))
    ]
    flags = {
        "bounce": rng.random() < 0.25,
        "betting": rng.random() < 0.2,
        "name_mismatch": rng.random() < 0.15,
        "cash_spike": rng.random() < 0.15,
        "tampered": rng.random() < 0.1,
        "encrypted": rng.random() < 0.3,
    }
    if self_employed:  # a business account has no payday, so "cash deposit against salary" does not apply
        flags["cash_spike"] = False
        flags["self_employed"] = True
        flags["lumpy"] = rng.random() < 0.2          # one month of trading collapses
        flags["cash_heavy"] = rng.random() < 0.2     # most credits are cash
        flags["lender_credit"] = rng.random() < 0.3  # a digital-loan disbursal lands in the account
    else:
        flags.update(lumpy=False, cash_heavy=False, lender_credit=False, self_employed=False)
    dob = date(rng.randrange(1975, 2002), rng.randrange(1, 13), rng.randrange(1, 29))
    password = first[:4].upper() + dob.strftime("%d%m")

    end = add_months(start, 6) - timedelta(days=1)
    events = []  # (date, narration, debit, credit)
    for m in range(6):
        ms = add_months(start, m)
        mon = ms.strftime("%b%y").upper()
        if not self_employed:
            events.append((ms, f"NEFT CR-{ref(rng, 6)}-{employer}-SALARY {mon}", 0, salary))
        else:
            turnover = salary / SE_FACTOR * (0.2 if flags["lumpy"] and m == 3 else rng.uniform(0.75, 1.25))
            cash_part = 0.55 if flags["cash_heavy"] else 0.05
            for _ in range(rng.randrange(10, 20)):
                amt, kind = round(turnover * (1 - cash_part) / 14 * rng.uniform(0.5, 1.5)), rng.randrange(4)
                narr = (f"UPI/{ref(rng)}/{rng.choice(FIRST).upper()}@ybl/Payment received" if kind == 0 else
                        f"NEFT CR-{ref(rng, 6)}-{rng.choice(CLIENTS)} INVOICE {rng.randrange(100, 999)}" if kind == 1 else
                        f"IMPS-{ref(rng)}-{rng.choice(CLIENTS)}-PAYMENT" if kind == 2 else f"POS SETTLEMENT {ref(rng, 8)}")
                events.append((ms + timedelta(days=rng.randrange(0, 27)), narr, 0, amt))
            events.append((ms + timedelta(days=rng.randrange(1, 27)), "CASH DEPOSIT BY SELF", 0,
                           round(turnover * cash_part)))
            if m == 1 and flags["lender_credit"]:
                events.append((ms + timedelta(days=9), "KREDITBEE LOAN DISBURSAL", 0, 50000))
            if rng.random() < 0.4:
                events.append((ms + timedelta(days=rng.randrange(1, 27)), f"UPI/{ref(rng)}/REFUND FROM AMAZON", 0,
                               rng.randrange(300, 3000)))
            if rng.random() < 0.3:
                events.append((ms + timedelta(days=rng.randrange(1, 27)), "NEFT CR TRF FROM OWN ACCOUNT", 0,
                               rng.randrange(5, 40) * 1000))
        for e in emis:
            events.append((ms + timedelta(days=4), f"NACH DR {e['lender']} EMI {e['loan']}", e["amount"], 0))
        if flags["bounce"] and m == 2:
            events.append((ms + timedelta(days=4), "ACH RETURN CHARGES INSUFFICIENT FUNDS", 590, 0))
        for _ in range(rng.randrange(8, 15)):
            events.append((ms + timedelta(days=rng.randrange(1, 27)),
                           f"UPI/{ref(rng)}/{rng.choice(MERCHANTS)}@ybl/Payment", rng.randrange(100, 3000), 0))
        for _ in range(rng.randrange(1, 3)):
            events.append((ms + timedelta(days=rng.randrange(1, 27)), f"ATM WDL {ref(rng, 6)} BANGALORE",
                           rng.randrange(1, 6) * 1000, 0))
        if flags["betting"]:
            for _ in range(rng.randrange(2, 5)):
                events.append((ms + timedelta(days=rng.randrange(1, 27)),
                               f"UPI/{ref(rng)}/{rng.choice(BETTING)}@paytm/Add Cash", rng.randrange(200, 2000), 0))
        for _ in range(rng.randrange(0, 3)):
            events.append((ms + timedelta(days=rng.randrange(1, 27)),
                           f"IMPS-{ref(rng)}-{rng.choice(FIRST).upper()}-TRANSFER", rng.randrange(500, 5000), 0))
    if flags["cash_spike"]:
        events.append((end - timedelta(days=10), "CASH DEPOSIT BY SELF", 0,
                       round(salary * rng.uniform(0.8, 1.5))))

    events.sort(key=lambda e: e[0])
    opening = rng.randrange(5000, 60000)
    bal, rows = opening, []
    for d, narr, dr, cr in events:
        if dr and bal - dr < 0:
            continue  # skip spends the account can't cover
        bal = round(bal - dr + cr, 2)
        rows.append({"date": d, "narration": narr, "debit": dr, "credit": cr, "balance": bal})

    # Average daily closing balance over the statement period.
    eod, b, day, j = [], opening, start, 0
    while day <= end:
        while j < len(rows) and rows[j]["date"] == day:
            b = rows[j]["balance"]
            j += 1
        eod.append(b)
        day += timedelta(days=1)

    holder = f"{first} {rng.choice([x for x in LAST if x != last])}" if flags["name_mismatch"] else name
    bureau_accounts = [
        {"type": e["type"], "lender": e["lender"], "status": "Active", "emi": e["amount"],
         "dpd": 30 if (flags["bounce"] and rng.random() < 0.5) else 0}
        for e in emis
    ]
    emi_total = sum(e["amount"] for e in emis)
    proposed = rng.randrange(1000, int(salary * 0.3), 100)
    if self_employed:  # truth: the income method applied to the credits that really are business turnover
        by_mo = {}
        for d, narr, dr, cr in events:
            if cr and "DISBURSAL" not in narr and "REFUND" not in narr and "OWN ACCOUNT" not in narr:
                by_mo[d.strftime("%Y-%m")] = by_mo.get(d.strftime("%Y-%m"), 0) + cr
        salary = round(statistics.median(by_mo.get(add_months(start, k).strftime("%Y-%m"), 0) for k in range(6)) * SE_FACTOR, 2)
    return {
        "id": f"case_{i:03d}",
        "name": name,
        "holder": holder,
        "employer": employer,
        "bank": rng.choice(BANKS),
        "start": start,
        "end": end,
        "opening": opening,
        "rows": rows,
        "password": password if flags["encrypted"] else None,
        "bureau": {"score": rng.randrange(650, 831), "enquiries": rng.randrange(0, 8), "accounts": bureau_accounts},
        "truth": {
            "name": name,
            "employer": employer,
            "monthly_income": salary,
            "emi_total": emi_total,
            "bounces": 1 if flags["bounce"] else 0,
            "abb": round(sum(eod) / len(eod), 2),
            "proposed_emi": proposed,
            "foir": round((emi_total + proposed) / salary, 4),
            "score": None,  # filled below
            "max_dpd": max([a["dpd"] for a in bureau_accounts], default=0),
            "income_type": "self_employed" if self_employed else "salaried",
            "flags": flags,
            "password": password if flags["encrypted"] else None,
        },
    }


def _right(page, x_right, y, text):
    page.insert_text((x_right - fitz.get_text_length(text, fontname=FONT, fontsize=SIZE), y), text,
                     fontname=FONT, fontsize=SIZE)


def _fit(text, width):
    while fitz.get_text_length(text, fontname=FONT, fontsize=SIZE) > width:
        text = text[:-1]
    return text


def write_statement(case, path):
    doc = fitz.open()
    header = [
        case["bank"],
        "STATEMENT OF ACCOUNT",
        f"Account Holder: {case['holder']}",
        f"Account No: XXXXXXXX{case['opening'] % 10000:04d}",
        f"Period: {case['start']:%d-%m-%Y} to {case['end']:%d-%m-%Y}",
    ]
    rows = [{"date": case["start"], "narration": "OPENING BALANCE", "debit": 0, "credit": 0,
             "balance": case["opening"]}] + case["rows"]
    per_page = 55
    for p in range(0, len(rows), per_page):
        page = doc.new_page(width=595, height=842)
        y = 50
        if p == 0:
            for line in header:
                page.insert_text((40, y), line, fontname=FONT, fontsize=9)
                y += 14
        y += 10
        page.insert_text((X_DATE, y), "Date", fontname=FONT, fontsize=SIZE)
        page.insert_text((X_NARR, y), "Narration", fontname=FONT, fontsize=SIZE)
        for x, t in ((R_DEBIT, "Debit"), (R_CREDIT, "Credit"), (R_BAL, "Balance")):
            _right(page, x, y, t)
        y += LINE + 4
        for r in rows[p:p + per_page]:
            page.insert_text((X_DATE, y), r["date"].strftime("%d-%m-%Y"), fontname=FONT, fontsize=SIZE)
            page.insert_text((X_NARR, y), _fit(r["narration"], 250), fontname=FONT, fontsize=SIZE)
            if r["debit"]:
                _right(page, R_DEBIT, y, money(r["debit"]))
            if r["credit"]:
                _right(page, R_CREDIT, y, money(r["credit"]))
            _right(page, R_BAL, y, money(r["balance"]))
            y += LINE
    meta = {"producer": "CoreBanking StatementService 4.2", "creator": "CoreBanking",
            "creationDate": "D:20261201100000+05'30'", "modDate": "D:20261201100000+05'30'"}
    if case["truth"]["flags"]["tampered"]:
        meta.update(producer="PDF Editor Pro 9", modDate="D:20261205183000+05'30'")
    doc.set_metadata(meta)
    if case["password"]:
        doc.save(path, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=case["password"],
                 owner_pw=case["password"] + "-owner")
    else:
        doc.save(path)


def write_bureau(case, path):
    b = case["bureau"]
    lines = [
        "CREDIT INFORMATION REPORT",
        "Bureau: SYNTHETIC CIBIL-STYLE REPORT (test data)",
        f"Name: {case['name']}",
        "PAN: XXXXX0000X",
        f"Score: {b['score']}",
        f"Enquiries (last 6 months): {b['enquiries']}",
        "Accounts:",
    ] + [f"{a['type']} | {a['lender']} | {a['status']} | EMI {money(a['emi'])} | Max DPD 12m {a['dpd']}"
         for a in b["accounts"]]
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    y = 50
    for line in lines:
        page.insert_text((40, y), line, fontname=FONT, fontsize=9)
        y += 14
    doc.save(path)


def generate(n, seed, out, self_employed=0.0):
    """self_employed: share of cases that are self-employed (0 keeps the original salaried-only set)."""
    rng = random.Random(seed)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    manifest = []
    for i in range(n):
        se = random.Random(f"{seed}/{i}/se").random() < self_employed  # own stream: share=0 changes nothing
        case = make_case(rng, i, date(2026, 6, 1), se)
        case["truth"]["score"] = case["bureau"]["score"]
        d = out / case["id"]
        d.mkdir(exist_ok=True)
        write_statement(case, d / "statement.pdf")
        write_bureau(case, d / "bureau.pdf")
        (d / "truth.json").write_text(json.dumps(case["truth"], indent=2))
        manifest.append(case["id"])
    (out / "manifest.json").write_text(json.dumps(manifest))
    return manifest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default="data/synthetic")
    ap.add_argument("--self-employed", type=float, default=0.0, help="share of self-employed cases, 0 to 1")
    a = ap.parse_args()
    print(f"wrote {len(generate(a.n, a.seed, a.out, a.self_employed))} cases to {a.out}")
