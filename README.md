<p><img src="ui/public/logo.svg" alt="Fidelis logo" width="72"></p>

# Fidelis: AI pre-underwriting for Indian consumer loans

**Live showcase (read-only, synthetic data): https://fidelis-lilac.vercel.app**
**Full app on Render + Neon (uploads, decisions, live monitoring; synthetic data only): https://fidelis-ui.onrender.com**
(free plan: the first visit after 15 idle minutes takes about a minute)

Prepares consumer loan files for credit officers at small NBFCs, MFIs and co-operative banks.
It reads bank statements and the bureau report, computes income (salaried, or estimated for self-employed borrowers),
EMIs, FOIR and banking conduct,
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
                  Language model (optional): local Ollama or any OpenAI-compatible API
                  OCR (Tesseract) reads scanned statements before parsing
MCP server (read-only tools) ─► same database
```

## What is where

| Path | What |
|---|---|
| `parsers/` | PDF unlock, OCR for scanned pages, document classification, tamper signals, generic column-based statement parser with balance validation, bureau parser (pipe rows or labelled account blocks), salary slip, ITR and GST return parsers |
| `pipeline/` | LangGraph pipeline, rules-first categorisation with LLM fallback, metrics (income for salaried and self-employed borrowers, EMIs, FOIR, ABB, bounces), policy checks, memo with number verification, PII masking |
| `api/` | FastAPI app, Postgres schema, background worker (Postgres job queue), audit log, retention purge |
| `mcp_server/` | Read-only MCP tools: `list_cases`, `get_case_summary`, `recompute_foir`, `check_policy`, `list_red_flags` |
| `ui/` | Next.js app: landing page, case queue, case review with highlighted statement pages and clickable citations, overrides, decisions, evals, monitoring. Also builds as a static showcase (see below) |
| `evals/` | Synthetic statement and bureau generator with true values (salaried and self-employed), the eval runner (text, scanned and self-employed modes), `real.py` (diagnose real statements), `llm_check.py` (test the model connection) |
| `tests/` | 36 tests: core logic, self-employed income, income documents, bureau blocks, real-bank layouts, OCR and its balance repair, Langfuse payload, hosted-LLM provider, summary checks |
| `infra/` | Caddy config, encrypted backup script |

## Run locally

Needs Docker. Optional: [Ollama](https://ollama.com) for a local model, or a hosted API key (see "Choosing the language model").

    cp .env.example .env        # set POSTGRES_PASSWORD and BACKUP_PASSPHRASE
    docker compose up -d --build db api worker ui
    open http://localhost:3000  # demo mode: no login, 30 synthetic cases seeded on first start

Make test files to upload (fake people only):

    uv venv --python 3.13 .venv && uv pip install --python .venv/bin/python -r requirements.txt
    .venv/bin/python -m evals.synthetic --n 20 --out data/synthetic
    # each data/synthetic/case_XXX has statement.pdf, bureau.pdf and truth.json (password, true values)

With a local model (slower, better categories and a written summary), install Ollama natively, then
`ollama pull qwen2.5:7b && ollama pull nomic-embed-text`. The containers reach it at `host.docker.internal`.
On a server you can run it in compose instead: `OLLAMA_URL=http://ollama:11434` and `docker compose --profile llm up -d`.

Without a model, everything works in rules-only mode; the memo has no written summary and policy quotes use keyword search.

## Tests and evals

    .venv/bin/python -m pytest -q tests
    .venv/bin/python -m evals.run --n 30          # add --llm to include the language model
    .venv/bin/python -m evals.run --n 30 --scan   # every PDF turned into an image-only scan first, so OCR runs
    .venv/bin/python -m evals.run --n 30 --self-employed 0.5   # half the cases are self-employed business accounts
    .venv/bin/python -m evals.run --n 30 --self-employed 0.5 --scan   # both at once, with OCR
    .venv/bin/python -m evals.llm_check           # one tiny request; explains why a hosted model fails

Latest 30-case run with a hosted free model on: every field at 100% accuracy and every flag at 100% precision
and recall, about 16.7 s and 4.4k tokens per case (the free model may have been a fallback; see `WHAT_BROKE.md`).
Rules-only takes about 70 ms per case. On image-only scans (OCR on) the same 30 cases also score 100% on every field
and flag, at about 4 s per case; the tamper flag isn't scored there, since a scan has no producer or dates. That run
caught and fixed three OCR bugs (a bureau table split across lines hid late payments, "Iyer" read as "lyer" raised a
false name mismatch, and OCR ran twice per document); see `WHAT_BROKE.md`. CI runs a 10-case scan eval on every push.

