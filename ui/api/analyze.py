"""Vercel function behind the site's "Try it" page. Stateless: reads the upload, runs the pipeline in memory
(with the language model if one is configured, and OCR for scans) and returns JSON. No storage, no logging of
file contents. The pipeline code and OCR language data are copied into _core/ by ui/vendor.py before every deploy."""
import json
import os
import sys
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "_core"), os.path.dirname(os.path.dirname(HERE))]  # deployed copy, then repo root
TESSDATA = os.path.join(HERE, "_core", "tessdata")
if os.path.exists(os.path.join(TESSDATA, "eng.traineddata")):
    os.environ.setdefault("TESSDATA_PREFIX", TESSDATA)  # PyMuPDF's built-in OCR needs only this file

from pipeline.analyze import MAX_BYTES, BadInput, analyze  # noqa: E402


def read_form(ctype, body):
    """multipart/form-data -> ({field: text}, [(filename, bytes)])"""
    msg = BytesParser(policy=default).parsebytes(b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + body)
    fields, files = {}, []
    for part in msg.iter_parts():
        key, payload = part.get_param("name", header="content-disposition"), part.get_payload(decode=True) or b""
        if part.get_filename():
            files.append((os.path.basename(part.get_filename())[:120], payload))
        elif key:
            fields[key] = payload.decode("utf-8", "replace")
    return fields, files


class handler(BaseHTTPRequestHandler):
    def reply(self, code, data):
        out = json.dumps(data, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BYTES + 200_000:
                return self.reply(413, {"detail": "Files are too large: up to 4 MB in total."})
            fields, files = read_form(self.headers.get("Content-Type", ""), self.rfile.read(n))
            applicant = {"name": fields.get("name", "").strip()[:120], "employer": fields.get("employer", "").strip()[:120],
                         "proposed_emi": max(0.0, min(float(fields.get("emi") or 0), 10_000_000)),
                         "income_type": fields.get("income_type") if fields.get("income_type") in ("salaried", "self_employed") else None}
            self.reply(200, analyze(files, applicant, fields.get("password") or None))
        except BadInput as e:
            self.reply(400, {"detail": str(e)})
        except Exception as e:  # the message could quote file text, so only the type goes out
            self.reply(500, {"detail": f"Could not read these files ({type(e).__name__}). Check they are real bank statement and bureau PDFs."})
