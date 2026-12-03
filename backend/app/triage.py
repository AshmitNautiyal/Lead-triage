"""Deterministic routing. The LLM never chooses the status; this code does."""
import re

from .models import Enrichment, Extracted

CONFIDENCE_THRESHOLD = 0.75


def is_gibberish(text: str) -> bool:
    words = re.findall(r"[^\W\d_]+", text)
    if len(words) < 2:
        return not re.search(r"@\w", text)
    latin = [w.lower() for w in words if w.isascii()]
    if len(latin) < len(words) / 2:
        return False   # other scripts: do not judge
    no_vowel = [w for w in latin if len(w) > 3 and not re.search(r"[aeiouy]", w)]
    return len(no_vowel) / len(latin) > 0.5


def route(raw_text: str, ex: Extracted, en: Enrichment, llm_ok: bool) -> tuple[str, str]:
    if is_gibberish(raw_text):
        return "REJECTED", "Input looks like gibberish."
    if not llm_ok:
        return "NEEDS_REVIEW", "LLM extraction failed; a human must check this lead."
    if ex.intent == "SPAM":
        return "REJECTED", "Classified as spam."
    if ex.intent == "UNKNOWN" and not ex.email and not ex.company_name and not ex.company_domain:
        return "REJECTED", "No actionable business request found."

    reasons = []
    if ex.intent == "SUPPORT":
        reasons.append("support request")
    elif ex.intent == "UNKNOWN":
        reasons.append("unclear intent")
    if ex.confidence_score < CONFIDENCE_THRESHOLD:
        reasons.append(f"confidence {ex.confidence_score:.2f} is below {CONFIDENCE_THRESHOLD}")
    if not ex.email:
        reasons.append("no contact email")
    if en.is_free_email and not en.website_live:
        reasons.append("free email provider without a live company website")
    business_email_ok = bool(ex.email) and en.domain_valid and not en.is_free_email
    if not (business_email_ok or en.website_live):
        reasons.append("no verified business email or live company website")
    if reasons:
        if ex.missing_fields:
            reasons.append("missing information: " + ", ".join(ex.missing_fields))
        return "NEEDS_REVIEW", "Needs review: " + "; ".join(reasons) + "."
    proof = "verified business email domain" if business_email_ok else "live company website"
    return "AUTO_QUALIFIED", f"{ex.intent} lead, confidence {ex.confidence_score:.2f}, {proof}."
