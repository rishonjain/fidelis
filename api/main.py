"""HTTP API. Officers upload files, review the prepared case, edit with reasons, and decide."""
import logging
import os
import shutil
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from api import db
from api.auth import check_pw, hash_pw, new_token
from parsers.pdf import LockedPDF, save_unlocked
from pipeline import llm
from pipeline.categorise import LABELS
from pipeline.policy import DEFAULT_RULES, chunk

logging.basicConfig(level=logging.INFO)
for h in logging.getLogger().handlers:
    h.addFilter(llm.MaskingFilter())

MAX_FILE_MB, MAX_FILES = 20, 10
SESSION_HOURS = int(os.getenv("SESSION_HOURS", "12"))
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0") == "1"
OVERRIDABLE = {"monthly_income", "obligations", "proposed_emi"}
INCOME_TYPES = {"salaried", "self_employed"}  # anything else means "read it from the statement"

app = FastAPI(title="Loan file-prep API")
_login_attempts = defaultdict(list)


@app.on_event("startup")
def startup():
    db.init()
    db.DATA_DIR.mkdir(parents=True, exist_ok=True)
    if os.getenv("RUN_WORKER") == "1":  # Render's free plan has no background workers, so the API runs the queue
        import threading
        from api import worker
        threading.Thread(target=worker.main, daemon=True, name="worker").start()


@app.on_event("shutdown")
def shutdown():
    db.close()


# ---------- auth ----------

def current_user(request: Request):
    if db.DEMO_MODE:
        with db.connect() as c:
            return db.demo_user(c)
    token = request.cookies.get("session")
    if not token:
        raise HTTPException(401, "Not signed in")
    with db.connect() as c:
        u = c.execute("SELECT u.id, u.email, u.role FROM sessions s JOIN users u ON u.id = s.user_id "
                      "WHERE s.token = %s AND s.expires_at > now()", (token,)).fetchone()
    if not u:
        raise HTTPException(401, "Session expired")
    return u


def admin_user(u=Depends(current_user)):
    if u["role"] != "admin":
        raise HTTPException(403, "Admins only")
    return u


class Login(BaseModel):
    email: str
    password: str


@app.post("/auth/login")
def login(body: Login, response: Response):
    email = body.email.strip().lower()
    now = time.time()
    _login_attempts[email] = [t for t in _login_attempts[email] if now - t < 300]
    if len(_login_attempts[email]) >= 5:
        raise HTTPException(429, "Too many attempts. Try again in 5 minutes.")
    with db.connect() as c:
        u = c.execute("SELECT * FROM users WHERE email = %s", (email,)).fetchone()
        if not u or not check_pw(body.password, u["pw_hash"]):
            _login_attempts[email].append(now)
            raise HTTPException(401, "Wrong email or password")
        token = new_token()
        c.execute("INSERT INTO sessions (token, user_id, expires_at) VALUES (%s, %s, %s)",
                  (token, u["id"], datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS)))
        db.audit(c, None, u["id"], "login")
    response.set_cookie("session", token, httponly=True, samesite="strict", secure=COOKIE_SECURE,
                        max_age=SESSION_HOURS * 3600)
    return {"email": u["email"], "role": u["role"]}


@app.post("/auth/logout")
def logout(request: Request, response: Response):
    with db.connect() as c:
        c.execute("DELETE FROM sessions WHERE token = %s", (request.cookies.get("session"),))
    response.delete_cookie("session")
    return {"ok": True}


@app.get("/me")
def me(u=Depends(current_user)):
    return u


@app.get("/health")
def health():
    with db.connect() as c:
        c.execute("SELECT 1")
    return {"ok": True, "llm": llm.available()}


# ---------- cases ----------

