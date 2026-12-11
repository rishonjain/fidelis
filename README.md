# Loan file prep (India, consumer loans)

Prepares consumer loan files for credit officers at small NBFCs, MFIs and co-operative banks.
It reads bank statements and the bureau report, computes income, EMIs, FOIR and banking conduct,
checks the lender's policy, flags risks, and drafts a memo where every number links to its source page.
**The system never approves or rejects. An officer decides and records a reason.**

```
Browser (Next.js) ─► Caddy (HTTPS) ─► Next.js ─/api─► FastAPI ─► Postgres + pgvector
                                                         │            ▲
                                                    queued case       │
                                                         ▼            │
                                    Worker: LangGraph pipeline ───────┘
                classify → parse → categorise → metrics → policy → memo
                                     │                        │
                               Ollama (local model, optional: rules-only without it)
MCP server (read-only tools) ─► same database
```

## What is where

| Path | What |
|---|---|
| `parsers/` | PDF unlock, document classification, tamper signals, generic column-based statement parser with balance validation, bureau parser |
| `pipeline/` | LangGraph pipeline, rules-first categorisation with LLM fallback, metrics (income, EMIs, FOIR, ABB, bounces), policy checks, memo with number verification, PII masking |
| `api/` | FastAPI app, Postgres schema, background worker (Postgres job queue), audit log, retention purge |
| `mcp_server/` | Read-only MCP tools: `list_cases`, `get_case_summary`, `recompute_foir`, `check_policy`, `list_red_flags` |
| `ui/` | Next.js app: cases, upload, case review with PDF viewer and clickable citations, overrides, decisions, admin (monitoring, policy, users) |
| `evals/` | Synthetic statement and bureau generator with true values, and the eval runner |
| `tests/` | Unit and end-to-end tests |
| `infra/` | Caddy config, encrypted backup script |

## Run locally

Needs Docker. Optional: [Ollama](https://ollama.com) for the local model.

    cp .env.example .env        # set POSTGRES_PASSWORD and BACKUP_PASSPHRASE
    docker compose up -d --build db api worker ui
    open http://localhost:3000  # demo mode: no login, 30 synthetic cases seeded on first start

Make test files to upload (fake people only):

    uv venv --python 3.13 .venv && uv pip install --python .venv/bin/python -r requirements.txt
    .venv/bin/python -m evals.synthetic --n 20 --out data/synthetic
    # each data/synthetic/case_XXX has statement.pdf, bureau.pdf and truth.json (password, true values)

With the local model (slower, better categories and a written summary):

    docker compose --profile llm up -d
    docker compose exec ollama ollama pull qwen2.5:7b
    docker compose exec ollama ollama pull nomic-embed-text

Without it, everything works in rules-only mode; the memo has no written summary and policy quotes use keyword search.

## Tests and evals

    .venv/bin/python -m pytest -q tests
    .venv/bin/python -m evals.run --n 30          # add --llm to include the local model

The eval fails (exit 1) if any field drops below 95% accuracy or any flag below 90% precision or recall.
CI runs both on every push (`.github/workflows/ci.yml`).
Synthetic data is written by the same author as the parser, so 100% here does not mean 100% on real statements.
Build the real eval set from a lender's already-decided files, with their consent.

## Guardrails

- Arithmetic and policy checks are Python. The LLM only labels transactions the rules can't, and writes an optional summary.
- The summary is dropped if any number in it doesn't match a computed value, or it uses decision or protected-attribute words.
- LLM labels are checked against a fixed list; narrations are sent as data with PII masked (PAN, Aadhaar, phone, account, email).
- Logs are PII-masked. No gender, religion, caste, age or marital status is extracted or used.
- PDF passwords are used once to unlock and never stored.
- Cost cap: at most 5 LLM calls per case for categorisation.
- Every view, edit, override and decision is in the audit log. Decided cases are locked.
- Borrower files and transactions are deleted `RETENTION_DAYS` after a decision.

## Deploy (always-on server)

On one Linux VM (for example Oracle Cloud Always Free, Indian region) with Docker:

    git clone <your repo> /srv/loan-prep && cd /srv/loan-prep
    cp .env.example .env   # real values; COOKIE_SECURE=1; DOMAIN=your.domain
    docker compose --profile prod --profile llm up -d --build
    crontab -e             # 15 2 * * * cd /srv/loan-prep && ./infra/backup.sh >> backups/backup.log 2>&1

Point your domain's DNS at the VM; Caddy gets the HTTPS certificate. Add an uptime check (for example
UptimeRobot) on `https://your.domain/api/health`. The CI `deploy` job is manual (Actions tab) and needs
`DEPLOY_HOST`, `DEPLOY_USER` and `DEPLOY_SSH_KEY` secrets.

