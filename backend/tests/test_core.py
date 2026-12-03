import asyncio

import pytest

from app.csv_input import parse_csv
from app.models import Enrichment, Extracted, IngestRequest
import json

from app.parsing import fallback, ground, parse_llm_json
from app.security import UnsafeURL, assert_safe_url
from app.triage import is_gibberish, route
from app.util import content_hash, csv_safe

TEXT = "Hi, I'm Neha from FreightPulse (freightpulse.com), neha@freightpulse.com. Call this week?"


def good(**changes):
    base = dict(email="neha@freightpulse.com", intent="SALES", confidence_score=0.9)
    return Extracted(**{**base, **changes})


@pytest.mark.parametrize("bad", [None, "", "   ", 5, ["a"], "x" * 5001])
def test_bad_raw_text(bad):
    with pytest.raises(ValueError):
        IngestRequest(raw_text=bad)


@pytest.mark.parametrize("reply", ["oops", "{bad json}", "{}", "[1, 2]", "", None, '{"intent":"BUY"}',
                                   '{"intent":"BUY","confidence_score":0.9}',
                                   '{"intent":"SALES","confidence_score":"high"}'])
def test_bad_llm_reply(reply):
    with pytest.raises(ValueError):
        parse_llm_json(reply)


def test_invented_values_removed():
    ex = ground(good(email="ceo@fake.com", budget="$9000", company_name="Globex",
                     contact_name="Neha"), TEXT)
    assert (ex.email, ex.budget, ex.company_name, ex.contact_name) == (None, None, None, "Neha")
    assert "email" in ex.missing_fields


def test_domain_from_business_email_only():
    assert fallback("write me at a@acme.io").company_domain == "acme.io"
    assert fallback("write me at a@gmail.com").company_domain is None


@pytest.mark.parametrize("ex,en,ok,expected", [
    (good(), Enrichment(domain_valid=True), True, "AUTO_QUALIFIED"),
    (good(), Enrichment(website_live=True), True, "AUTO_QUALIFIED"),
    (good(confidence_score=0.75), Enrichment(domain_valid=True), True, "AUTO_QUALIFIED"),
    (good(confidence_score=0.74), Enrichment(domain_valid=True), True, "NEEDS_REVIEW"),
    (good(), Enrichment(), True, "NEEDS_REVIEW"),
    (good(email=None), Enrichment(website_live=True), True, "NEEDS_REVIEW"),
    (good(), Enrichment(domain_valid=True, is_free_email=True), True, "NEEDS_REVIEW"),
    (good(), Enrichment(domain_valid=True, is_free_email=True, website_live=True), True, "AUTO_QUALIFIED"),
    (good(intent="SUPPORT"), Enrichment(domain_valid=True), True, "NEEDS_REVIEW"),
    (good(intent="SPAM"), Enrichment(), True, "REJECTED"),
    (Extracted(), Enrichment(), True, "REJECTED"),
    (Extracted(), Enrichment(), False, "NEEDS_REVIEW"),
])
def test_routing(ex, en, ok, expected):
    assert route(TEXT, ex, en, ok)[0] == expected


def test_gibberish():
    assert is_gibberish("sdfgh jklzx qwrtp") and is_gibberish("!!!!! 12345")
    assert not is_gibberish(TEXT)


def test_csv_isolates_bad_rows():
    with open("sample_leads.csv", "rb") as f:
        rows = parse_csv(f.read())
    assert [r["status"] for r in rows] == ["PENDING"] * 3 + ["FAILED"] * 2


@pytest.mark.parametrize("data", [b"", b"a,b\n1,2\n", b"source,raw_text\n", b"\xff\xfe\x00"])
def test_csv_rejects_unusable_file(data):
    with pytest.raises(ValueError):
        parse_csv(data)


@pytest.mark.parametrize("url", ["http://127.0.0.1", "http://169.254.169.254/x", "http://10.0.0.5",
                                 "file:///etc/passwd", "http://[::1]/", "https://8.8.8.8:22"])
def test_ssrf_blocked(url):
    with pytest.raises(UnsafeURL):
        asyncio.run(assert_safe_url(url))


def test_helpers():
    assert content_hash("Hello  World") == content_hash("hello world\n")
    assert csv_safe("=1+1") == "'=1+1"


PRIYA = ("Hi, I'm Priya Sharma, operations head at Sample Logistics (ashmit@gmail.com). We want to buy "
         "a workflow automation solution for our invoice processing. Our budget is $10,000 and we need "
         "it live next month. Can we schedule a sales call this week? Reach me at priya.sharma@gmail.com")


def reply(**changes):
    base = dict(contact_name="Priya Sharma", email="priya.sharma@gmail.com", company_name="Sample Logistics",
                company_domain=None, intent="SALES", urgency="HIGH", budget="$10,000",
                summary="Wants invoice automation.", confidence_score=0.9)
    return json.dumps({**base, **changes})


def test_llm_type_drift_is_tolerated():
    # Regression: the model returned budget as the number 10000 and every retry failed validation.
    ex = parse_llm_json(reply(budget=10000, confidence_score="90%", intent=" sales ", summary=None,
                              missing_fields=None))
    assert ex.budget == "10000" and ex.confidence_score == 0.9 and ex.intent == "SALES"


def test_priya_lead_extracts_and_goes_to_review():
    ex = ground(parse_llm_json(reply(budget=10000)), PRIYA)
    assert (ex.email, ex.budget, ex.company_name) == ("priya.sharma@gmail.com", "$10,000", "Sample Logistics")
    status, why = route(PRIYA, ex, Enrichment(domain_valid=True, is_free_email=True), True)
    assert status == "NEEDS_REVIEW" and "free email" in why   # spec: free-email senders are reviewed


def test_budget_is_checked_by_value_not_by_spelling():
    assert ground(parse_llm_json(reply(budget="$12,000")), "budget is $12k, mail priya.sharma@gmail.com"
                  ).budget == "$12,000"
    assert ground(parse_llm_json(reply(budget="$99,000")), PRIYA).budget is None


def test_fallback_prefers_the_email_the_sender_asks_to_be_reached_on():
    assert fallback(PRIYA).email == "priya.sharma@gmail.com"
