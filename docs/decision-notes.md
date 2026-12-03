# Notes to help you write DECISIONS.md (rewrite in your own words)
- Batches: max 100 rows, 2 at a time, 2.5 s between LLM calls, retry on 429; status per row.
  Limit: a server restart interrupts a batch.
- Duplicates: hash of lowercased, space-normalised text, unique in the database. Failed
  extractions are retried on resubmission. Trade-off: near-duplicates are not caught.
- LLM reliability: JSON mode, Pydantic validation, 3 attempts, safe fallback to NEEDS_REVIEW,
  raw text saved before any call.
- Security: keys only in environment variables, size limits, SSRF guard on website and webhook
  URLs, CSV formula protection. Limits: DNS rebinding is not fully blocked; no login (required
  by the assignment), so anyone can read leads and change the webhook URL.
- Real bug and next two weeks: write what YOU met while running it, and what you would harden.
