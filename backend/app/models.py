"""Shapes of the data. Pydantic rejects anything that does not match."""
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, StrictStr, field_validator

from .config import MAX_TEXT_CHARS

Source = Literal["email", "form", "dm", "transcript"]
Intent = Literal["SALES", "PARTNERSHIP", "SUPPORT", "SPAM", "UNKNOWN"]
Urgency = Literal["HIGH", "MEDIUM", "LOW"]


class IngestRequest(BaseModel):
    source: Source = "form"
    raw_text: StrictStr
    external_id: Optional[str] = Field(default=None, max_length=200)

    @field_validator("raw_text")
    @classmethod
    def check_text(cls, v: str) -> str:
        v = v.replace("\x00", "").strip()
        if not v:
            raise ValueError("raw_text must not be empty")
        if len(v) > MAX_TEXT_CHARS:
            raise ValueError(f"raw_text is longer than {MAX_TEXT_CHARS} characters")
        return v


class Extracted(BaseModel):
    contact_name: Optional[str] = None
    email: Optional[str] = None
    company_name: Optional[str] = None
    company_domain: Optional[str] = None
    intent: Intent = "UNKNOWN"
    urgency: Urgency = "LOW"
    budget: Optional[str] = None
    summary: str = ""
    confidence_score: float = Field(default=0.0, ge=0, le=1)
    missing_fields: list[str] = Field(default_factory=list)

    # LLMs often return the right information in the wrong JSON type (budget: 10000,
    # confidence_score: "0.9", missing_fields: null). Fix harmless type drift here, before
    # validation. Wrong *meaning* (an unknown intent, text where a number belongs) still fails
    # and goes back to the model for a retry.
    @field_validator("contact_name", "email", "company_name", "company_domain", "budget",
                     mode="before")
    @classmethod
    def _optional_text(cls, v: Any) -> Any:
        if v is None or isinstance(v, str):
            return (v.strip() or None) if isinstance(v, str) else None
        if isinstance(v, bool):
            raise ValueError("must be text or null")
        if isinstance(v, (int, float)):
            return str(int(v)) if float(v).is_integer() else str(v)
        raise ValueError("must be text or null")

    @field_validator("summary", mode="before")
    @classmethod
    def _summary(cls, v: Any) -> Any:
        return "" if v is None else (v if isinstance(v, str) else str(v))

    @field_validator("intent", mode="before")
    @classmethod
    def _intent(cls, v: Any) -> Any:
        if v is None:
            return "UNKNOWN"
        return v.strip().upper() if isinstance(v, str) else v

    @field_validator("urgency", mode="before")
    @classmethod
    def _urgency(cls, v: Any) -> Any:
        if v is None:
            return "LOW"
        return v.strip().upper() if isinstance(v, str) else v

    @field_validator("confidence_score", mode="before")
    @classmethod
    def _confidence(cls, v: Any) -> Any:
        if v is None:
            return 0.0
        if isinstance(v, str):
            v = v.strip().rstrip("%").strip()
            try:
                v = float(v)
            except ValueError:
                raise ValueError("confidence_score must be a number between 0 and 1")
        if isinstance(v, (int, float)) and not isinstance(v, bool) and 1 < v <= 100:
            return v / 100   # model answered 0-100 instead of 0-1
        return v

    @field_validator("missing_fields", mode="before")
    @classmethod
    def _missing(cls, v: Any) -> Any:
        if v is None:
            return []
        return [v] if isinstance(v, str) else v


class Enrichment(BaseModel):
    domain_valid: bool = False
    is_free_email: bool = False
    website_live: bool = False
    website_status_code: Optional[int] = None
    website_title: Optional[str] = None
    enrichment_errors: list[str] = Field(default_factory=list)


class ApproveRequest(BaseModel):
    extracted: Optional[Extracted] = None   # the reviewer's edited fields


class SettingsRequest(BaseModel):
    webhook_url: str = Field(max_length=2000)