@app.get("/cases")
def list_cases(status: str | None = None, q: str | None = None, u=Depends(current_user)):
    sql = ("SELECT c.id, c.applicant_name, c.declared_employer, c.status, c.decision, c.created_at, c.updated_at, "
           "u.email AS created_by, "
           "(c.result->'metrics'->'foir'->>'value')::float AS foir, "
           "(c.result->'metrics'->'monthly_income'->>'value')::float AS income, "
           "(c.result->'metrics'->'score'->>'value')::int AS score, "
           "(SELECT s.value->>'bank' FROM jsonb_each(COALESCE(c.result->'statements', '{}')) s LIMIT 1) AS bank, "
           "(SELECT count(*) FROM jsonb_array_elements(COALESCE(c.result->'checks', '[]')) x "
           " WHERE x->>'status' = 'fail') AS fails, "
           "COALESCE((SELECT jsonb_agg(jsonb_build_object('code', f->>'code', 'severity', f->>'severity')) "
           " FROM jsonb_array_elements(COALESCE(c.result->'flags', '[]')) f WHERE f->>'severity' <> 'low'), '[]') AS flags "
           "FROM cases c LEFT JOIN users u ON u.id = c.created_by WHERE c.status <> 'uploading'")
    args = []
    if status:
        sql += " AND c.status = %s"
        args.append(status)
    if q:
        sql += " AND (c.applicant_name ILIKE %s OR c.declared_employer ILIKE %s)"
        args += [f"%{q}%", f"%{q}%"]
    with db.connect() as c:
        return c.execute(sql + " ORDER BY c.id DESC LIMIT 200", args).fetchall()


@app.get("/stats")
def stats(u=Depends(current_user)):
    with db.connect() as c:
        return {
            "cases": c.execute("SELECT count(*) AS n FROM cases WHERE status <> 'uploading'").fetchone()["n"],
            "avg_ms": c.execute("SELECT round(avg(t)) AS v FROM (SELECT sum(ms) AS t FROM step_runs "
                                "GROUP BY case_id) x").fetchone()["v"],
            "transactions": c.execute("SELECT count(*) AS n FROM transactions").fetchone()["n"],
            "flags": c.execute("SELECT count(*) AS n FROM cases, jsonb_array_elements(COALESCE(result->'flags', '[]')) f "
                               "WHERE f->>'severity' <> 'low'").fetchone()["n"],
            "llm": llm.available(),
            "demo": db.DEMO_MODE,
        }


_eval_cache = {}


@app.get("/evals")
def evals(n: int = 30, seed: int = 7, u=Depends(current_user)):
    """Runs the pipeline on freshly generated synthetic cases and scores it (cached per n and seed)."""
    from evals.run import evaluate
    n = max(5, min(n, 60))
    if (n, seed) not in _eval_cache:
        _eval_cache[(n, seed)] = evaluate(n, seed, use_llm=False)
    return _eval_cache[(n, seed)]


@app.post("/demo/reset")
def demo_reset(u=Depends(current_user)):
    if not db.DEMO_MODE:
        raise HTTPException(404, "Not available")
    from api.seed import reset
    with db.connect() as c:
        return {"cases": reset(c)}


@app.post("/analyze")
async def analyze_files(files: list[UploadFile] = File(...), name: str = Form(""), employer: str = Form(""),
                        emi: float = Form(0), password: str = Form(""), income_type: str = Form(""),
                        u=Depends(current_user)):
    """One-shot, nothing stored: the same function the hosted Try it page runs."""
    from pipeline.analyze import BadInput, analyze
    try:
        return analyze([(f.filename or "file.pdf", await f.read()) for f in files],
                       {"name": name.strip()[:120], "employer": employer.strip()[:120], "proposed_emi": max(0.0, min(emi, 1e7)),
                        "income_type": income_type if income_type in INCOME_TYPES else None},
                       password or None)
    except BadInput as e:
        raise HTTPException(400, str(e))


