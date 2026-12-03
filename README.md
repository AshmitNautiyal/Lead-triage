# Messy Lead Intake & Triage Pipeline

Backend: Python (FastAPI) · Database: Supabase · Host: Render · LLM: Groq

## Flow
input -> save raw -> LLM extract -> validate and remove invented values -> DNS/website checks
-> rules decide status -> webhook

## Folders and files
| File | What it is for |
|---|---|
| `DECISIONS.md` | Architecture, the four design decisions, a real bug, next steps |
| `.gitignore` | Stops secrets (`.env`) and junk from reaching GitHub |
| `render.yaml` | Tells Render how to build and start the app |
| `backend/requirements.txt` | List of Python libraries |
| `backend/.env.example` | Template for your secret settings |
| `backend/schema.sql` | Creates the database tables in Supabase |
| `backend/sample_leads.csv` | Test file with 3 good rows and 2 bad rows |
| `backend/app/__init__.py` | Empty; marks the folder as Python code |
| `backend/app/config.py` | Settings and limits |
| `backend/app/models.py` | Allowed shape of requests and lead data |
| `backend/app/parsing.py` | Checks the LLM reply and removes invented values |
| `backend/app/llm.py` | Calls Groq with retries and rate limiting |
| `backend/app/security.py` | Blocks unsafe URLs (SSRF) |
| `backend/app/enrich.py` | Live MX and website checks |
| `backend/app/triage.py` | Routing rules |
| `backend/app/db.py` | Saves and reads data |
| `backend/app/webhook.py` | Sends qualified leads out, logs attempts |
| `backend/app/util.py` | Small helpers |
| `backend/app/extract_utils.py` | Email picking and budget (money) parsing |
| `backend/app/pipeline.py` | Joins all steps; handles duplicates |
| `backend/app/csv_input.py` | Reads and validates CSV files |
| `backend/app/batch.py` | Processes CSV rows in the background |
| `backend/app/main.py` | All API URLs |
| `backend/tests/` | Automatic tests |
| `frontend/index.html` | Page structure of the dashboard |
| `frontend/styles.css` | Responsive dashboard, forms, and lead details |
| `frontend/app.js` | Calls the API and draws the results |
| `docs/EXPLAINED.md` | Every file and design choice explained |

## Step 1: run on your computer
Install Python 3.12 (tick "Add to PATH" on Windows) and Git. Unzip the project, open a terminal in `backend`:

    python -m venv .venv
    .venv\Scripts\activate          (Mac/Linux: source .venv/bin/activate)
    pip install -r requirements.txt
    copy .env.example .env          (Mac/Linux: cp .env.example .env)
    python -m pytest
    uvicorn app.main:app --reload

Open http://localhost:8000 for the dashboard, or http://localhost:8000/docs to try each API URL.

## Step 2: Groq key
Create a key at https://console.groq.com/keys and put it after `GROQ_API_KEY=` in `.env`. Restart the server.

## Step 3: Supabase
1. Create a free project at https://supabase.com.
2. SQL Editor: paste all of `schema.sql`, press Run.
3. Copy the Project URL into `SUPABASE_URL` and the **secret** (or `service_role`) key into `SUPABASE_KEY`.
   Never use this key in frontend code.
4. Restart; `/health` should show `"storage": "supabase"`.

## Step 4: GitHub, with real incremental history
Create an empty public repository on github.com. In the project's top folder run each group
after you have read and understood those files:

    git init
    git branch -M main
    git add .gitignore README.md DECISIONS.md
    git commit -m "Add project docs and gitignore"
    git add backend/requirements.txt backend/.env.example backend/schema.sql backend/app/__init__.py backend/app/config.py backend/app/models.py backend/app/util.py backend/app/extract_utils.py
    git commit -m "Add settings, data models and schema"
    git add backend/app/parsing.py backend/app/llm.py
    git commit -m "Add LLM extraction with validation"
    git add backend/app/security.py backend/app/enrich.py backend/app/triage.py
    git commit -m "Add enrichment, SSRF guard and triage rules"
    git add backend/app/db.py backend/app/webhook.py backend/app/pipeline.py
    git commit -m "Add storage, webhook and pipeline"
    git add backend/app/csv_input.py backend/app/batch.py backend/app/main.py backend/sample_leads.csv
    git commit -m "Add API routes and CSV batches"
    git add backend/tests render.yaml docs
    git commit -m "Add tests, notes and deploy config"
    git add frontend
    git commit -m "Add dashboard"
    git remote add origin https://github.com/YOUR_NAME/YOUR_REPO.git
    git push -u origin main

Check that `.env` does NOT appear on GitHub. Commit every later fix separately.

## Step 5: deploy on Render
New > Blueprint > pick the repository. Enter `GROQ_API_KEY`, `SUPABASE_URL`, `SUPABASE_KEY`.
The free service sleeps when idle, so the first request afterwards is slow.

## API
| Method and path | Purpose |
|---|---|
| POST /api/ingest | One lead (201 new, 200 duplicate, 400 invalid) |
| POST /api/batches | Upload CSV (form field `file`) |
| GET /api/batches/{id} | Batch progress per row |
| GET /api/leads?status= | List and filter |
| GET /api/leads/{id} | Full trace |
| POST /api/leads/{id}/approve | Approve, optionally with edited `extracted` |
| POST /api/leads/{id}/reject | Reject |
| POST /api/leads/{id}/retry-webhook | Send again |
| GET, PUT /api/settings | Webhook URL |
| GET /api/export.csv?status= | Export |

    curl -X POST https://YOUR-APP.onrender.com/api/ingest -H "Content-Type: application/json" \
      -d '{"source":"email","raw_text":"Hi, I am Neha from FreightPulse (freightpulse.com). Can we talk this week? neha@freightpulse.com"}'

## Live URL
Put your deployed URL here after Step 5: `https://YOUR-APP.onrender.com`
(replace YOUR-APP in the curl above with it, and run the curl once to confirm it returns 201).
