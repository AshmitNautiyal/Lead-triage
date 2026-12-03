"""Small helpers with no external dependencies."""
import hashlib
from datetime import datetime, timezone


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def content_hash(raw_text: str) -> str:
    """Same text (ignoring case and spacing) gives the same fingerprint."""
    return hashlib.sha256(" ".join(raw_text.lower().split()).encode()).hexdigest()


def csv_safe(value) -> str:
    """Stops spreadsheet programs from running a cell as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text
