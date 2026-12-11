"""Write model summaries into the recorded demo cases (ui/public/demo), with no database or Docker.

LLM_PROVIDER=openai LLM_MODEL=... LLM_API_KEY=... .venv/bin/python -m api.regen_memos [demo_dir]

Reads each cases-<id>.json, asks the model for the summary from the stored facts, and keeps it only if every number
checks out (pipeline.memo.verify). Cases that already have a verified summary are skipped, so it can be re-run
after a rate limit. Uses synthetic data only: the facts go to the hosted model.
"""
import json
import re
import sys
import time
from pathlib import Path

from pipeline import llm, memo

DEMO = Path(sys.argv[1] if len(sys.argv) > 1 else "ui/public/demo")
GAP = 4  # seconds between calls, to stay under the free tier's per-minute limit


def main():
    if not llm.available():
        sys.exit("No model configured: set LLM_PROVIDER=openai, LLM_MODEL and LLM_API_KEY (see evals.llm_check).")
    files = sorted((f for f in DEMO.glob("cases-*.json") if re.fullmatch(r"cases-\d+\.json", f.name)),
                   key=lambda f: int(f.stem.split("-")[1]))
    done = tokens = calls = 0
    for f in files:
        case = json.loads(f.read_text())
        r = case["result"]
        if r["memo"].get("narrative_status") == "verified":
            done += 1
            continue
        applicant = {"name": case["applicant_name"], "employer": case["declared_employer"]}
        text, status, problems, usage = memo.narrative(r["metrics"], r["checks"], r["flags"], True)
        calls += usage["calls"]
        tokens += usage["tokens_in"] + usage["tokens_out"]
        print(f"{f.stem}: {status}" + (f" ({problems[0]})" if problems else ""), flush=True)
        if status == "verified":
            r["memo"] = memo.build(applicant, r["metrics"], r["checks"], r["flags"], text, status, problems)
            f.write_text(json.dumps(case, default=str, separators=(",", ":")))
            done += 1
        time.sleep(GAP)
    print(f"{done}/{len(files)} cases have a verified summary; {calls} calls, {tokens} tokens")
    if done == len(files):  # let the site say the demo was processed with a model
        for name, patch in (("stats.json", {"llm": True}),
                            ("admin-metrics.json", {"llm_available": True,
                                                    "recorded_with": "a hosted free model (OpenRouter)"})):
            p = DEMO / name
            d = json.loads(p.read_text())
            d.update(patch)
            p.write_text(json.dumps(d, default=str, separators=(",", ":")))


main()
