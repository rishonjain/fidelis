"""Demo data: 30 synthetic cases, processed and partly decided, so the showcase opens full.

Fake people and fake numbers only (see evals/synthetic.py).
"""
import json
import logging
import shutil
import tempfile
from pathlib import Path

from api import db
from evals.synthetic import generate
from parsers.pdf import save_unlocked

log = logging.getLogger("seed")
DECISIONS = {  # picked to match each case's actual results, so the reasons are true
    "approve": ["Stable salary for six months, FOIR inside policy, clean bureau history.",
                "Clean file. Score and banking conduct both strong."],
    "reject": ["FOIR above the policy limit; the applicant can't carry the proposed EMI."],
    "refer": ["Asked for the source of funds and three months of salary slips before deciding.",
              "Requested an explanation for the flagged transactions."],
}


def seed(c, n=30, seed_value=2026):
    from api.worker import process  # here to avoid a circular import

    demo = db.demo_user(c)
    src = Path(tempfile.mkdtemp(prefix="seed-"))
    ids = generate(n, seed_value, src)
    created = []
    for cid in ids:
        t = json.loads((src / cid / "truth.json").read_text())
        case = c.execute("INSERT INTO cases (applicant_name, declared_employer, proposed_emi, status, created_by) "
                         "VALUES (%s, %s, %s, 'processing', %s) RETURNING *",
                         (t["name"], t["employer"].title(), t["proposed_emi"], demo["id"])).fetchone()
        folder = db.DATA_DIR / "files" / str(case["id"])
        folder.mkdir(parents=True, exist_ok=True)
        for name, pw in (("statement.pdf", t["password"]), ("bureau.pdf", None)):
            doc_id = c.execute("INSERT INTO documents (case_id, filename, path) VALUES (%s, %s, '') RETURNING id",
                               (case["id"], name)).fetchone()["id"]
            dst = folder / f"{doc_id}.pdf"
            pages = save_unlocked(str(src / cid / name), str(dst), pw)
            c.execute("UPDATE documents SET path = %s, pages = %s, content = %s WHERE id = %s",
                      (str(dst), pages, dst.read_bytes(), doc_id))
        db.audit(c, case["id"], demo["id"], "created", {"files": ["statement.pdf", "bureau.pdf"], "source": "demo seed"})
        process(c, case)
        created.append(case["id"])
    picks = []
    rows = c.execute("SELECT id, result FROM cases WHERE id = ANY(%s) AND status = 'ready' ORDER BY id", (created,)).fetchall()
    for r in rows:
        checks, flags = r["result"]["checks"], r["result"]["flags"]
        foir_fail = any(x["rule"] == "max_foir" and x["status"] == "fail" for x in checks)
        clean = not any(x["status"] == "fail" for x in checks) and not any(f["severity"] in ("high", "medium") for f in flags)
        serious = any(f["severity"] in ("high", "medium") for f in flags)
        kind = "reject" if foir_fail else "approve" if clean else "refer" if serious else None
        if kind and sum(1 for k, _ in picks if k == kind) < len(DECISIONS[kind]):
            picks.append((kind, r["id"]))
    for kind, case_id in picks:
        reason = DECISIONS[kind][sum(1 for k, i in picks if k == kind and i < case_id)]
        c.execute("UPDATE cases SET status = 'decided', decision = %s, decision_reason = %s, updated_at = now() "
                  "WHERE id = %s", (kind, reason, case_id))
        db.audit(c, case_id, demo["id"], "decided", {"decision": kind, "reason": reason})
    shutil.rmtree(src, ignore_errors=True)
    log.info("seeded %d demo cases", len(created))
    return len(created)


def reset(c):
    c.execute("TRUNCATE cases, documents, transactions, step_runs, audit RESTART IDENTITY")
    shutil.rmtree(db.DATA_DIR / "files", ignore_errors=True)
    return seed(c)