Half self-employed (14 of 30 cases): every field and flag is also at 100%, including working out the income type from
the statement when it isn't declared. The truth for those cases uses the same income method, so this checks the code
against its own rules. It does not show that the 30% factor suits real businesses. With OCR on as well (`--self-employed
0.5 --scan`), the average balance field scores 96.7%: one case is off by Rs 10 on about Rs 12.4 lakh, from a balance OCR
read slightly wrong. That passes the 95% threshold and is not hidden.

With half the cases self-employed (14 of 30), every field and flag is also at 100%, including the income type being
worked out from the statement when it isn't declared. Their truth is the same income method applied to the generator's
business credits, so this checks the code against its own rules; it does not show the 30% factor is right for real
businesses. On scans, income, FOIR and flags hold; average balance missed once in 14 cases (0.03% off), where OCR dropped
two rows, and the pipeline raised its balance-mismatch flag.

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

## Deploy

**Showcase (no backend, free, no card):** the UI is built from recorded data and hosted on Vercel; see
"Static showcase" below.

**Full stack (always-on server):** one Linux VM with Docker and about 2 GB of RAM:

    git clone <your repo> /srv/fidelis && cd /srv/fidelis
    cp .env.example .env   # real values; COOKIE_SECURE=1; DOMAIN=your.domain; DEMO_MODE=0 for real use
    docker compose --profile prod up -d --build
    crontab -e             # 15 2 * * * cd /srv/fidelis && ./infra/backup.sh >> backups/backup.log 2>&1

Point your domain's DNS at the VM; Caddy gets the HTTPS certificate. Add an uptime check on
`https://your.domain/api/health`. Use a hosted model (`LLM_PROVIDER=openai`) or a 3B local model unless the VM has
the memory for a 7B one. Free VMs change often (Oracle's Always Free needs a card and was reported cut to
2 OCPU / 12 GB in 2026), so check current limits. The CI `deploy-vm` job is manual (Actions tab) and needs
`DEPLOY_HOST`, `DEPLOY_USER` and `DEPLOY_SSH_KEY` secrets.

**Full stack on Render + Neon (free, no card):** `render.yaml` defines two free Render web services, `fidelis-api`
and `fidelis-ui`. The database is Neon's free Postgres, which is permanent and has pgvector; Render's own free
Postgres is deleted after 30 days. The free plan shapes three choices:
- Render's free disk is wiped on every restart, so each uploaded PDF is also stored in Postgres (`documents.content`)
  and rewritten to disk when a page is first asked for.
- There are no free background workers, so `RUN_WORKER=1` runs the job queue in a thread of the API process.
- Free services sleep after 15 minutes idle; the first request after that takes about a minute. The queue stops
  while the API sleeps and carries on when it wakes.

1. Neon: create a project, then copy the **direct** connection string (not the pooled one, which can break the
   driver's prepared statements). It includes `sslmode=require`.
2. Render: New > Blueprint, pick this repository. When asked, paste the Neon string as `DATABASE_URL` with no line
   break after it, and the model id and key (`LLM_MODEL`, `LLM_API_KEY`) if you want written summaries. Leave the
   Langfuse keys empty or add them. Leave `API_URL` empty for now if you don't know the API's address yet.
3. Copy the API's address from the `fidelis-api` page (Render adds a suffix when a name is taken, so it may not be
   `fidelis-api.onrender.com`). Set it as `API_URL` on `fidelis-ui`, with no trailing slash, then redeploy the UI with
   the build cache cleared: the address is built into the UI. Check that `<ui address>/api/health` returns `ok`.
4. Open the `fidelis-ui` address. The first start creates the tables and seeds 30 synthetic cases, which takes a
   few minutes.

Policy quotes use keyword search here: vector search needs an embedding model, and embeddings come only from a local
Ollama. Demo mode has no login, so anyone with the link can upload, decide and reset; use synthetic files only.

## Tracing

