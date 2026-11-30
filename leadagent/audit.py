"""
Website auditor + opportunity scorer.

The point of this module: "has a website" is not a yes/no question.
Four buckets actually matter for selling web work:

  NO_WEBSITE    - nothing listed at all.           Best lead.
  SOCIAL_ONLY   - the "website" is a Facebook page, Linktree, Yelp,
                  business.site, a free wixsite subdomain, etc.
                  The owner thinks they have a site. They don't.
                  Almost as good a lead, and far less contested.
  BROKEN        - a URL is listed but times out / 4xx / 5xx / parked
                  / "under construction". They are paying for a domain
                  that sells nothing. Very easy conversation.
  WEAK          - a real site that is not https, not mobile-friendly,
                  slow, or visibly stale (old copyright year).

Everything is measured from the raw HTML with no paid API.
"""

from __future__ import annotations

import re
import socket
import time
from datetime import datetime
from urllib.parse import urlparse

import requests

from . import safeurl, site_signals

BLOCKED_STATUSES = (401, 403, 406, 429, 503)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
)

# Email addresses are never collected from web pages (CASL): no pattern, no helper, no contact-page crawl.
COPYRIGHT_RE = re.compile(r"(?:©|&copy;|copyright)[^0-9]{0,20}(20\d{2})", re.I)
CONSTRUCTION_RE = re.compile(
    r"(under construction|coming soon|site is being (built|updated)"
    r"|website coming|launching soon|parked (free|domain)"
    r"|buy this domain|domain (is )?for sale"
    r"|future home of|default web page|it works!)", re.I
)

PLATFORMS = [
    ("Wix", r"wix\.com|_wixCssImports|wixstatic"),
    ("Squarespace", r"squarespace|static1\.squarespace"),
    ("Shopify", r"cdn\.shopify|shopify\.com"),
    ("WordPress", r"wp-content|wp-includes|wp-json"),
    ("GoDaddy Builder", r"godaddy|img1\.wsimg\.com"),
    ("Weebly", r"weebly"),
    ("Webflow", r"webflow"),
    ("Duda", r"dudaone|multiscreensite"),
    ("Joomla", r"/media/jui/|joomla"),
    ("Drupal", r"drupal-settings-json|/sites/default/files"),
]


def _norm_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "http://" + url
    return url


def _www_twin(url: str) -> str:
    """The same address with "www." added or removed ("" for an IP or a bare one-label host)."""
    m = re.match(r"^(https?://)([^/:?#]+)(.*)$", url or "", re.I)
    if not m:
        return ""
    scheme, host, rest = m.groups()
    if host.lower().startswith("www."):
        twin = host[4:]
    elif host.count(".") >= 1 and not re.fullmatch(r"[\d.]+", host):
        twin = "www." + host
    else:
        return ""
    return scheme + twin + rest


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower().lstrip("www.")
    except Exception:
        return ""


def _broken_reason(err) -> str:
    """Words a caller can repeat to the owner, instead of an exception name."""
    msg = str(err or "")
    if msg == "host does not resolve":
        return "the web address no longer exists"
    if msg == "host is not a public address":
        return "the web address points nowhere"
    if isinstance(err, requests.Timeout):
        return "the site did not answer"
    if isinstance(err, (requests.ConnectionError, socket.error)):
        return "the site's server refuses connections"
    return type(err).__name__ if err else "no answer"


def is_social_only(url: str, social_domains: list[str]) -> bool:
    h = _host(url)
    if not h:
        return False
    return any(h == d or h.endswith("." + d) for d in social_domains)


