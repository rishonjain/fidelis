# What broke

A running log of real failures: what I saw, why it happened, how it was fixed and what I would do differently.
Add to it whenever something breaks. The section at the bottom is for the first run on real bank statements.

## Pipeline and parsing

**Header matching would have read zero rows from an HDFC-style statement.**
- *Saw:* found by reading the parser before any real file existed, then reproduced with a test PDF. Headers such as
  "Withdrawal Amt." and "Closing Balance" were not recognised, so no table was found at all.
- *Why:* header words were matched exactly against a short alias list that I wrote to fit my own generator.
- *Fix:* match on prefix ("Withdrawal Amt." starts with "withdrawal") and on a trailing "balance". Test:
  `tests/test_real_layouts.py`.
- *Lesson:* a perfect score on data I generated myself says nothing about other banks' layouts.

**A row the parser could not read was silently dropped.**
- *Why:* rows without a readable balance were ignored, so income and EMIs could be understated with no sign of it.
- *Fix:* those lines are now collected, shown as an "Unread lines" red flag, and counted by `evals/real.py`.
- *Lesson:* if a parser skips something, it must say so.

**OCR could not find Tesseract even though it was installed.**
- *Saw:* "No tessdata specified and Tesseract is not installed" in the OCR tests, on a Mac with Tesseract 5.5.
- *Why:* PyMuPDF's own lookup does not check the Homebrew folder, and it raises instead of returning nothing.
- *Fix:* look in the standard Homebrew and Debian folders (or `TESSDATA_PREFIX`). The Docker image installs
  `tesseract-ocr-eng`.

**Scanned statements: late payments disappeared, a name flagged wrongly, and OCR ran twice.**
- *Saw:* the first `--scan` eval (every PDF turned into an image-only scan) scored 83% on max days past due and 86%
  precision on name mismatch, and took 8 s a case.
- *Why:* OCR read every value correctly but broke each bureau table row across several lines, and the parser expected one
  account per line, so "Max DPD 12m 30" was never matched and the score fell back to 0 (risk understated). Separately,
  it read the capital I in "Iyer" as a lowercase l. And the classify and parse steps each opened, and so OCR'd, every file.
- *Fix:* the bureau parser rejoins lines that OCR split before a "|"; name matching treats I and l as one letter; each PDF
  is opened once per run (8.1 s to 4.1 s a case). CI now runs a 10-case scan eval so this cannot regress quietly.
- *Lesson:* a perfect score on clean PDFs says nothing about scans. Test the input people will actually upload.

**Self-employed scans: OCR dropped digits from a balance, and one rejected edit check was almost silenced.**
- *Saw:* on scanned self-employed statements the average balance was off by 1 to 3% in 2 of 14 cases. One printed
  balance, "20,21,342.00", had been read as "342.00".
- *Why:* these accounts carry balances in the tens of lakhs, so a dropped digit moves the average. The running-balance
  check caught it and raised "balance mismatch", but the wrong balance still fed the average.
- *Fix:* on scans only, if one printed balance disagrees but the next row follows from the computed balance, the single
  cell is corrected and a "balance repaired" flag is raised. On a text PDF the same mismatch stays a high-severity error,
  because there it could be a real edit; a test pins that. A second case lost two whole rows to OCR and is still
  flagged, not repaired, as it should be.
- *Lesson:* a fix for OCR must not weaken the check that catches tampering. Scope it to the input that needs it.

**The app would have reported the LLM as online with no model installed.**
- *Why:* the health check only asked whether Ollama answered, not whether the chat model was pulled.
- *Fix:* `available()` now checks the model is in Ollama's list.

**The hosted model stopped answering mid-eval, and the log couldn't say why.**
- *Saw:* every call failed with "LLM unavailable: HTTPStatusError", and the run hung in retry waits until I stopped it.
- *Why:* the free `nvidia/nemotron-3.5-super-vl:free` endpoint had a single provider, and OpenRouter showed it
  down (0% uptime over 30 minutes). The log hid the status code because I had cut logging back to the error class
  to keep keys out of it, and three long retries per call turned a dead provider into a stall.
