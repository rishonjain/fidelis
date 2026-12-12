"""Open, unlock and read PDFs (with OCR for scans); classify documents."""
import os
import re

import fitz

EDIT_TOOLS = ("editor", "ilovepdf", "smallpdf", "sejda", "pdfescape", "foxit phantom", "nitro", "canva", "photoshop")


OCR_TAG = "ocr:tesseract"  # kept in the PDF keywords so later steps know the text came from OCR


class LockedPDF(Exception):
    pass


def needs_ocr(doc):
    return doc.page_count > 0 and sum(len(p.get_text().strip()) for p in doc) < 50 * doc.page_count


def was_ocr(doc):
    return OCR_TAG in (doc.metadata or {}).get("keywords", "")


TESSDATA_DIRS = ("/opt/homebrew/share/tessdata", "/usr/local/share/tessdata",  # Homebrew (Apple silicon, Intel)
                 "/usr/share/tesseract-ocr/5/tessdata", "/usr/share/tesseract-ocr/4.00/tessdata")  # Debian


def tessdata_dir():
    found = os.getenv("TESSDATA_PREFIX") or next((d for d in TESSDATA_DIRS if os.path.exists(f"{d}/eng.traineddata")), None)
    if not found:
        raise RuntimeError("Tesseract English data not found: install tesseract or set TESSDATA_PREFIX")
    return found


def ocr(doc, dpi=300):
    """Rebuild a scanned PDF with an invisible Tesseract text layer. Original metadata is kept so tamper
    checks still see the real producer and dates. Raises RuntimeError if Tesseract is not installed."""
    tessdata = tessdata_dir()
    out = fitz.open()
    for page in doc:
        pix = page.get_pixmap(dpi=dpi)
        out.insert_pdf(fitz.open("pdf", pix.pdfocr_tobytes(language="eng", tessdata=tessdata)))
    meta = dict(doc.metadata or {})
    meta["keywords"] = f"{meta.get('keywords') or ''} {OCR_TAG}".strip()
    out.set_metadata({k: v for k, v in meta.items() if k not in ("format", "encryption")})
    return out


def open_pdf(path, password=None, use_ocr=True):
    doc = fitz.open(path)
    if doc.needs_pass and not (password and doc.authenticate(password)):
        raise LockedPDF(path)
    return ocr(doc) if use_ocr and needs_ocr(doc) else doc


def save_unlocked(src, dst, password=None):
    """Write a decrypted copy so the password never needs to be stored. Returns page count."""
    doc = open_pdf(src, password)
    doc.save(dst, encryption=fitz.PDF_ENCRYPT_NONE)
    return doc.page_count


def lines(page, tol=3):
    """Words grouped into visual lines: [(y, [(x0, x1, text), ...]), ...] top to bottom."""
    out = []
    for x0, y0, x1, _y1, w, *_ in sorted(page.get_text("words"), key=lambda w: (round(w[1]), w[0])):
        if out and abs(out[-1][0] - y0) <= tol:
            out[-1][1].append((x0, x1, w))
        else:
            out.append((y0, [(x0, x1, w)]))
    return [(y, sorted(ws)) for y, ws in out]


def classify(doc):
    text = doc[0].get_text().upper() if doc.page_count else ""
    if "CREDIT INFORMATION REPORT" in text or re.search(r"CREDIT SCORE|CREDIT REPORT|CIBIL|EXPERIAN|EQUIFAX|CRIF", text):
        return "bureau_report"
    if re.search(r"STATEMENT OF ACCOUNT|ACCOUNT STATEMENT", text):
        return "bank_statement"
    if re.search(r"PAY ?SLIP|SALARY SLIP", text):
        return "salary_slip"
    if re.search(r"INCOME TAX RETURN|ITR-V\b|ASSESSMENT YEAR", text):
        return "itr"
    if re.search(r"GSTR-?\s?(1|3B)\b|GOODS AND SERVICES TAX", text):
        return "gst_return"
    return "unknown"


def tamper_signals(doc):
    m = doc.metadata or {}
    signals = []
    producer = f"{m.get('producer', '')} {m.get('creator', '')}".lower()
    if any(t in producer for t in EDIT_TOOLS):
        signals.append(f"made or edited with '{m.get('producer') or m.get('creator')}'")
    if m.get("modDate") and m.get("creationDate") and m["modDate"][:16] != m["creationDate"][:16]:
        signals.append("modified after it was created")
    return signals
