"""Site signals (booking, chat, WhatsApp, form, phone) and the optional PageSpeed score. Every page here is made up."""
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from leadagent import pagespeed, pipeline, site_signals  # noqa: E402
from leadagent.sources import Business  # noqa: E402

FULL = """<html><body>
<a href="https://calendly.com/example-clinic">Book now</a>
<script src="https://embed.tawk.to/abc/default"></script>
<a href="https://wa.me/919800000001">Chat on WhatsApp</a>
<form action="/send"><input type="email" name="email"><textarea name="message"></textarea></form>
<a href="tel:+919800000001">Call us</a>
</body></html>"""
BARE = "<html><body><h1>Example Clinic</h1><p>We care for your smile in Sector 14.</p></body></html>"


def test_finds_every_signal_with_evidence():
    sig, ev = site_signals.detect(FULL)
    assert sig == {"booking": True, "chat": True, "whatsapp": True, "form": True, "phone_visible": True}
    assert ev["booking"] == "calendly.com" and ev["chat"] == "tawk.to" and ev["phone_visible"] == "tap-to-call link"


def test_looked_and_not_found_is_false_but_no_page_is_unknown():
    sig, ev = site_signals.detect(BARE)
    assert sig == {"booking": False, "chat": False, "whatsapp": False, "form": False, "phone_visible": False}
    assert ev == {}
    sig, _ = site_signals.detect("")
    assert set(sig.values()) == {None}


def test_booking_words_and_a_printed_number_count():
    sig, ev = site_signals.detect("<p>Book an appointment today</p><p>Call 0124 400 1234</p>")
    assert sig["booking"] and ev["booking"].startswith('"Book an appointment')
    assert sig["phone_visible"] and ev["phone_visible"] == "number on the page"


def test_columns_are_yes_no_or_blank():
    sig, ev = site_signals.detect(BARE)
    c = site_signals.as_columns(sig, ev, 42)
    assert c["site_has_booking"] == "no" and c["site_pagespeed"] == "42"
    blank = site_signals.as_columns(None, None, None)
    assert set(v for k, v in blank.items()) == {""}


def biz(**kw):
    b = Business(source="overture", source_id="ov1", name="Example Dental", **kw)
    b.audit = {"verdict": "WEAK", "signals": {"booking": False, "chat": False, "whatsapp": True, "form": True, "phone_visible": True},
               "signal_evidence": {"whatsapp": "WhatsApp link"}, "pagespeed": 38}
    return b


def test_signals_go_to_the_crm_only_for_the_business_s_own_website():
    own = pipeline.to_row(biz(website="https://example-dental.example/"), {"country": "IN"})
    assert own["site_has_whatsapp"] == "yes" and own["site_has_booking"] == "no" and own["site_pagespeed"] == "38"
    google_site = biz(website="")          # graded from the website Google supplied: never stored
    assert pipeline.to_row(google_site, {"country": "IN"})["site_has_whatsapp"] == ""
    replaced = biz(website="https://old.example/")
    replaced.google_site_used = True
    assert pipeline.to_row(replaced, {"country": "IN"})["site_pagespeed"] == ""


def test_pagespeed_needs_its_own_key_and_scores_only_the_best_weak_own_sites():
    leads = []
    for i in range(20):
        b = Business(source="overture", source_id=f"ov{i}", name=f"Example {i}", website=f"https://e{i}.example/")
        b.lead_type, b.opportunity_score, b.audit = "WEAK SITE", 100 - i, {}
        leads.append(b)
    leads.append(Business(source="overture", source_id="x", name="No site"))
    leads[-1].lead_type, leads[-1].opportunity_score, leads[-1].audit = "NO WEBSITE", 200, {}
    ok = mock.Mock(return_value=mock.Mock(status_code=200, json=lambda: {"lighthouseResult": {"categories": {"performance": {"score": 0.41}}}}))
    assert pagespeed.score_weak_sites(leads, {}, get=ok, env={}) == 0          # no key: skipped
    assert ok.call_count == 0
    n = pagespeed.score_weak_sites(leads, {"pagespeed": {"max_per_run": 15}}, get=ok, env={"PAGESPEED_API_KEY": "k"})
    assert n == 15 and leads[0].audit["pagespeed"] == 41 and "pagespeed" not in leads[19].audit
    assert all("e" in c.kwargs["params"]["url"] for c in ok.call_args_list)


def test_a_pagespeed_failure_is_unknown_not_zero():
    bad = mock.Mock(return_value=mock.Mock(status_code=500, json=lambda: {}))
    assert pagespeed.mobile_score("https://e.example/", "k", get=bad) is None
