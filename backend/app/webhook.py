"""Sends qualified leads to the configured URL and records every attempt."""
from urllib.parse import urlsplit

import httpx

from .config import HTTP_TIMEOUT
from .db import store
from .security import UnsafeURL, assert_safe_url
from .util import now


async def get_url() -> str:
    rows = await store.select("settings", {"key": "webhook_url"})
    return rows[0]["value"] if rows else ""


def build_payload(url: str, lead: dict) -> dict:
    ex = lead["extracted"]
    text = (f"New lead ({lead['status']}): {ex.get('contact_name') or 'Unknown'} / "
            f"{ex.get('company_name') or 'Unknown company'} / {ex.get('email') or 'no email'}\n"
            f"{ex.get('summary', '')}")
    host = urlsplit(url).hostname or ""
    if host == "hooks.slack.com":
        return {"text": text}
    if host in ("discord.com", "discordapp.com"):
        return {"content": text[:1900], "allowed_mentions": {"parse": []}}
    keys = ("lead_id", "source", "external_id", "status", "extracted", "enrichment", "routing_reason")
    return {k: lead.get(k) for k in keys}


async def deliver(lead: dict) -> None:
    """Adds one attempt to the lead. Never raises for delivery problems."""
    attempt = {"at": now(), "ok": False, "status_code": None, "error": None}
    not_configured = False
    try:
        url = await get_url()
        if not url:
            attempt["error"] = "no webhook URL configured"
            not_configured = True
        else:
            await assert_safe_url(url)
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=False) as client:
                res = await client.post(url, json=build_payload(url, lead))
            attempt["status_code"] = res.status_code
            attempt["ok"] = res.is_success
            if not res.is_success:
                attempt["error"] = f"HTTP {res.status_code}"
    except (httpx.HTTPError, httpx.InvalidURL, UnsafeURL, ValueError) as e:
        attempt["error"] = str(e)[:200] or type(e).__name__
    except Exception as e:   # e.g. the database was unreachable: still never lose the lead
        attempt["error"] = f"unexpected error: {type(e).__name__}"
    lead.setdefault("webhook_attempts", []).append(attempt)
    if not_configured:   # nothing failed; there was just nowhere to send it yet
        lead["webhook_status"] = "NOT_SENT"
        add_trace(lead, "webhook", "not sent: no webhook URL configured (save one, then press Retry webhook)")
        return
    lead["webhook_status"] = "DELIVERED" if attempt["ok"] else "FAILED"
    add_trace(lead, "webhook", attempt["error"] or f"delivered (HTTP {attempt['status_code']})")


def add_trace(lead: dict, step: str, detail: str) -> None:
    lead.setdefault("trace", []).append({"at": now(), "step": step, "detail": detail})
