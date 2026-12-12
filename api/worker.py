"""Background worker: claims queued cases from Postgres and runs the pipeline.

Run: python -m api.worker
"""
import logging
import os
import shutil
import time

from api import db
from pipeline import llm
from pipeline.graph import run_pipeline

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
for h in logging.getLogger().handlers:
    h.addFilter(llm.MaskingFilter())
log = logging.getLogger("worker")

USE_LLM = os.getenv("USE_LLM", "1") == "1"
RETENTION_DAYS = int(os.getenv("RETENTION_DAYS", "90"))
COLUMNS = ("case_id", "doc_id", "idx", "date", "narration", "debit", "credit", "balance", "page", "category",
           "category_source")


def claim(c):
    return c.execute(
        "UPDATE cases SET status = 'processing', updated_at = now() WHERE id = ("
        " SELECT id FROM cases WHERE status = 'queued' ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1"
        ") RETURNING *").fetchone()


def process(c, case):
    docs = c.execute("SELECT id, case_id, path FROM documents WHERE case_id = %s ORDER BY id", (case["id"],)).fetchall()
    rules = c.execute("SELECT rules FROM policy WHERE id = 1").fetchone()["rules"]
    applicant = {"name": case["applicant_name"], "employer": case["declared_employer"],
                 "proposed_emi": float(case["proposed_emi"]), "income_type": case.get("income_type")}
    steps = []
    try:
        state, steps = run_pipeline([{"doc_id": d["id"], "path": db.local_path(c, d)} for d in docs], applicant, rules,
                                    case["overrides"], use_llm=USE_LLM and llm.available(), retrieve=db.make_retriever(c))
        with c.transaction():
            c.execute("DELETE FROM transactions WHERE case_id = %s", (case["id"],))
            with c.cursor() as cur:
                cur.executemany(
                    f"INSERT INTO transactions ({', '.join(COLUMNS)}) VALUES ({', '.join(['%s'] * len(COLUMNS))})",
                    [(case["id"], *(r[k] for k in COLUMNS[1:])) for r in state["rows"]])
            for d in state["documents"]:
                c.execute("UPDATE documents SET doc_type = %s, pages = %s WHERE id = %s",
                          (d["doc_type"], d["pages"], d["doc_id"]))
            result = {k: state[k] for k in ("statements", "bureau", "income_docs", "metrics", "flags", "checks", "memo")}
            result["documents"] = [{k: d[k] for k in ("doc_id", "doc_type", "pages", "tamper")} for d in state["documents"]]
            c.execute("UPDATE cases SET status = 'ready', result = %s, error = NULL, updated_at = now() WHERE id = %s",
                      (db.J(result), case["id"]))
        log.info("case %s ready (%d transactions)", case["id"], len(state["rows"]))
    except Exception as e:
        log.exception("case %s failed", case["id"])
        c.execute("UPDATE cases SET status = 'failed', error = %s, updated_at = now() WHERE id = %s",
                  (llm.mask_pii(f"{type(e).__name__}: {e}")[:1000], case["id"]))
    for s in steps:
        c.execute("INSERT INTO step_runs (case_id, step, ms, tokens_in, tokens_out, calls, ok, error) "
                  "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                  (case["id"], s["step"], s["ms"], s["tokens_in"], s["tokens_out"], s.get("calls", 0), s["ok"], s["error"]))


def purge(c):
    """Delete borrower files and transactions of decided cases past the retention period."""
    old = c.execute("SELECT id FROM cases WHERE status = 'decided' AND purged_at IS NULL "
                    "AND updated_at < now() - make_interval(days => %s)", (RETENTION_DAYS,)).fetchall()
    for case in old:
        shutil.rmtree(db.DATA_DIR / "files" / str(case["id"]), ignore_errors=True)
        c.execute("DELETE FROM transactions WHERE case_id = %s", (case["id"],))
        c.execute("UPDATE documents SET content = NULL WHERE case_id = %s", (case["id"],))
        c.execute("UPDATE cases SET purged_at = now() WHERE id = %s", (case["id"],))
        db.audit(c, case["id"], None, "purged", {"retention_days": RETENTION_DAYS})
    if old:
        log.info("purged %d cases", len(old))


def main():
    db.init()
    with db.connect() as c:
        # Crash recovery: anything stuck in processing for 30 minutes goes back in the queue.
        c.execute("UPDATE cases SET status = 'queued' WHERE status = 'processing' "
                  "AND updated_at < now() - interval '30 minutes'")
        if db.DEMO_MODE and not c.execute("SELECT 1 FROM cases LIMIT 1").fetchone():
            from api.seed import seed
            seed(c)
    last_purge = 0.0
    log.info("worker started (LLM %s)", "on" if USE_LLM else "off")
    while True:
        try:
            with db.connect() as c:
                if time.time() - last_purge > 3600:
                    purge(c)
                    last_purge = time.time()
                case = claim(c)
                if case:
                    process(c, case)
                    continue
        except Exception:
            log.exception("worker loop error")
        time.sleep(2)


if __name__ == "__main__":
    main()