- *Fix:* log the HTTP status and the provider's short reason (never the key or the prompt); one short retry only;
  `LLM_FALLBACK_MODELS` lets OpenRouter switch to a backup model; `python -m evals.llm_check` explains a failure.
- *Lesson:* a free model with one provider is a single point of failure. Pick models served by more than one
  provider, and always configure a fallback.

**LangGraph refused to compile the pipeline.**
- *Saw:* "'metrics' is already being used as a state key".
- *Why:* a graph node cannot share a name with a state field.
- *Fix:* nodes are named after their functions (`compute_metrics`, `check_policy`, ...).

## Demo data and the interface

**The seeded demo approved a file with a cash-spike red flag.**
- *Why:* I hard-coded which cases would be decided instead of choosing from their results.
- *Fix:* decisions are now picked from each case's actual checks and flags, and "clean file" means no failing check
  and no high or medium flag. The dashboard label uses the same rule.

**Sections of the page were invisible.**
- *Saw:* the How it works steps rendered as blank space.
- *Why:* the entrance animation started at opacity 0; where animations did not advance, the content never appeared.
- *Fix:* the animation only moves position. Content is always visible.

**The Evals page showed "ms" with no number.**
- *Why:* the page read `avg_ms`; the API returns `avg_ms_per_case`. TypeScript could not catch it because the
  response is untyped.

**Metric cards said "Entered at upload" for numbers that had no source rows.**
- *Why:* the fallback text assumed the only metric without a source was the proposed EMI.
- *Fix:* only the proposed EMI says that; others say "No matching rows".

## Setup and delivery

- **Docker Compose failed without a `.env` file.** `env_file` was required. Fixed with `required: false`.
- **The CI deploy job had no manual trigger.** Added `workflow_dispatch`.
- **TypeScript build error: `pending` possibly null** in the transactions table. Fixed with an explicit check.
- **Docker daemon not running** when I first tried to bring the stack up. Started Docker Desktop.

**The Render UI was sending its API calls to a stranger's app.**
- *Saw:* the Render UI loaded, but `/api/health` returned FastAPI's "Not Found". `fidelis-api.onrender.com/openapi.json`
  listed one path, `/extraer_datos`: not this app.
- *Why:* `render.yaml` hard-coded `API_URL=https://fidelis-api.onrender.com`, assuming the service name would be its
  address. The name was taken, so Render gave the API a suffixed address, and the UI proxied every `/api` request,
  uploads included, to someone else's service.
- *Fix:* `API_URL` is now entered when the Blueprint is created (`sync: false`), not assumed, and the setup steps say
  to check `<ui address>/api/health` before using the site. Nothing was uploaded before it was caught.
- *Lesson:* never assume a public address from a name. Check that the thing answering is yours.

**The API would not start on Render: `invalid sslmode value: "require\n"`.**
- *Why:* the Neon connection string was pasted into Render with a trailing newline (my clipboard command kept it).
- *Fix:* the value was pasted again, and `api/db.py` now strips whitespace from `DATABASE_URL`.

## Known gaps (not yet broken in the wild)

- Scanned statements are read with Tesseract (English only). Tested on rasterised statements, not on real phone
  photos with glare, skew or handwriting. Every OCR-read statement carries a "Read by OCR" flag.
- Statements with a single amount column and a Dr/Cr marker are not handled.
- Rows whose date and amounts sit on different lines are reported as unread, not joined.
- 100% on the synthetic evals only shows the code agrees with its own generator.

## First run on real statements

Run: `python -m evals.real ~/real-statements --pipeline` (files stay outside the repo; delete them afterwards).

| Bank | Layout feature | Verdict | What failed | Fix |
|---|---|---|---|---|
| | | | | |
