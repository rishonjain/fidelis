"""Send one Langfuse trace per pipeline run: a span per step, and a generation for each step that called the model.

Off unless LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set (LANGFUSE_HOST defaults to Langfuse Cloud, EU).
Uses Langfuse's public ingestion API with the standard library, so there is no extra dependency. Only step names,
timings, token counts, flag codes and document types are sent: no names, narrations or amounts.
A failure to send is logged and ignored, so tracing can never break an analysis.
"""
import base64
import json
import logging
import os
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone

log = logging.getLogger("fidelis.tracing")


def enabled():
    return bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))


def payload(name, started, steps, metadata, model=None):
    """started: run start (UTC datetime). steps: the pipeline's step records, in run order."""
    iso = lambda t: t.isoformat().replace("+00:00", "Z")
    trace_id, t = str(uuid.uuid4()), started
    events = [{"id": str(uuid.uuid4()), "type": "trace-create", "timestamp": iso(started),
               "body": {"id": trace_id, "name": name, "timestamp": iso(started), "metadata": metadata,
                        "tags": ["fidelis"]}}]
    for s in steps:  # steps run one after another, so each starts where the last ended
        end = t + timedelta(milliseconds=s["ms"])
        body = {"id": str(uuid.uuid4()), "traceId": trace_id, "name": s["step"], "startTime": iso(t), "endTime": iso(end),
                "level": "DEFAULT" if s["ok"] else "ERROR", "statusMessage": s.get("error"),
                "metadata": {"calls": s["calls"]}}
        if s["calls"]:
            body.update(model=model, usage={"input": s["tokens_in"], "output": s["tokens_out"], "unit": "TOKENS"})
        events.append({"id": str(uuid.uuid4()), "type": "generation-create" if s["calls"] else "span-create",
                       "timestamp": iso(t), "body": body})
        t = end
    return {"batch": events}


def send(name, started, steps, metadata, model=None):
    if not enabled():
        return
    host = os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com").rstrip("/")
    auth = base64.b64encode(f"{os.environ['LANGFUSE_PUBLIC_KEY']}:{os.environ['LANGFUSE_SECRET_KEY']}".encode()).decode()
    req = urllib.request.Request(f"{host}/api/public/ingestion", method="POST",
                                 data=json.dumps(payload(name, started, steps, metadata, model)).encode(),
                                 headers={"Authorization": f"Basic {auth}", "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=3).close()
    except Exception as e:  # tracing is best-effort
        log.warning("Langfuse trace not sent: %s", type(e).__name__)


def now():
    return datetime.now(timezone.utc)
