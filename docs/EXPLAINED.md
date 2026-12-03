# The project explained

## 0. Is it done?
The code is written. The project is NOT finished: it must be run with the real libraries, fixed
where it fails, pushed to GitHub, deployed, tested live, and documented in DECISIONS.md.

## 1. Journey of one lead
Browser or webhook -> main.py -> models.py (is the request valid?) -> pipeline.py (save raw text,
spot duplicates) -> llm.py (ask Groq) -> parsing.py (check the answer) -> enrich.py (DNS and
website) -> triage.py (decide) -> db.py (save) -> webhook.py (deliver) -> app.js (show).

Read the files in the order below.

## 2. Big choices
| Choice | Why | Alternative, and its trade-off |
|---|---|---|
| Python + FastAPI | Readable, built-in validation and /docs page | Node/Express or Next.js: one language with the frontend, but more setup choices |
| Supabase (Postgres) | Free, real unique constraint for duplicates | SQLite: simpler, but Render's free disk is wiped. MongoDB: also fine |
| Supabase over plain HTTP | Few libraries, you can see each request | Official SDK or SQLAlchemy: more features, more to learn |
| Lead stored as one JSON column | Easy to change while building | One column per field: better searching and reporting |
| Render | Normal always-running process, so background CSV work is possible | Vercel serverless: time limits break long batches |
| Groq, gpt-oss-20b | Free and fast; model changeable by environment variable | Gemini or OpenRouter |
| Plain HTML/CSS/JS | No build step, one deployment, same address as the API | React: better for a growing UI, needs a build |
| Background task for CSV | No extra service | Redis queue with worker: survives restarts, costs complexity |

## 3. Backend files
**config.py** reads settings and limits from the environment. Chosen over writing keys in code,
which would leak them on GitHub.

**models.py** describes valid data using Pydantic. `StrictStr` rejects a number as raw_text
instead of silently converting it. Manual `if` checks would be longer and easier to get wrong.

**util.py** has the time stamp, the duplicate fingerprint (`content_hash`) and `csv_safe`, which
stops a lead such as `=HYPERLINK(...)` running as a spreadsheet formula.

**parsing.py** finds the JSON in the model reply, validates it, then `ground` deletes any value
not supported by the raw text. A prompt saying "do not invent" alone is not a guarantee.
Trade-off: a correct but reworded value (budget "8000" for "eight thousand") is dropped.

**llm.py** sends the prompt, waits between calls, retries up to 3 times, stops early on a wrong
key, and returns a safe fallback. The raw text is sent separately from instructions to reduce
prompt injection (this reduces the risk, it does not remove it).

**security.py** blocks website and webhook addresses that resolve to private networks (SSRF).
A list of banned words such as "localhost" would be easy to bypass.

**enrich.py** does a live MX lookup and fetches the website with a 5 second limit, checks every
redirect, and reads at most about 200 KB. Failures are recorded, not raised.

**triage.py** holds the rules, in order: gibberish -> rejected; LLM failed -> review; spam ->
rejected; nothing actionable -> rejected; then auto-qualify only if sales or partnership,
confidence at least 0.75, an email exists, and there is a verified business email domain or a
live website. Your choice: a Gmail sender with a live company website is auto-qualified.
Risk: anyone can mention a famous website in a Gmail message. Review would be safer.

**db.py** has two stores with the same functions: memory (for testing) and Supabase.

**webhook.py** posts the lead, shapes the message for Slack or Discord, and logs each attempt.
Retry is manual, as the assignment asks; automatic retry is an improvement.

**pipeline.py** joins the steps. It saves before calling the LLM so nothing is lost. A lock plus
a unique fingerprint handles double submission. Matching exact normalised text is predictable;
matching by email would wrongly merge two different requests from one person.

**csv_input.py** rejects an unusable file but marks single bad rows as failed.

**batch.py** runs 2 rows at a time, repeats a crashed row up to two more times, and records progress. All rows at once would hit
the free rate limit. A restart interrupts the batch.

**main.py** defines the URLs and error messages, and serves the dashboard. `claim` ensures two
Approve clicks cannot both send the webhook. `/api/ingest` reads the body by hand to control
the 400 error messages.

**__init__.py** is empty and marks `app` as a package.

## 4. Frontend files
**index.html** defines the lead inbox, status counts, searchable lead queue, and dialogs for new
leads, CSV imports, webhook settings, and lead details.

**styles.css** defines the shared colours, responsive layout, and component styles.

**app.js** calls the API with `fetch`, polls batch progress, and renders queue and detail updates.
It inserts lead data as text so that messages display as written.

## 5. Other files
**requirements.txt** libraries. **.env.example** settings template. **schema.sql** tables, with
row level security so the public cannot read them directly. **sample_leads.csv** test data.
**tests/test_core.py** checks validation, grounding, routing, CSV and URL blocking;
**conftest.py** lets tests find the code. **render.yaml** deployment. **.gitignore** protects
`.env`. **README.md** setup. **HANDOFF.md** only for continuing in another chat; it is not
required by the assignment and you may keep it out of GitHub (then remove it from the git
commands). **decision-notes.md** raw material for your DECISIONS.md.

## 6. Making it more realistic
Do first (needed): run it, test the assignment's sample inputs, deploy, write DECISIONS.md.

Then, in order of value:
1. Re-run enrichment when a reviewer edits the email or domain.
2. Check that the website belongs to the sender (company name appears in the page title).
3. Automatic webhook retries with growing delays, and a signature header.
4. Resume interrupted CSV batches after a restart.
5. Search, paging and counts on the dashboard (it currently loads up to 1000 leads).
6. Limit requests per visitor, protecting your free LLM quota.
7. Reviewer notes, and who changed what.
8. A set of example messages with expected results, to measure extraction accuracy.
9. In a real company: add login. The assignment forbids it here.
