"""Postgres access, schema setup, recompute after edits, and the policy retriever."""
import json
import logging
import os
import threading
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from api.auth import hash_pw
from pipeline import llm
from pipeline.graph import analyse
from pipeline.policy import DEFAULT_RULES

DSN = os.getenv("DATABASE_URL", "postgresql://underwrite:change-me@localhost:5432/underwrite").strip()  # pasted values often carry a newline
DATA_DIR = Path(os.getenv("DATA_DIR", "data/app"))
log = logging.getLogger(__name__)


_pool = None
_pool_lock = threading.Lock()


def connect():
    """A pooled connection, used as `with connect() as c:`. A new connection costs several network round trips
    (TCP, TLS, login), seconds when the database is in another region, so connections are kept and reused.
    A connection the server closed while idle (Neon suspends idle compute) is dropped and replaced on checkout."""
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                _pool = ConnectionPool(DSN, min_size=1, max_size=6, max_lifetime=1800, check=ConnectionPool.check_connection,
                                       kwargs={"row_factory": dict_row, "autocommit": True}, open=True)
    return _pool.connection()


def close():
    """Close the pool at shutdown so the process exits at once instead of waiting for its worker threads."""
    if _pool is not None:
        _pool.close()


def local_path(c, d):
    """d: a documents row with id, case_id and path. Returns the PDF's path on this machine, rewriting it from the
    database copy when the disk was wiped (Render's free plan loses its disk on every restart); None if purged."""
    if d.get("path") and os.path.exists(d["path"]):
        return d["path"]
    row = c.execute("SELECT content FROM documents WHERE id = %s", (d["id"],)).fetchone()
    if not row or row["content"] is None:
        return None
    p = DATA_DIR / "files" / str(d["case_id"]) / f"{d['id']}.pdf"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(row["content"])
    return str(p)


def J(obj):
    return Jsonb(obj, dumps=lambda o: json.dumps(o, default=str))


def init():
    with connect() as c:
        c.execute((Path(__file__).parent / "schema.sql").read_text())
        c.execute("INSERT INTO policy (id, rules) VALUES (1, %s) ON CONFLICT DO NOTHING", (J(DEFAULT_RULES),))
        email, pw = os.getenv("ADMIN_EMAIL"), os.getenv("ADMIN_PASSWORD")
        if email and pw and not c.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            c.execute("INSERT INTO users (email, pw_hash, role) VALUES (%s, %s, 'admin')", (email.lower(), hash_pw(pw)))
            log.info("created first admin user")


DEMO_MODE = os.getenv("DEMO_MODE", "0") == "1"
DEMO_EMAIL = "demo@showcase.local"


def demo_user(c):
    """The single user behind every request in demo mode (no login). Has no usable password."""
    u = c.execute("SELECT id, email, role FROM users WHERE email = %s", (DEMO_EMAIL,)).fetchone()
    if not u:
        u = c.execute("INSERT INTO users (email, pw_hash, role) VALUES (%s, %s, 'admin') RETURNING id, email, role",
                      (DEMO_EMAIL, hash_pw(os.urandom(24).hex()))).fetchone()
    return u


def audit(c, case_id, user_id, action, detail=None):
    c.execute("INSERT INTO audit (case_id, user_id, action, detail) VALUES (%s, %s, %s, %s)",
              (case_id, user_id, action, J(detail or {})))


def make_retriever(c):
    """Returns retrieve(query) -> policy quote, or None when no policy text is loaded."""
    if not c.execute("SELECT 1 FROM policy_chunks LIMIT 1").fetchone():
        return None
    cache = {}

    def retrieve(query):
        if query not in cache:
            vec = llm.embed([query])
            row = None
            if vec:
                row = c.execute("SELECT text FROM policy_chunks WHERE embedding IS NOT NULL "
                                "ORDER BY embedding <=> %s::vector LIMIT 1", (str(vec[0]),)).fetchone()
            if not row:  # no embeddings available: plain keyword match
                row = c.execute("SELECT text FROM policy_chunks WHERE text ILIKE %s LIMIT 1",
                                (f"%{query.split()[0]}%",)).fetchone()
            cache[query] = row["text"][:500] if row else None
        return cache[query]
    return retrieve


def case_rows(c, case_id):
    rows = c.execute("SELECT * FROM transactions WHERE case_id = %s ORDER BY doc_id, idx", (case_id,)).fetchall()
    for r in rows:
        for k in ("debit", "credit", "balance"):
            r[k] = float(r[k])
    return rows


def recompute(c, case_id):
    """Re-run numbers, checks and memo from stored data (after a category edit or override)."""
    case = c.execute("SELECT * FROM cases WHERE id = %s", (case_id,)).fetchone()
    res = case["result"]
    rules = c.execute("SELECT rules FROM policy WHERE id = 1").fetchone()["rules"]
    applicant = {"name": case["applicant_name"], "employer": case["declared_employer"],
                 "proposed_emi": float(case["proposed_emi"]), "income_type": case.get("income_type")}
    statements = {int(k): v for k, v in res["statements"].items()}
    out = analyse(case_rows(c, case_id), statements, res["bureau"], applicant, rules, case["overrides"],
                  make_retriever(c), res.get("memo"), res.get("income_docs"))
    c.execute("UPDATE cases SET result = %s, updated_at = now() WHERE id = %s", (J({**res, **out}), case_id))