Set `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` (and `LANGFUSE_HOST` if not Langfuse Cloud EU) and every analysis
sends one trace: a span per pipeline step with its duration, and a generation with token counts for each step that
called the model. Errors are marked on the failing step. Only step names, timings, tokens, document types and flag codes
are sent: no names, narrations or amounts. It uses Langfuse's ingestion API with the standard library, and a failed
send is logged and ignored. Without the keys nothing is sent; step timings and tokens still go to `step_runs` and the
Admin page. On Vercel, add both keys to the production environment.

## MCP

    {"mcpServers": {"fidelis": {"command": "/path/to/.venv/bin/python", "args": ["-m", "mcp_server.server"],
      "cwd": "/path/to/project", "env": {"DATABASE_URL": "postgresql://..."}}}}

## Not done yet

- Real bank layouts: the parser is generic (header + columns) and is only tested on synthetic statements.
  Test it against real, consented, masked statements from SBI, HDFC, ICICI, Axis and Kotak, then fix what breaks.
- Bureau reports: besides the synthetic one-line-per-account layout, the parser reads the labelled account blocks real
  reports use ("Account Type", "Member Name", "Account Status", "EMI Amount", DPD or payment history), with the label
  variants of CIBIL, Experian, CRIF High Mark and Equifax. Those labels come from public descriptions of the reports,
  not real ones; test against consented, masked samples from each bureau and add what they actually print.
- Income documents: salary slips, ITRs and GST returns (GSTR-3B or a monthly summary) are parsed by their labels.
  An ITR's total income replaces the self-employed estimate (one-twelfth a month). Slips and GST returns only
  cross-check the statement; a gap over 10% (slip) or 30% (GST, ITR turnover) raises "income document disagrees with
  statement". Form 16 and the ITR's schedules are not read, and the parsers are tested on synthetic documents only.
- OCR (Tesseract) reads scanned statements and flags them "Read by OCR", but it is only tested on synthetic scans.
  The hosted Try it page reads up to 3 scanned pages per run, to stay inside the function's time limit.
- Self-employed income is an estimate: a policy share (default 30%) of the median monthly business credits, with a
  stricter FOIR limit (45%), used when no ITR is uploaded. The 30% factor is a placeholder each lender should set. Business credits are told apart from loans, refunds and own-account
  transfers by narration rules, so unusual narrations can slip in or out.
- The Vercel showcase is the static UI plus one Python function, and its Monitoring page is a recorded snapshot. The
  full app runs on Render + Neon with live monitoring, but on free plans: it sleeps after 15 idle minutes, has 512 MB
  of memory (large OCR scans are untested there), and demo mode has no login. Its policy quotes use keyword search,
  because vector search needs an embedding model and embeddings come only from a local Ollama.
- The real-statement run (`python -m evals.real`) has not been done yet; results will go in `WHAT_BROKE.md`.
- Before real borrower data: an NDA, a data-processing agreement, and a check of current RBI digital-lending and DPDP requirements.

## Demo mode

`DEMO_MODE=1` (the default) turns off login and seeds 30 synthetic cases on first start, five of them already
decided. "Reset demo" on the dashboard (or `POST /demo/reset`) wipes and re-seeds. Anyone who can reach the site
can upload and decide cases, so never put real statements into a public demo. Set `DEMO_MODE=0` for real use;
login then uses `ADMIN_EMAIL` / `ADMIN_PASSWORD`.

## Testing on real statements

`python -m evals.real <folder-or-pdf> [--password X] [--pipeline]` reports, per file, whether the table was found,
how many rows were read, which transaction-looking lines were skipped and whether the running balance adds up.
Keep real files outside the repo, as they are personal data. Record what breaks in `WHAT_BROKE.md`.

## Choosing the language model

The model is optional; without it every number, check and flag still works.

| Mode | Set | Data leaves your machine? |
|---|---|---|
| Local (default) | `LLM_PROVIDER=ollama`, run Ollama with `qwen2.5:7b` | No |
| Hosted, free tier | `LLM_PROVIDER=openai`, `LLM_BASE_URL` (default OpenRouter), `LLM_MODEL`, optional `LLM_FALLBACK_MODELS` (comma-separated, OpenRouter only), and `LLM_API_KEY` exported in your shell | Yes |

Never put the key in a file or paste it in chat. Free models can go down: pick one served by more than one
provider and set a fallback. `python -m evals.llm_check` shows which model answered, or why none did.

