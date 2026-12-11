"""Dump the demo as static files, so the UI can be hosted without a backend (see ui/lib/api.ts, STATIC mode).

docker compose run --rm --no-deps -v "$PWD/ui/public/demo:/out" -v "$PWD/api/export_static.py:/app/api/export_static.py:ro" \
    api python -m api.export_static /out

Every GET the UI makes becomes one JSON file: the path with "/" turned into "-" ("/cases/5/audit" -> cases-5-audit.json).
Statement pages become JPEGs, and each transaction gets a `box` (percent of the page) so the UI can draw the
highlight itself instead of asking the server to render one.
"""
import json
import shutil
import sys
from pathlib import Path

import fitz
from fastapi.testclient import TestClient

from api import db
from api.main import app
from pipeline import llm

DPI, QUALITY = 110, 72


def name(path):
    return path.strip("/").replace("/", "-") + ".json"


def row_boxes(doc, rows):
    """Where each transaction sits on its page: k-th row with the same narration prefix <-> k-th match, top down."""
    seen = {}
    for r in sorted(rows, key=lambda r: (r["page"], r["idx"])):
        page = doc[r["page"] - 1]
        key = (r["page"], r["narration"][:28])
        k = seen[key] = seen.get(key, -1) + 1
        hits = sorted(page.search_for(r["narration"][:28]), key=lambda h: (h.y0, h.x0))
        if k < len(hits):
            h, w, ht = hits[k], page.rect.width, page.rect.height
            r["box"] = [round(30 / w * 100, 2), round((h.y0 - 2) / ht * 100, 2),
                        round((w - 60) / w * 100, 2), round((h.y1 - h.y0 + 4) / ht * 100, 2)]


def main(out):
    out = Path(out)
    for old in out.glob("*"):  # a clean export every time
        shutil.rmtree(old) if old.is_dir() else old.unlink()
    (out / "pages").mkdir(parents=True)
    (out / "pdfs").mkdir()
    with TestClient(app) as client, db.connect() as c:
        def get(path, **kw):
            r = client.get(path, **kw)
            r.raise_for_status()
            return r.json()

        def save(path, data):
            (out / name(path)).write_text(json.dumps(data, default=str, separators=(",", ":")))

        cases = get("/cases")
        save("/cases", cases)
        metrics = get("/admin/metrics")
        # a recording, not a live service: say which model (if any) the demo cases were processed with
        used = bool((metrics.get("per_case") or {}).get("avg_tokens"))
        model = f"{llm.MODEL} ({'local, Ollama' if llm.PROVIDER == 'ollama' else 'hosted'})" if used else None
        metrics.update(llm_available=used, recorded_with=model, static=True)
        save("/admin/metrics", metrics)
        stats = get("/stats")
        stats.update(llm=used, model=model, static=True)
        save("/stats", stats)
        save("/evals", get("/evals", params={"n": 30, "seed": 7}))  # rules-only; the model run is ui/public/evals-llm.json

        files = {d["id"]: d["path"] for d in c.execute("SELECT id, path FROM documents").fetchall()}
        for case in cases:
            cid = case["id"]
            detail, tx, audit = get(f"/cases/{cid}"), get(f"/cases/{cid}/transactions"), get(f"/cases/{cid}/audit")
            for d in detail["documents"]:
                pdf = fitz.open(files[d["id"]])
                for p in range(pdf.page_count):
                    pix = pdf[p].get_pixmap(dpi=DPI)
                    (out / "pages" / f"{d['id']}-{p + 1}.jpg").write_bytes(pix.tobytes("jpg", jpg_quality=QUALITY))
                shutil.copy(files[d["id"]], out / "pdfs" / f"{d['id']}.pdf")
                row_boxes(pdf, [r for r in tx["rows"] if r["doc_id"] == d["id"]])
            save(f"/cases/{cid}", detail)
            save(f"/cases/{cid}/transactions", tx)
            save(f"/cases/{cid}/audit", audit)
    mb = sum(f.stat().st_size for f in out.rglob("*") if f.is_file()) / 1e6
    print(f"exported {len(cases)} cases, {len(list(out.glob('pages/*')))} page images, {mb:.1f} MB -> {out}")


if __name__ == "__main__":
    main(sys.argv[1])