def audit_site(url: str, cfg: dict) -> dict:
    """Fetch a site once and report everything we can measure."""
    wcfg = cfg.get("website_audit", {}) or {}
    timeout = int(wcfg.get("timeout_seconds", 12))
    social = [d.lower() for d in wcfg.get("social_only_domains", [])]

    res = {
        "listed_url": url, "final_url": "", "http_status": None,
        "load_seconds": None, "https": False, "mobile_friendly": None,
        "platform": "", "page_kb": None, "title": "",
        "has_meta_description": None, "copyright_year": None,
        "verdict": "",
    }

    if not url:
        res["verdict"] = "NO_WEBSITE"
        return res

    if is_social_only(url, social) or safeurl.is_never_fetch(url):
        res["verdict"] = "SOCIAL_ONLY"
        res["platform"] = _host(url)
        return res

    target = _norm_url(url)
    t0 = time.time()
    r = None
    err: Exception | None = None
    # One slow answer is not a dead site (a clinic site that loads in 15s was being called "broken"),
    # so a timeout or dropped connection gets a second try with a longer wait before the verdict.
    for attempt in range(2):
        try:
            r = safeurl.safe_get(target, timeout=timeout * (1 if attempt == 0 else 1.75))
            err = None
            break
        except safeurl.FetchRefused as e:           # private address, bad redirect: not a real website
            err = e
            break
        except (requests.RequestException, socket.error) as e:
            err = e
            if attempt == 0:
                time.sleep(2)
    # "www.clinic.com" with no DNS record while "clinic.com" works (or the reverse) is a typo in the
    # listing, not a dead site: try the other spelling once before calling it broken.
    if r is None and not isinstance(err, safeurl.FetchRefused) and _www_twin(target):
        try:
            r = safeurl.safe_get(_www_twin(target), timeout=timeout)
            err = None
        except (safeurl.FetchRefused, requests.RequestException, socket.error):
            pass
    if r is None:
        why = str(err) if isinstance(err, safeurl.FetchRefused) else ""
        if why in ("page too large", "too many redirects"):
            # The site answers; we just would not read it. That is not a dead site: leave it ungraded.
            res["verdict"] = "BLOCKED"
            res["http_status"] = why
            res["load_seconds"] = round(time.time() - t0, 2)
            return res
        res["verdict"] = "BROKEN"
        res["http_status"] = type(err).__name__
        res["broken_reason"] = _broken_reason(err)
        res["load_seconds"] = round(time.time() - t0, 2)
        return res

    res["load_seconds"] = round(time.time() - t0, 2)
    res["http_status"] = r.status_code
    res["final_url"] = r.url
    res["https"] = r.url.lower().startswith("https://")

    # Redirected to a social page? Then it is social-only after all.
    if is_social_only(r.url, social):
        res["verdict"] = "SOCIAL_ONLY"
        res["platform"] = _host(r.url)
        return res

    # Access denied / rate limited / bot wall: the site may be fine for people, we just could not look.
    # HTTP 202 with an empty page is a bot challenge (WAF / Sucuri style), not a placeholder site.
    if r.status_code in BLOCKED_STATUSES or (r.status_code == 202 and not (r.content or b"").strip()):
        res["verdict"] = "BLOCKED"
        return res
    if r.status_code >= 400:
        res["verdict"] = "BROKEN"
        return res

    html = r.text or ""
    res["page_kb"] = round(len(r.content) / 1024.0, 1)
    # What the page offers a visitor (booking, chat, WhatsApp, form, phone). Unknown stays None.
    res["signals"], res["signal_evidence"] = site_signals.detect(html)

    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    res["title"] = re.sub(r"\s+", " ", m.group(1)).strip()[:160] if m else ""
    res["has_meta_description"] = bool(
        re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\'][^"\']{20,}',
                  html, re.I)
    )
    res["mobile_friendly"] = bool(
        re.search(r'<meta[^>]+name=["\']viewport["\']', html, re.I)
    )
    for name, pat in PLATFORMS:
        if re.search(pat, html, re.I):
            res["platform"] = name
            break

    cy = COPYRIGHT_RE.search(html)
    if cy:
        try:
            res["copyright_year"] = int(cy.group(1))
        except ValueError:
            pass

    body_text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html,
                       flags=re.I | re.S)
    body_text = re.sub(r"<[^>]+>", " ", body_text)
    if CONSTRUCTION_RE.search(body_text[:6000]) or len(body_text.strip()) < 350:
        res["verdict"] = "UNDER_CONSTRUCTION"
        return res

    weak = (
        not res["https"] or not res["mobile_friendly"]
        or (res["load_seconds"] or 0) > 4
        or (res["copyright_year"] and res["copyright_year"] <= datetime.now().year - 2)
        or not res["has_meta_description"]
    )
    res["verdict"] = "WEAK" if weak else "OK"
    return res