@app.post("/cases")
async def create_case(applicant_name: str = Form(..., min_length=2, max_length=120),
                      declared_employer: str = Form("", max_length=120),
                      proposed_emi: float = Form(..., ge=0, le=10_000_000),
                      income_type: str = Form(""),
                      pdf_password: str = Form(""),
                      files: list[UploadFile] = File(...), u=Depends(current_user)):
    if not 1 <= len(files) <= MAX_FILES:
        raise HTTPException(400, f"Upload 1 to {MAX_FILES} PDFs")
    blobs = []
    for f in files:
        data = await f.read(MAX_FILE_MB * 1024 * 1024 + 1)
        if len(data) > MAX_FILE_MB * 1024 * 1024:
            raise HTTPException(400, f"{f.filename} is larger than {MAX_FILE_MB} MB")
        if not data.startswith(b"%PDF"):
            raise HTTPException(400, f"{f.filename} is not a PDF")
        blobs.append((os.path.basename(f.filename or "document.pdf"), data))

    with db.connect() as c:
        case_id = c.execute("INSERT INTO cases (applicant_name, declared_employer, proposed_emi, income_type, status, created_by) "
                            "VALUES (%s, %s, %s, %s, 'uploading', %s) RETURNING id",
                            (applicant_name.strip(), declared_employer.strip() or None, proposed_emi,
                             income_type if income_type in INCOME_TYPES else None, u["id"])).fetchone()["id"]
        folder = db.DATA_DIR / "files" / str(case_id)
        folder.mkdir(parents=True, exist_ok=True)
        try:
            for name, data in blobs:
                doc_id = c.execute("INSERT INTO documents (case_id, filename, path) VALUES (%s, %s, '') RETURNING id",
                                   (case_id, name)).fetchone()["id"]
                raw, dst = folder / f"{doc_id}.upload", folder / f"{doc_id}.pdf"
                raw.write_bytes(data)
                try:
                    pages = save_unlocked(str(raw), str(dst), pdf_password or None)
                except LockedPDF:
                    raise HTTPException(400, f"{name} is password-protected. Enter its password and upload again.")
                finally:
                    raw.unlink(missing_ok=True)
                c.execute("UPDATE documents SET path = %s, pages = %s, content = %s WHERE id = %s",
                          (str(dst), pages, dst.read_bytes(), doc_id))
        except Exception:
            c.execute("DELETE FROM cases WHERE id = %s", (case_id,))
            shutil.rmtree(folder, ignore_errors=True)
            raise
        c.execute("UPDATE cases SET status = 'queued' WHERE id = %s", (case_id,))
        db.audit(c, case_id, u["id"], "created", {"files": [n for n, _ in blobs]})
    return {"id": case_id}


def _case(c, case_id):
    case = c.execute("SELECT * FROM cases WHERE id = %s", (case_id,)).fetchone()
    if not case:
        raise HTTPException(404, "Case not found")
    return case


def _audit_view(c, case_id, user_id):
    if not c.execute("SELECT 1 FROM audit WHERE case_id = %s AND user_id = %s AND action = 'viewed' "
                     "AND at > now() - interval '1 hour'", (case_id, user_id)).fetchone():
        db.audit(c, case_id, user_id, "viewed")


@app.get("/cases/{case_id}")
def get_case(case_id: int, u=Depends(current_user)):
    with db.connect() as c:
        case = _case(c, case_id)
        case["documents"] = c.execute("SELECT id, filename, doc_type, pages FROM documents WHERE case_id = %s ORDER BY id",
                                      (case_id,)).fetchall()
        case["steps"] = c.execute("SELECT step, ms, tokens_in, tokens_out, ok, error, at FROM step_runs "
                                  "WHERE case_id = %s ORDER BY id DESC LIMIT 12", (case_id,)).fetchall()
        if case["status"] in ("ready", "decided"):
            _audit_view(c, case_id, u["id"])
        return case


@app.get("/cases/{case_id}/transactions")
def get_transactions(case_id: int, u=Depends(current_user)):
    with db.connect() as c:
        _case(c, case_id)
        return {"labels": LABELS, "rows": db.case_rows(c, case_id)}


def _editable(case):
    if case["status"] != "ready":
        raise HTTPException(409, "Only cases that are ready and not yet decided can be edited")


class Recategorise(BaseModel):
    category: str
    reason: str = Field(min_length=3, max_length=500)


