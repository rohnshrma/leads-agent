"""
Optional mobile PageSpeed score (0-100) from Google's PageSpeed Insights API, for WEAK sites only, at most
`max_per_run` per run. It needs its own key in PAGESPEED_API_KEY (free; not the Places key, so it never touches the
Places budget). No key: skipped. Only the business's own website is ever sent. Errors give None (unknown).
"""

from __future__ import annotations

import os

import requests

ENDPOINT = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"


def mobile_score(url: str, key: str, get=requests.get, timeout: float = 60.0) -> int | None:
    try:
        r = get(ENDPOINT, params={"url": url, "strategy": "mobile", "category": "performance", "key": key}, timeout=timeout)
        if r.status_code != 200:
            return None
        s = (((r.json() or {}).get("lighthouseResult") or {}).get("categories") or {}).get("performance", {}).get("score")
        return None if s is None else int(round(float(s) * 100))
    except (requests.RequestException, ValueError, TypeError):
        return None


def score_weak_sites(leads: list, cfg: dict, get=requests.get, env=os.environ) -> int:
    """Adds audit['pagespeed'] to the best WEAK leads that have their own stored website. Returns how many were scored."""
    pcfg = cfg.get("pagespeed") or {}
    key = env.get("PAGESPEED_API_KEY", "").strip()
    if not pcfg.get("enabled", True) or not key:
        return 0
    limit = int(pcfg.get("max_per_run", 15))
    todo = [b for b in sorted(leads, key=lambda b: -b.opportunity_score)
            if b.lead_type == "WEAK SITE" and b.website and not getattr(b, "google_site_used", False)][:limit]
    n = 0
    for b in todo:
        sc = mobile_score(b.website, key, get=get)
        if sc is not None:
            b.audit["pagespeed"] = sc
            n += 1
    return n