def score(biz, cfg: dict) -> None:
    """Attach opportunity_score, reasons and lead_type to a Business."""
    s = cfg.get("scoring", {}) or {}
    a = biz.audit or {}
    pts, why = 0, []
    verdict = a.get("verdict", "")
    if getattr(biz, "website_inferred", False):
        why.append(f"Website inferred from the email domain ({biz.website}); not in the map data")

    if verdict == "NO_WEBSITE":
        pts += s.get("no_website_points", 55)
        why.append("No website at all")
        biz.lead_type = "NO WEBSITE"
    elif verdict == "SOCIAL_ONLY":
        pts += s.get("social_only_points", 45)
        why.append(f"No real site - only {a.get('platform') or 'a social page'}")
        biz.lead_type = "SOCIAL ONLY"
    elif verdict == "BROKEN":
        pts += s.get("dead_site_points", 40)
        why.append(f"Site listed but does not load ({a.get('broken_reason') or a.get('http_status')})")
        biz.lead_type = "BROKEN SITE"
    elif verdict == "UNDER_CONSTRUCTION":
        pts += s.get("under_construction_points", 35)
        why.append("Site is a placeholder / under construction")
        biz.lead_type = "PLACEHOLDER"
    elif verdict == "BLOCKED":
        biz.lead_type = "UNCHECKED"
        st = a.get("http_status")
        why.append(f"Website refused our check ({'HTTP ' + str(st) if isinstance(st, int) else st}); not graded")
    else:
        biz.lead_type = "WEAK SITE" if verdict == "WEAK" else "HAS GOOD SITE"
        if not a.get("https"):
            pts += s.get("no_https_points", 12)
            why.append("No HTTPS (browsers show 'Not secure')")
        if a.get("mobile_friendly") is False:
            pts += s.get("not_mobile_friendly_points", 14)
            why.append("Not mobile-friendly (no viewport tag)")
        ls = a.get("load_seconds") or 0
        if ls > 4:
            pts += s.get("slow_load_points", 8)
            why.append(f"Slow to load ({ls}s)")
        if ls > 8:
            pts += s.get("very_slow_load_points", 6)
            why.append("Very slow (>8s)")
        cy = a.get("copyright_year")
        if cy and cy <= datetime.now().year - 2:
            pts += s.get("stale_copyright_points", 8)
            why.append(f"Looks abandoned (copyright {cy})")
        if a.get("has_meta_description") is False:
            pts += s.get("no_meta_description_points", 5)
            why.append("No meta description (hurts Google clicks)")
        if not a.get("title"):
            pts += s.get("no_title_points", 5)
            why.append("No page title (hurts Google)")

    # ---- Can they actually pay you? -------------------------------
    # Google supplies review counts; the free sources do not. So the
    # credibility signal differs by source, and the scorer uses whatever
    # is actually present rather than assuming reviews exist.
    rc = biz.review_count
    if rc is not None:
        # Google path: review count is the best proxy for real revenue.
        min_rc = s.get("min_reviews_to_qualify", 5)
        matched = False
        for threshold, bonus in (s.get("reviews_bonus_tiers") or []):
            if rc >= threshold:
                pts += bonus
                why.append(f"Proven demand ({rc} Google reviews)")
                matched = True
                break
        if not matched and rc < min_rc:
            pts -= s.get("thin_reviews_penalty", 18)
            why.append(f"Caution: only {rc} reviews - may be too small to pay")
        if (biz.rating or 0) >= 4.2 and rc >= 5:
            pts += s.get("good_rating_bonus", 6)
            why.append(f"Well liked ({biz.rating}*) - just invisible online")
    else:
        # Free-source path. No reviews exist, so stand in three signals:
        #   1. A listed phone number. A business that published a phone is
        #      running properly - and it is the only channel that reaches a
        #      no-website lead anyway, so a lead without one is near useless.
        #   2. How many datasets agreed the place exists (Overture conflates
        #      Meta + Microsoft; agreement means it is real and current).
        #   3. Overture's own confidence score.
        if biz.phone or getattr(biz, "phone_status", "") == "google_live":
            pts += s.get("has_phone_points", 14)
            why.append("Phone number available - reachable today")
        else:
            why.append("No phone yet - we look for one, and it stays out of the call queue until found")
        if (biz.source_count or 0) >= 2:
            pts += s.get("multi_source_points", 8)
            why.append(f"Confirmed by {biz.source_count} datasets - real business")
        conf = biz.confidence
        if conf is not None:
            if conf >= 0.8:
                pts += s.get("high_confidence_points", 8)
                why.append("High confidence the business is still trading")
            elif conf < 0.55:
                pts -= s.get("low_confidence_penalty", 12)
                why.append(f"Low confidence ({conf:.2f}) - may have closed")

    # Some categories simply have the budget for a $1,500 website and some
    # do not. This keeps a dental clinic above a nail salon when both have
    # no website.
    tiers = s.get("category_value_tiers") or {}
    haystack = f"{biz.category} {biz.niche_query}".lower()
    for tier_name, spec in tiers.items():
        words = [w.lower() for w in (spec.get("match") or [])]
        if any(w in haystack for w in words):
            pts += spec.get("points", 0)
            if spec.get("points", 0) > 0:
                why.append(f"{tier_name} - typically has budget for this")
            break

    if biz.business_status and biz.business_status != "OPERATIONAL":
        pts = 0
        why = [f"Skipped: {biz.business_status}"]

    biz.opportunity_score = pts
    biz.reasons = why