@app.patch("/cases/{case_id}/transactions/{tid}")
def recategorise(case_id: int, tid: int, body: Recategorise, u=Depends(current_user)):
    if body.category not in LABELS:
        raise HTTPException(400, "Unknown category")
    with db.connect() as c:
        _editable(_case(c, case_id))
        old = c.execute("SELECT category FROM transactions WHERE id = %s AND case_id = %s", (tid, case_id)).fetchone()
        if not old:
            raise HTTPException(404, "Transaction not found")
        c.execute("UPDATE transactions SET category = %s, category_source = 'officer' WHERE id = %s", (body.category, tid))
        db.audit(c, case_id, u["id"], "recategorised",
                 {"transaction": tid, "from": old["category"], "to": body.category, "reason": body.reason})
        db.recompute(c, case_id)
    return {"ok": True}


class Override(BaseModel):
    field: str
    value: float = Field(ge=0)
    reason: str = Field(min_length=3, max_length=500)


@app.post("/cases/{case_id}/override")
def override(case_id: int, body: Override, u=Depends(current_user)):
    if body.field not in OVERRIDABLE:
        raise HTTPException(400, f"Only {', '.join(sorted(OVERRIDABLE))} can be overridden")
    with db.connect() as c:
        case = _case(c, case_id)
        _editable(case)
        old = case["result"]["metrics"][body.field]["value"]
        ov = {**case["overrides"], body.field: {"value": body.value, "reason": body.reason, "by": u["email"],
                                                "at": datetime.now(timezone.utc).isoformat()}}
        c.execute("UPDATE cases SET overrides = %s WHERE id = %s", (db.J(ov), case_id))
        db.audit(c, case_id, u["id"], "overridden", {"field": body.field, "from": old, "to": body.value,
                                                      "reason": body.reason})
        db.recompute(c, case_id)
    return {"ok": True}


@app.delete("/cases/{case_id}/override/{field}")
def clear_override(case_id: int, field: str, u=Depends(current_user)):
    with db.connect() as c:
        case = _case(c, case_id)
        _editable(case)
        ov = {k: v for k, v in case["overrides"].items() if k != field}
        c.execute("UPDATE cases SET overrides = %s WHERE id = %s", (db.J(ov), case_id))
        db.audit(c, case_id, u["id"], "override_cleared", {"field": field})
        db.recompute(c, case_id)
    return {"ok": True}


class Decision(BaseModel):
    decision: str
    reason: str = Field(min_length=5, max_length=2000)


@app.post("/cases/{case_id}/decision")
def decide(case_id: int, body: Decision, u=Depends(current_user)):
    if body.decision not in ("approve", "reject", "refer"):
        raise HTTPException(400, "Decision must be approve, reject or refer")
    with db.connect() as c:
        _editable(_case(c, case_id))
        c.execute("UPDATE cases SET status = 'decided', decision = %s, decision_reason = %s, updated_at = now() "
                  "WHERE id = %s", (body.decision, body.reason, case_id))
        db.audit(c, case_id, u["id"], "decided", {"decision": body.decision, "reason": body.reason})
    return {"ok": True}


@app.post("/cases/{case_id}/reprocess")
def reprocess(case_id: int, u=Depends(current_user)):
    with db.connect() as c:
        case = _case(c, case_id)
        if case["status"] not in ("ready", "failed"):
            raise HTTPException(409, "Only ready or failed cases can be reprocessed")
        c.execute("UPDATE cases SET status = 'queued', error = NULL WHERE id = %s", (case_id,))
        db.audit(c, case_id, u["id"], "reprocess_requested")
    return {"ok": True}


@app.get("/cases/{case_id}/audit")
def case_audit(case_id: int, u=Depends(current_user)):
    with db.connect() as c:
        return c.execute("SELECT a.action, a.detail, a.at, u.email FROM audit a LEFT JOIN users u ON u.id = a.user_id "
                         "WHERE a.case_id = %s ORDER BY a.id DESC", (case_id,)).fetchall()


