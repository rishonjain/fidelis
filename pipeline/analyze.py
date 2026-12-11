"""Stateless one-shot run for the public "Try it" tool: PDFs in, result out. Nothing is stored, and the
language model is never called, so an uploaded file goes nowhere but this process's temp folder."""
import os
import tempfile

import fitz

from parsers.pdf import needs_ocr, tessdata_dir
from pipeline.graph import run_pipeline

MAX_FILES, MAX_BYTES, MAX_PAGES = 4, 4_000_000, 30  # 4 MB is also Vercel's request-body limit
KEYS = ("statements", "bureau", "metrics", "flags", "checks", "memo")


class BadInput(ValueError):
    """A problem the user can fix; the message is safe to show."""


def analyze(files, applicant, password=None):
    """files: [(filename, bytes)]. Returns the same result shape the case page uses."""
    if not files:
        raise BadInput("Add at least a bank statement PDF.")
    if len(files) > MAX_FILES or sum(len(b) for _, b in files) > MAX_BYTES:
        raise BadInput(f"Up to {MAX_FILES} PDFs and 4 MB in total.")
    with tempfile.TemporaryDirectory() as tmp:
        docs = []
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
                    raise BadInput(f"{name} looks scanned. Reading scans needs OCR, which this hosted tool doesn't run; "
                                   "use the full stack.") from None
            docs.append({"doc_id": i, "path": path, "password": password or None})
        state, _ = run_pipeline(docs, applicant, use_llm=False)
    out = {k: state[k] for k in KEYS}
    out["documents"] = [{"doc_id": d["doc_id"], "filename": files[d["doc_id"] - 1][0], "doc_type": d["doc_type"],
                         "pages": d["pages"], "tamper": d["tamper"]} for d in state["documents"]]
    out["transactions"] = len(state["rows"])
    return out