Example for OpenRouter (free lists change often, so check https://openrouter.ai/models?q=free first): primary
`nvidia/nemotron-3.5-super-vl:free`, and `LLM_FALLBACK_MODELS=google/gemma-4-31b-it:free,meta/muse-ember-1.1:free`.
Those two come from other providers and support JSON output, which categorisation needs. OpenRouter tries them in order
when the first model errors or is rate-limited upstream. The free daily limit below is per account, not per model, so
fallbacks do not raise it; buying a small amount of credit does.

When the model doesn't answer, the Try it page says why instead of one generic message: rate-limited (the free daily or
per-minute cap), key or credit problem (HTTP 401, 402 or 403), model not found (HTTP 400 or 404: a wrong or retired model
id), timed out, or unavailable (anything else). It shows only that short reason, never the key, the prompt or the
provider's own text. The provider's status line is also in the API logs as `LLM unavailable: HTTP ...`.

Hosted free tiers are rate-limited (OpenRouter: 20 requests a minute, 50 a day until you buy credit) and may keep
or train on prompts, so use them with the synthetic demo only. Policy-text embeddings always stay local; without
them, policy quotes fall back to keyword search. Every model-written summary is fact-checked against the computed
numbers and dropped if anything doesn't match, which matters more with smaller free models.

## Static showcase (Vercel)

**Try it:** the site's `/try` page lets anyone upload a statement (and bureau report) and get the memo back. It runs
`pipeline/analyze.py` in a Vercel Python function (`ui/api/analyze.py`). Nothing is stored. When the production
environment has a hosted model key, uploads are labelled by the model and get a written summary; the summary is
dropped if any number in it doesn't match a computed value. If the model fails, the result is rules-only and the page
says so. Visitors choose how the applicant earns (salaried, self-employed, or read from the statement), and the page has
a self-employed sample (Aditya Reddy) as well as the salaried ones. Limits: 4 files, 4 MB, 30 pages per file. Scanned
PDFs are read by OCR too, up to 3 scanned pages in total: PyMuPDF has Tesseract built in and needs only the English data
file, which `ui/vendor.py` bundles. The same function is exposed by the full stack as `POST /analyze`.

**Deployment on Vercel:** production is `https://fidelis-lilac.vercel.app`, deployed by CI from `main`. Preview
deploys (one per pull request) are rules-only: the model key is set for production only, so previews don't use the
free daily quota. Vercel's own GitHub integration is disconnected, so CI is the only thing that deploys.

**CI/CD** (`.github/workflows/ci.yml`): every push and pull request runs the tests (with Tesseract), the 30-case
eval, a half self-employed eval, a scanned (OCR) eval, both UI builds and a smoke test of the Try it function, which
also uploads a scan and checks it is read by OCR. A pull request into `main` gets a Vercel preview deploy
with its link commented on the PR; a push to `main` deploys to production and then checks the live site. It needs one
repository secret, `VERCEL_TOKEN`. To deploy by hand instead: `cd ui && python3 vendor.py && npx vercel deploy --prod`
(Vercel only uploads `ui/`, so the pipeline is copied in first). The CI test jobs run the same checks you can run locally:
`pytest`, `evals.run`, and the two UI builds.

`ui/public/demo/` is a recording of the 30 demo cases, so the UI can be hosted with no backend. Build it with
`NEXT_PUBLIC_STATIC=1` (set in `ui/vercel.json`). To regenerate after changing the data:

```bash
docker compose run --rm --no-deps -v "$PWD/ui/public/demo:/out" -v "$PWD/api/export_static.py:/app/api/export_static.py:ro" api python -m api.export_static /out
```

`ui/public/evals-llm.json`, `evals-ocr.json` and `evals-selfemployed.json` are saved `python -m evals.run --n 30 --llm`,
`--scan` and `--self-employed 0.5` runs, shown with the rules-only run on the static Evals page.

The 30 demo cases carry model-written summaries, added without Docker or a database by
`LLM_PROVIDER=openai LLM_MODEL=... LLM_API_KEY=... .venv/bin/python -m api.regen_memos`. It keeps a summary only if every
number in it checks out, and skips cases that already have one.
The static site is read-only: uploads, decisions, overrides and policy edits need the full stack.