@app.get("/documents/{doc_id}/file")
def document_file(doc_id: int, u=Depends(current_user)):
    with db.connect() as c:
        d = c.execute("SELECT d.id, d.case_id, d.path, c.purged_at FROM documents d JOIN cases c ON c.id = d.case_id "
                      "WHERE d.id = %s", (doc_id,)).fetchone()
        path = db.local_path(c, d) if d and not d["purged_at"] else None
    if not path:
        raise HTTPException(404, "File not available (it may have been deleted under the retention policy)")
    return FileResponse(path, media_type="application/pdf",
                        headers={"Content-Disposition": "inline", "Cache-Control": "private, no-store"})


BUSINESS = ["business_credit", "upi_in", "cash_deposit", "transfer_in"]  # credits counted as self-employed turnover
METRIC_CATEGORIES = {"monthly_income": ["salary"] + BUSINESS, "income_estimated": BUSINESS, "cash_heavy": ["cash_deposit"],
                     "uneven_turnover": BUSINESS, "obligations": ["emi"], "emi_total": ["emi"], "bounces": ["bounce"],
                     "betting_total": ["betting"], "cash_deposits_30d": ["cash_deposit"], "bounce": ["bounce"],
                     "betting": ["betting"], "cash_spike": ["cash_deposit"], "new_loans": ["loan_disbursal"],
                     "uncategorised": ["unknown"], "no_salary": [], "salary_gap": ["salary"],
                     "employer_mismatch": ["salary"]}


@app.get("/documents/{doc_id}/pages/{page_no}.png")
def page_image(doc_id: int, page_no: int, focus: str | None = None, tx: int | None = None, u=Depends(current_user)):
    """Renders one page, with the transaction rows behind a metric, flag or transaction highlighted."""
    import fitz
    with db.connect() as c:
        d = c.execute("SELECT d.id, d.case_id, d.path, c.purged_at FROM documents d JOIN cases c ON c.id = d.case_id "
                      "WHERE d.id = %s", (doc_id,)).fetchone()
        path = db.local_path(c, d) if d and not d["purged_at"] else None
        if not path:
            raise HTTPException(404, "File not available")
        rows = []
        if tx:
            rows = c.execute("SELECT narration, date FROM transactions WHERE id = %s AND doc_id = %s AND page = %s",
                             (tx, doc_id, page_no)).fetchall()
        elif focus in METRIC_CATEGORIES and METRIC_CATEGORIES[focus]:
            rows = c.execute("SELECT narration, date FROM transactions WHERE doc_id = %s AND page = %s "
                             "AND category = ANY(%s)", (doc_id, page_no, METRIC_CATEGORIES[focus])).fetchall()
    doc = fitz.open(path)
    if not 1 <= page_no <= doc.page_count:
        raise HTTPException(404, "No such page")
    page = doc[page_no - 1]
    for r in rows:
        for hit in page.search_for(r["narration"][:28])[:2]:
            box = fitz.Rect(page.rect.x0 + 30, hit.y0 - 2, page.rect.x1 - 30, hit.y1 + 2)
            page.draw_rect(box, color=(0.13, 0.32, 0.42), fill=(0.25, 0.49, 0.63), fill_opacity=0.24, width=0.8)
    png = page.get_pixmap(dpi=150).tobytes("png")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=60",
                                                          "X-Highlights": str(len(rows))})


# ---------- admin ----------

