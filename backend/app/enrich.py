"""Real, live checks: MX records and the company website."""
import asyncio
import html
import re
from urllib.parse import urljoin

import dns.asyncresolver
import dns.exception
import dns.resolver
import httpx

from .config import HTTP_TIMEOUT
from .models import Enrichment, Extracted
from .parsing import FREE_DOMAINS
from .security import UnsafeURL, assert_safe_url

TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)


async def _resolve(domain: str, record: str):
    try:
        return await dns.asyncresolver.resolve(domain, record, lifetime=HTTP_TIMEOUT)
    except dns.exception.Timeout:   # timeouts are often temporary: try once more
        return await dns.asyncresolver.resolve(domain, record, lifetime=HTTP_TIMEOUT)


async def check_mx(domain: str) -> tuple[bool, str | None]:
    try:
        answers = await _resolve(domain, "MX")
        if any(str(r.exchange) != "." for r in answers):
            return True, None
        return False, f"{domain} does not accept email (null MX)"
    except dns.resolver.NoAnswer:
        try:   # RFC 5321: a domain with no MX record but an address record receives mail there
            await _resolve(domain, "A")
            return True, None
        except dns.exception.DNSException as e:
            return False, f"no MX or A record for {domain}: {type(e).__name__}"
    except dns.resolver.NXDOMAIN:
        return False, f"{domain} does not exist (NXDOMAIN)"
    except dns.exception.DNSException as e:
        return False, f"MX lookup failed for {domain}: {type(e).__name__}"


async def _fetch(url: str) -> tuple[int, str | None]:
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=False,
                                 headers={"User-Agent": "Mozilla/5.0 (compatible; LeadTriageBot/1.0)"}) as client:
        for _ in range(5):
            await assert_safe_url(url)   # checked again on every redirect
            async with client.stream("GET", url) as res:
                if res.is_redirect and "location" in res.headers:
                    url = urljoin(url, res.headers["location"])
                    continue
                body = b""
                async for chunk in res.aiter_bytes():
                    body += chunk
                    if len(body) > 200_000:
                        break
                match = TITLE_RE.search(body.decode("utf-8", "replace"))
                title = " ".join(html.unescape(match.group(1)).split())[:200] if match else None
                return res.status_code, title or None
    raise UnsafeURL("too many redirects")


LIVE_CODES = {401, 403, 429}   # the server answered but blocks bots: the site exists


def is_live(code: int | None) -> bool:
    return code is not None and (code < 400 or code in LIVE_CODES)


async def check_website(domain: str) -> tuple[int | None, str | None, str | None]:
    """Tries https, then http, then www. Each try has a hard timeout. Returns the first answer."""
    candidates = [f"https://{domain}", f"http://{domain}"]
    if not domain.startswith("www."):
        candidates.append(f"https://www.{domain}")
    errors = []
    for url in candidates:
        try:
            code, title = await asyncio.wait_for(_fetch(url), HTTP_TIMEOUT)
            return code, title, None
        except (asyncio.TimeoutError, httpx.TimeoutException):
            errors.append(f"{url} timed out after {HTTP_TIMEOUT:g}s")
        except (httpx.HTTPError, httpx.InvalidURL, UnsafeURL, ValueError) as e:
            errors.append(f"{url}: {str(e) or type(e).__name__}")
    return None, None, f"website check failed for {domain} ({'; '.join(errors)})"[:400]


async def enrich(ex: Extracted) -> Enrichment:
    out = Enrichment()
    email_domain = ex.email.split("@")[1].lower() if ex.email and "@" in ex.email else None
    out.is_free_email = email_domain in FREE_DOMAINS
    mail_target = email_domain or ex.company_domain
    try:
        if mail_target:
            out.domain_valid, err = await check_mx(mail_target)
            if err:
                out.enrichment_errors.append(err)
        else:
            out.enrichment_errors.append("no email or company domain to verify")
        if ex.company_domain:
            code, title, err = await check_website(ex.company_domain)
            out.website_status_code, out.website_title = code, title
            out.website_live = is_live(code)
            if err:
                out.enrichment_errors.append(err)
            elif not out.website_live:
                out.enrichment_errors.append(f"website returned HTTP {code}")
    except Exception as e:   # enrichment must never crash the pipeline
        out.enrichment_errors.append(f"unexpected enrichment error: {type(e).__name__}")
    return out
