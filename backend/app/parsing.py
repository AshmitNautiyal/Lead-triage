"""Turns raw LLM text into a checked Extracted object and removes invented values."""
import json
import re

from .extract_utils import EMAIL_RE, find_amounts, is_plain_number, pick_email
from .models import Extracted

OPTIONAL_FIELDS = ["contact_name", "email", "company_name", "company_domain", "budget"]
DOMAIN_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
FREE_DOMAINS = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com",
    "live.com", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com",
    "rediffmail.com", "zoho.com", "yandex.com", "mail.com", "gmx.com", "gmx.net",
    "yahoo.in", "yahoo.co.uk", "ymail.com", "rocketmail.com", "msn.com", "hotmail.co.uk",
    "outlook.in", "pm.me",
}


def parse_llm_json(text: str) -> Extracted:
    """Raises ValueError if the reply is not usable JSON of the right shape."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty model reply")
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object in model reply")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("model reply is not a JSON object")
    required = {"intent", "confidence_score"}   # the two keys routing cannot work without
    if missing := required - data.keys():
        raise ValueError(f"model reply is missing keys: {sorted(missing)}")
    for key in OPTIONAL_FIELDS:
        value = data.get(key)
        if isinstance(value, str) and value.strip().lower() in {"", "null", "none", "n/a", "unknown"}:
            data[key] = None
    for key in ("intent", "urgency"):
        if isinstance(data.get(key), str):
            data[key] = data[key].strip().upper()
    return Extracted.model_validate(data)   # pydantic errors are ValueErrors


def _squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def ground(ex: Extracted, raw_text: str) -> Extracted:
    """Anti-hallucination: a value survives only if the raw text supports it."""
    ex = ex.model_copy(deep=True)
    low = raw_text.lower()
    emails = {m.lower().rstrip(".") for m in EMAIL_RE.findall(raw_text)}

    ex.email = ex.email.strip().lower() if ex.email else None
    if ex.email not in emails:
        ex.email = None

    for key in ("contact_name", "company_name"):
        value = getattr(ex, key)
        if value and (not _squash(value) or _squash(value) not in _squash(raw_text)):
            setattr(ex, key, None)

    if ex.budget:
        raw_amounts = find_amounts(raw_text)
        raw_values = {value for value, _ in raw_amounts}
        wanted = {value for value, _ in find_amounts(ex.budget)}
        if wanted:
            if not wanted <= raw_values:
                ex.budget = None   # the number is not in the message: invented
            elif is_plain_number(ex.budget):
                # the model dropped the currency or "k": show the budget as the sender wrote it
                ex.budget = next((text for value, text in raw_amounts if value in wanted), ex.budget)
        elif ex.budget.lower() not in low:
            ex.budget = None

    domain = (ex.company_domain or "").strip().lower()
    domain = re.sub(r"^https?://", "", domain).split("/")[0].removeprefix("www.")
    if not (DOMAIN_RE.match(domain) and domain in low):
        domain = ""
    if not domain and ex.email:
        candidate = ex.email.split("@")[1]
        if candidate not in FREE_DOMAINS:
            domain = candidate
    ex.company_domain = domain if domain and domain not in FREE_DOMAINS else None

    ex.missing_fields = [k for k in OPTIONAL_FIELDS if getattr(ex, k) is None]
    return ex


def fallback(raw_text: str) -> Extracted:
    """Used when the LLM fails. Only a literally present email is kept."""
    ex = Extracted(email=pick_email(raw_text),
                   summary="Automatic extraction failed. Please review the raw text.")
    return ground(ex, raw_text)