@app.get("/admin/metrics")
def admin_metrics(u=Depends(admin_user)):
    with db.connect() as c:
        return {
            "cases_by_status": c.execute("SELECT status, count(*) AS n FROM cases GROUP BY status").fetchall(),
            "steps": c.execute(
                "SELECT step, count(*) AS runs, round(avg(ms)) AS avg_ms, "
                "percentile_disc(0.95) WITHIN GROUP (ORDER BY ms) AS p95_ms, sum(tokens_in) AS tokens_in, "
                "sum(tokens_out) AS tokens_out, sum(calls) AS llm_calls, "
                "round(100.0 * avg(CASE WHEN ok THEN 0 ELSE 1 END), 1) AS fail_pct "
                "FROM step_runs WHERE at > now() - interval '30 days' GROUP BY step ORDER BY min(id)").fetchall(),
            "per_case": c.execute(
                "SELECT round(avg(total)) AS avg_ms, round(avg(tok)) AS avg_tokens FROM "
                "(SELECT case_id, sum(ms) AS total, sum(tokens_in + tokens_out) AS tok FROM step_runs "
                "WHERE at > now() - interval '30 days' GROUP BY case_id) t").fetchone(),
            "override_rate": c.execute(
                "SELECT round(100.0 * avg(CASE WHEN overrides <> '{}' THEN 1 ELSE 0 END), 1) AS pct "
                "FROM cases WHERE status IN ('ready', 'decided')").fetchone()["pct"],
            "officer_recategorised": c.execute(
                "SELECT count(*) AS n FROM transactions WHERE category_source = 'officer'").fetchone()["n"],
            "categories_by_source": c.execute(
                "SELECT category_source, count(*) AS n FROM transactions GROUP BY 1").fetchall(),
            "flags": c.execute(
                "SELECT f->>'code' AS code, count(*) AS n FROM cases, jsonb_array_elements(result->'flags') f "
                "GROUP BY 1 ORDER BY 2 DESC").fetchall(),
            "decisions": c.execute("SELECT decision, count(*) AS n FROM cases WHERE decision IS NOT NULL "
                                   "GROUP BY 1").fetchall(),
            "llm_available": llm.available(),
        }


@app.get("/admin/policy")
def get_policy(u=Depends(current_user)):
    with db.connect() as c:
        p = c.execute("SELECT rules, text, updated_at FROM policy WHERE id = 1").fetchone()
        p["chunks"] = c.execute("SELECT count(*) AS n, count(embedding) AS embedded FROM policy_chunks").fetchone()
        return p


class Policy(BaseModel):
    rules: dict[str, float]
    text: str = Field("", max_length=200_000)


@app.put("/admin/policy")
def put_policy(body: Policy, u=Depends(admin_user)):
    unknown = set(body.rules) - set(DEFAULT_RULES)
    if unknown:
        raise HTTPException(400, f"Unknown rules: {', '.join(sorted(unknown))}")
    parts = chunk(body.text)
    vectors = llm.embed(parts) if parts else None
    with db.connect() as c:
        c.execute("UPDATE policy SET rules = %s, text = %s, updated_at = now() WHERE id = 1", (db.J(body.rules), body.text))
        c.execute("DELETE FROM policy_chunks")
        for i, p in enumerate(parts):
            c.execute("INSERT INTO policy_chunks (text, embedding) VALUES (%s, %s::vector)",
                      (p, str(vectors[i]) if vectors else None))
        db.audit(c, None, u["id"], "policy_updated", {"rules": body.rules, "chunks": len(parts),
                                                      "embedded": bool(vectors)})
    return {"chunks": len(parts), "embedded": bool(vectors)}


@app.get("/admin/users")
def list_users(u=Depends(admin_user)):
    with db.connect() as c:
        return c.execute("SELECT id, email, role, created_at FROM users ORDER BY id").fetchall()


class NewUser(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=10, max_length=200)
    role: str = "officer"


@app.post("/admin/users")
def create_user(body: NewUser, u=Depends(admin_user)):
    if body.role not in ("officer", "admin"):
        raise HTTPException(400, "Role must be officer or admin")
    with db.connect() as c:
        if c.execute("SELECT 1 FROM users WHERE email = %s", (body.email.lower(),)).fetchone():
            raise HTTPException(409, "A user with that email exists")
        c.execute("INSERT INTO users (email, pw_hash, role) VALUES (%s, %s, %s)",
                  (body.email.lower(), hash_pw(body.password), body.role))
        db.audit(c, None, u["id"], "user_created", {"email": body.email.lower(), "role": body.role})
    return {"ok": True}
