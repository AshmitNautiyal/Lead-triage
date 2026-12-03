"""The full journey of one lead: save, extract, enrich, route, deliver."""
import asyncio
import uuid
from collections import defaultdict

from . import llm
from .db import Conflict, store
from .enrich import enrich
from .models import Enrichment, Extracted, IngestRequest
from .extract_utils import EMAIL_RE
from .triage import is_gibberish, route
from .util import content_hash, now
from .webhook import add_trace, deliver

_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def is_running(raw_text: str) -> bool:
    key = content_hash(raw_text)
    return key in _locks and _locks[key].locked()


async def save(lead: dict) -> None:
    await store.update("leads", {"id": lead["lead_id"]}, {"status": lead["status"], "data": lead})


async def process(req: IngestRequest, channel: str) -> tuple[dict, bool]:
    """Returns (lead, is_duplicate)."""
    key = content_hash(req.raw_text)
    async with _locks[key]:   # two identical requests at once: the second one waits
        lead = {
            "lead_id": str(uuid.uuid4()), "source": req.source, "external_id": req.external_id,
            "channel": channel, "raw_text": req.raw_text, "status": "NEEDS_REVIEW",
            "extracted": Extracted().model_dump(), "enrichment": Enrichment().model_dump(),
            "routing_reason": "Processing was not finished.", "processing": True,
            "llm_ok": False, "created_at": now(), "duplicate_count": 0,
            "webhook_status": "NOT_SENT", "webhook_attempts": [], "trace": [],
        }
        add_trace(lead, "received", f"via {channel}")
        try:
            # Save the raw input first, so a later failure can never lose the lead.
            await store.insert("leads", {"id": lead["lead_id"], "content_hash": key,
                                         "status": lead["status"], "created_at": lead["created_at"],
                                         "data": lead})
        except Conflict:
            rows = await store.select("leads", {"content_hash": key})
            old = rows[0]["data"]
            old["duplicate_count"] += 1
            add_trace(old, "duplicate", f"same text submitted again via {channel}")
            retry = old["status"] == "NEEDS_REVIEW" and (old["processing"] or not old["llm_ok"])
            if not retry:
                await save(old)
                return old, True
            old["processing"] = True   # blocks review while we reprocess
            await save(old)
            await run(old)   # earlier attempt failed, so try again on the same record
            return old, True
        await run(lead)
        return lead, False


async def run(lead: dict) -> None:
    text = lead["raw_text"]
    gibberish = is_gibberish(text)
    if gibberish:
        ex, ok, log = Extracted(summary="Unreadable input.", missing_fields=[
            "contact_name", "email", "company_name", "company_domain", "budget"]), False, []
        add_trace(lead, "extraction", "skipped: input looks like gibberish")
    else:
        ex, ok, log = await llm.extract(text)
        add_trace(lead, "extraction", "succeeded" if ok else "failed, safe fallback used")
    for line in log:
        add_trace(lead, "extraction", line)
    emails = {m.lower() for m in EMAIL_RE.findall(text)}
    if len(emails) > 1:
        add_trace(lead, "extraction", f"{len(emails)} email addresses in the text; using {ex.email}")
    if gibberish:
        en = Enrichment(enrichment_errors=["skipped: input looks like gibberish"])
    elif ok and ex.intent == "SPAM":
        en = Enrichment(enrichment_errors=["skipped: classified as spam"])
    else:   # also after an LLM failure: the fallback may still have found an email to verify
        en = await enrich(ex)
    add_trace(lead, "enrichment", "; ".join(en.enrichment_errors) or "completed")
    status, reason = route(text, ex, en, ok)
    lead.update(status=status, routing_reason=reason, llm_ok=ok, processing=False,
                extracted=ex.model_dump(), enrichment=en.model_dump(), updated_at=now())
    add_trace(lead, "routing", f"{status}: {reason}")
    await save(lead)
    if status == "AUTO_QUALIFIED":
        await deliver(lead)
        await save(lead)
