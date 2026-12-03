# DECISIONS

**Architecture.** One FastAPI service serves the API and the static dashboard (no login). Pipeline per lead:
save raw text → Groq extraction → Pydantic validation → *grounding* (any value not supported by the
raw text is nulled) → live MX + website checks → deterministic routing in `triage.py` → outbound webhook.
The LLM never picks the status. Storage is Supabase (Postgres, JSONB) behind a small store class; an in-memory
store is used only when no Supabase keys are set. Every step appends to a per-lead trace.

**1. Batch concurrency and rate limits.** CSV rows run as a background task behind one shared semaphore
(2 at a time) and a global minimum gap of 2.5 s between Groq calls, so a 50-row file cannot burst the LLM, DNS or
HTTP. Groq 429s honour `Retry-After`. Each row is retried up to 3 times, then marked FAILED with its error;
other rows keep going. The UI polls per-row status. A malformed row (wrong column count, bad source, empty
text) is rejected at parse time and never reaches the pipeline. If the server restarts mid-batch the batch
shows INTERRUPTED; re-uploading is safe because of dedup.

**2. Deduplication.** SHA-256 of the lower-cased, whitespace-normalised text, with a UNIQUE constraint in the
database, so UI, CSV and API submissions of the same message collapse into one lead (`duplicate_count`,
trace entry, HTTP 200 instead of 201). An in-process lock per hash stops two simultaneous identical requests
racing. Exception: if the earlier copy failed LLM extraction and is still NEEDS_REVIEW, resubmitting reprocesses it.
Trade-off: different wording of the same enquiry is not detected.

**3. LLM reliability.** Output is validated in code. Harmless type drift (budget as number, confidence as
"90%", null lists) is coerced before validation; wrong meaning (unknown intent) is rejected. On rejection the
retry sends the model its own bad reply plus the validation error (an identical prompt at temperature 0 just
repeats the mistake). After 3 attempts, or on timeout/401/empty reply, a safe fallback keeps only an email
literally present in the text and routes to NEEDS_REVIEW; the lead is never dropped.

**4. Security and input hardening.** Keys live only in server env vars. Request bodies are capped (50 KB JSON,
1 MB / 100 rows CSV), `raw_text` must be a non-empty string, and the model is told the text is untrusted data.
Website and webhook URLs go through an SSRF guard: http/https only, ports 80/443, no credentials, every resolved
IP must be public, re-checked on each redirect (max 5), 5 s timeouts, 200 KB body cap. The dashboard writes lead
text with `textContent` only, and CSV export neutralises formula cells.

**Real bug found and fixed.** A valid sales lead (Priya, two Gmail addresses, "$10,000") landed in NEEDS_REVIEW
with "extraction failed". Trace showed `budget: Input should be a valid string, input_value=10000`: the model
returned a number, my schema wanted a string, and all 3 retries were identical. Fixes: type-tolerant validators,
feedback-carrying retries, a prompt line forcing budget to be a string, budget checked by numeric value against
the text (so "$12k" matches "$12,000") and shown as the sender wrote it, and the fallback now prefers the
address after "reach me at". Regression tests cover it. The lead still correctly goes to review: both addresses
are free-mail and no company site is given, which the brief lists as NEEDS_REVIEW.

**With two more weeks.** Per-IP rate limiting and a spend cap on the open endpoints; pin DNS to the
validated IP to close the resolve-then-connect (rebinding) gap; a durable job queue instead of in-process
batches; fuzzy/semantic dedup; an eval set of labelled leads to track extraction and routing accuracy;
alerts on webhook failures with automatic backoff retries.