Check the current free-tier limits first: in 2026 users reported Oracle cutting Always Free Ampere A1 to
2 OCPU / 12 GB, which is tight for a 7–8B model plus the app. If so, use a 3B model or run Ollama elsewhere
(set `OLLAMA_URL`).

## MCP

    {"mcpServers": {"loan-prep": {"command": "/path/to/.venv/bin/python", "args": ["-m", "mcp_server.server"],
      "cwd": "/path/to/project", "env": {"DATABASE_URL": "postgresql://..."}}}}

## Not done yet

- Real bank layouts: the parser is generic (header + columns) and is only tested on synthetic statements.
  Test it against real, consented, masked statements from SBI, HDFC, ICICI, Axis and Kotak, then fix what breaks.
- Bureau parsing reads the synthetic layout only. Real CIBIL, Experian, CRIF and Equifax reports each need a parser.
- Salary slips and ITR or Form 16 are classified but not parsed.
- Scanned (image-only) PDFs need OCR, which isn't wired in yet.
- Tracing UI (Langfuse) is not included; step timings and token counts are in `step_runs` and the Admin page.
- Before real borrower data: an NDA, a data-processing agreement, and a check of current RBI digital-lending and DPDP requirements.

## Demo mode

`DEMO_MODE=1` (the default) turns off login and seeds 30 synthetic cases on first start, five of them already
decided. "Reset demo" on the dashboard (or `POST /demo/reset`) wipes and re-seeds. Anyone who can reach the site
can upload and decide cases, so never put real statements into a public demo. Set `DEMO_MODE=0` for real use;
login then uses `ADMIN_EMAIL` / `ADMIN_PASSWORD`.

UI design: Figma file "Underwriting Copilot — Showcase UI" (Dashboard and Case review frames).

## Testing on real statements

`python -m evals.real <folder-or-pdf> [--password X] [--pipeline]` reports, per file, whether the table was found,
how many rows were read, which transaction-looking lines were skipped and whether the running balance adds up.
Keep real files outside the repo, as they are personal data. Record what breaks in `WHAT_BROKE.md`.

## Choosing the language model

The model is optional; without it every number, check and flag still works.

| Mode | Set | Data leaves your machine? |
|---|---|---|
| Local (default) | `LLM_PROVIDER=ollama`, run Ollama with `qwen2.5:7b` | No |
| Hosted, free tier | `LLM_PROVIDER=openai`, `LLM_BASE_URL`, `LLM_MODEL`, and `LLM_API_KEY` exported in your shell | Yes |

Hosted free tiers are rate-limited (OpenRouter: 20 requests a minute, 50 a day until you buy credit) and may keep
or train on prompts, so use them with the synthetic demo only. Policy-text embeddings always stay local; without
them, policy quotes fall back to keyword search. Every model-written summary is fact-checked against the computed
numbers and dropped if anything doesn't match, which matters more with smaller free models.

## Static showcase (Vercel)

`ui/public/demo/` is a recording of the 30 demo cases, so the UI can be hosted with no backend. Build it with
`NEXT_PUBLIC_STATIC=1` (set in `ui/vercel.json`). To regenerate after changing the data:

```bash
docker compose run --rm --no-deps -v "$PWD/ui/public/demo:/out" -v "$PWD/api/export_static.py:/app/api/export_static.py:ro" api python -m api.export_static /out
```

`ui/public/evals-llm.json` is a saved `python -m evals.run --n 30 --llm --report ...` run, shown on the static Evals page.
