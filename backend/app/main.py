"""The web API. Each function below is one URL."""
import csv
import io
import json
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from . import batch, config
from .csv_input import parse_csv
from .db import store
from .enrich import enrich
from .models import ApproveRequest, Extracted, IngestRequest, SettingsRequest
from .parsing import EMAIL_RE, OPTIONAL_FIELDS
from .pipeline import is_running, process, save
from .security import UnsafeURL, assert_safe_url
from .util import csv_safe, now
from .webhook import add_trace, deliver, get_url

app = FastAPI(title="Lead Intake & Triage API")
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS,
                   allow_methods=["*"], allow_headers=["*"])

STATUSES = {"AUTO_QUALIFIED", "NEEDS_REVIEW", "APPROVED", "REJECTED"}


def error(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


@app.exception_handler(RequestValidationError)
async def bad_request(_: Request, exc: RequestValidationError):
    err = exc.errors()[0]
    field = ".".join(str(p) for p in err["loc"] if p != "body")
    return error(f"{field}: {err['msg']}" if field else err["msg"])


@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException):
    return error(str(exc.detail), exc.status_code)


@app.exception_handler(Exception)
async def server_error(_: Request, exc: Exception):
    print(f"server error: {type(exc).__name__}: {exc}")
    return error("internal server error", 500)


@app.get("/health")
async def health():
    return {"ok": True, "storage": store.name, "llm_configured": bool(config.GROQ_API_KEY)}


@app.post("/api/ingest", openapi_extra={"requestBody": {"required": True, "content": {
    "application/json": {"schema": IngestRequest.model_json_schema(),
                         "example": {"source": "email", "raw_text": "Hi, I'm Neha, neha@freightpulse.com"}}}}})
async def ingest(request: Request):
    body = await request.body()
    if len(body) > 50_000:
        return error("request body is too large", 413)
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        return error("body must be valid JSON")
    if not isinstance(payload, dict):
        return error("body must be a JSON object")
    try:
        req = IngestRequest.model_validate(payload)
    except ValidationError as e:
        err = e.errors()[0]
        return error(f"{err['loc'][0]}: {err['msg']}")
    lead, duplicate = await process(req, "api")
    return JSONResponse({**lead, "duplicate": duplicate}, status_code=200 if duplicate else 201)


@app.post("/api/batches", status_code=202)
async def upload_csv(file: UploadFile = File(...)):
    data = await file.read(config.MAX_CSV_BYTES + 1)
    if len(data) > config.MAX_CSV_BYTES:
        return error("file is larger than 1 MB", 413)
    try:
        rows = parse_csv(data)
    except ValueError as e:
        return error(str(e))
    return await batch.start(rows)


async def load(table: str, item_id: str) -> dict:
    rows = await store.select(table, {"id": item_id}) if len(item_id) == 36 and _is_uuid(item_id) else []
    if not rows:
        raise HTTPException(404, "not found")
    return rows[0]["data"]


def _is_uuid(value: str) -> bool:
    return all(c in "0123456789abcdef-" for c in value)


@app.get("/api/batches/{batch_id}")
async def get_batch(batch_id: str):
    data = await load("batches", batch_id)
    if data["state"] == "RUNNING" and batch_id not in batch.active:
        data["state"] = "INTERRUPTED"   # server restarted; upload the file again (duplicates are skipped)
    return data


async def list_leads(status: Optional[str]) -> list[dict]:
    if status and status not in STATUSES:
        raise HTTPException(400, f"status must be one of {sorted(STATUSES)}")
    rows = await store.select("leads", {"status": status} if status else None)
    return [r["data"] for r in rows]


@app.get("/api/leads")
async def leads(status: Optional[str] = None):
    return await list_leads(status)


@app.get("/api/leads/{lead_id}")
async def lead_detail(lead_id: str):
    return await load("leads", lead_id)


async def claim(lead: dict, new_status: str) -> None:
    """Only one reviewer click can win, so the webhook is not sent twice."""
    if lead["processing"] and is_running(lead["raw_text"]):
        raise HTTPException(409, "this lead is still being processed")
    if lead["status"] != "NEEDS_REVIEW":
        raise HTTPException(409, "only NEEDS_REVIEW leads can be reviewed")
    if not await store.update("leads", {"id": lead["lead_id"], "status": "NEEDS_REVIEW"},
                              {"status": new_status}):
        raise HTTPException(409, "this lead was already reviewed")
    lead.update(status=new_status, processing=False, updated_at=now())


@app.post("/api/leads/{lead_id}/approve")
async def approve(lead_id: str, body: Optional[ApproveRequest] = None):
    lead = await load("leads", lead_id)
    edited = body.extracted.model_dump() if body and body.extracted else None
    if edited:
        edited = {k: (v.strip() or None) if isinstance(v, str) and k in OPTIONAL_FIELDS else v
                  for k, v in edited.items()}
        if edited["email"] and not EMAIL_RE.fullmatch(edited["email"]):
            return error("email is not a valid address")
        edited["missing_fields"] = [k for k in OPTIONAL_FIELDS if not edited[k]]
    await claim(lead, "APPROVED")
    if edited and edited != lead["extracted"]:
        changed = [k for k in edited if edited[k] != lead["extracted"].get(k)]
        lead.setdefault("original_extracted", lead["extracted"])
        lead["extracted"] = edited
        add_trace(lead, "review", f"reviewer edited: {', '.join(changed)}")
        if {"email", "company_domain"} & set(changed):   # the old checks no longer match the data
            lead["enrichment"] = (await enrich(Extracted(**edited))).model_dump()
            add_trace(lead, "enrichment", "re-run after reviewer edit")
    add_trace(lead, "review", "approved")
    await save(lead)
    await deliver(lead)
    await save(lead)
    return lead


@app.post("/api/leads/{lead_id}/reject")
async def reject(lead_id: str):
    lead = await load("leads", lead_id)
    await claim(lead, "REJECTED")
    add_trace(lead, "review", "rejected")
    await save(lead)
    return lead


@app.post("/api/leads/{lead_id}/retry-webhook")
async def retry_webhook(lead_id: str):
    lead = await load("leads", lead_id)
    if lead["status"] not in ("AUTO_QUALIFIED", "APPROVED"):
        return error("only qualified or approved leads can be sent", 409)
    await deliver(lead)
    await save(lead)
    return lead


@app.get("/api/settings")
async def read_settings():
    return {"webhook_url": await get_url()}


@app.put("/api/settings")
async def write_settings(body: SettingsRequest):
    url = body.webhook_url.strip()
    if url:
        try:
            await assert_safe_url(url)
        except (UnsafeURL, ValueError) as e:
            return error(str(e))
    await store.upsert("settings", {"key": "webhook_url", "value": url})
    return {"webhook_url": url}


@app.get("/api/export.csv")
async def export(status: Optional[str] = None):
    out = io.StringIO()
    writer = csv.writer(out)
    fields = ["contact_name", "email", "company_name", "company_domain", "intent", "urgency",
              "budget", "summary", "confidence_score"]
    writer.writerow(["lead_id", "created_at", "source", "external_id", "status", *fields,
                     "routing_reason", "webhook_status", "raw_text"])
    for d in await list_leads(status):
        values = [d["lead_id"], d["created_at"], d["source"], d["external_id"], d["status"],
                  *(d["extracted"].get(f) for f in fields),
                  d["routing_reason"], d["webhook_status"], d["raw_text"]]
        writer.writerow([csv_safe(v) for v in values])
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="leads.csv"'})


# The dashboard. Mounted last so the /api routes above are matched first.
FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
