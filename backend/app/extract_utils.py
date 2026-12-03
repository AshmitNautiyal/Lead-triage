"""Small text helpers with no third-party imports: email picking and money parsing."""
import re

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# "reach me at x@y.com", "contact: x@y.com", "email me on x@y.com" ...
_CUE_RE = re.compile(
    r"(?:reach|contact|e-?mail|mail|write|call|ping|message)(?:\s+(?:me|us))?(?:\s+(?:at|on|via))?"
    r"\s*[:\-]?\s*[<(\[]?\s*(" + EMAIL_RE.pattern + ")", re.I)


def pick_email(text: str) -> str | None:
    """With several addresses, prefer the one the sender says to contact them on."""
    found = EMAIL_RE.findall(text)
    if not found:
        return None
    cued = _CUE_RE.search(text)
    return (cued.group(1) if cued else found[0]).rstrip(".")


_MULT = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6,
         "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5,
         "cr": 1e7, "crore": 1e7, "crores": 1e7}
AMOUNT_RE = re.compile(
    r"(?P<cur>[$\u20b9\u20ac\u00a3]|\b(?:rs|inr|usd|eur|gbp)\.?)?\s?"
    r"(?P<num>\d{1,3}(?:,\d{2,3})*(?:\.\d+)?|\d+(?:\.\d+)?)\s?"
    r"(?P<suf>lakhs?|lacs?|crores?|thousand|million|mn|cr|k|m)?(?![A-Za-z0-9])", re.I)


def find_amounts(text: str) -> list[tuple[float, str]]:
    """Every number in the text as (numeric value, text as written). '$12k' -> (12000.0, '$12k')."""
    out = []
    for m in AMOUNT_RE.finditer(text):
        mult = _MULT.get((m.group("suf") or "").lower(), 1)
        out.append((round(float(m.group("num").replace(",", "")) * mult, 2), m.group(0).strip()))
    return out


def is_plain_number(value: str) -> bool:
    return re.fullmatch(r"\d+(?:\.\d+)?", value.strip()) is not None
