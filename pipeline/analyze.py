"""Stateless one-shot run for the public "Try it" tool: PDFs in, result out. Nothing is stored.
The language model is used only if one is configured (LLM_PROVIDER/LLM_MODEL/LLM_API_KEY); narrations are
PII-masked before any call, and if the model fails the run falls back to rules-only."""
import os
import tempfile

import fitz

from parsers.pdf import needs_ocr, tessdata_dir
from pipeline import llm
from pipeline.graph import run_pipeline

MAX_FILES, MAX_BYTES, MAX_PAGES = 4, 4_000_000, 30  # 4 MB is also Vercel's request-body limit
MAX_SCAN_PAGES = 3  # two scanned pages took 57 s on Vercel (limit 120 s); 3 leaves room
KEYS = ("statements", "bureau", "income_docs", "metrics", "flags", "checks", "memo")


class BadInput(ValueError):
    """A problem the user can fix; the message is safe to show."""


def analyze(files, applicant, password=None):
    """files: [(filename, bytes)]. Returns the same result shape the case page uses."""
    if not files:
        raise BadInput("Add at least a bank statement PDF.")
    if len(files) > MAX_FILES or sum(len(b) for _, b in files) > MAX_BYTES:
        raise BadInput(f"Up to {MAX_FILES} PDFs and 4 MB in total.")
    with tempfile.TemporaryDirectory() as tmp:
        docs, scanned = [], 0
        for i, (name, data) in enumerate(files, 1):
            if not data.startswith(b"%PDF"):
                raise BadInput(f"{name} is not a PDF.")
            path = os.path.join(tmp, f"{i}.pdf")
            with open(path, "wb") as f:
                f.write(data)
            try:
                pdf = fitz.open(path)
            except Exception:
                raise BadInput(f"{name} could not be opened.") from None
            if pdf.needs_pass and not (password and pdf.authenticate(password)):
                raise BadInput(f"{name} is password-protected: enter its password.")
            if pdf.page_count > MAX_PAGES:
                raise BadInput(f"{name} has more than {MAX_PAGES} pages.")
            if needs_ocr(pdf):
                try:
                    tessdata_dir()
                except RuntimeError:
                    raise BadInput(f"{name} looks scanned, and OCR isn't available here.") from None
                scanned += pdf.page_count
                if scanned > MAX_SCAN_PAGES:
                    raise BadInput(f"Scanned PDFs are read page by page, so they're limited to {MAX_SCAN_PAGES} pages "
                                   "in total here. Upload fewer pages, or a text PDF.")
            docs.append({"doc_id": i, "path": path, "password": password or None})
        use_llm = llm.available()
        state, steps = run_pipeline(docs, applicant, use_llm=use_llm)
    out = {k: state[k] for k in KEYS}
    out["documents"] = [{"doc_id": d["doc_id"], "filename": files[d["doc_id"] - 1][0], "doc_type": d["doc_type"],
                         "pages": d["pages"], "tamper": d["tamper"]} for d in state["documents"]]
    out["transactions"] = len(state["rows"])
    tokens = sum(s["tokens_in"] + s["tokens_out"] for s in steps)
    out["llm"] = {"configured": use_llm, "used": tokens > 0, "tokens": tokens,
                  "model_labels": sum(r.get("category_source") == "llm" for r in state["rows"]),
                  "error": next((s["llm_error"] for s in steps if s.get("llm_error")), None)}  # why a call failed, if one did
    return out
