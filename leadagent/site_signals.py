"""
What a business's own website offers a visitor, read from its home page HTML (no extra requests):
  booking       - an online booking link or button (a booking service or a "book an appointment" link)
  chat          - a live-chat widget
  whatsapp      - a WhatsApp link or widget
  form          - a contact form (a <form> with an email/phone field or a message box)
  phone_visible - a phone number a visitor can see or tap (tel: link or a printed number)

Each is True (found), False (looked, not found) or None (could not look). Evidence is a short, non-personal note
("calendly.com", "tel: link") so the CRM can show why. Nothing here is logged (the repo is public).
Only ever run on the business's OWN website: Google-supplied websites are never stored or graded into stored data.
"""

from __future__ import annotations

import re

BOOKING_HOSTS = (
    "calendly.com", "practo.com/", "booksy.com", "vagaro.com", "mindbodyonline.com", "janeapp.com", "setmore.com",
    "simplybook", "acuityscheduling.com", "squareup.com/appointments", "zocdoc.com", "fresha.com", "appointy.com",
    "picktime.com", "bookmyshow", "tidycal.com", "youcanbook.me", "zoho.com/bookings", "cal.com/",
)
BOOKING_WORDS = re.compile(r"book\s+(an?\s+)?(appointment|consultation|visit|session|now|online)|schedule\s+(an?\s+)?(appointment|visit)|appointment\s+booking", re.I)
CHAT_HOSTS = (
    "tawk.to", "embed.tawk", "intercom", "crisp.chat", "zopim", "zendesk", "livechatinc", "livechat.com", "drift.com",
    "freshchat", "wchat.freshchat", "tidio", "hubspot.com/conversations", "olark", "jivosite", "chatra", "smartsupp",
)
WHATSAPP = re.compile(r"(wa\.me/|api\.whatsapp\.com/send|whatsapp\.com/send|web\.whatsapp\.com|whatsapp-?(widget|button|chat))", re.I)
FORM = re.compile(r"<form\b[\s\S]{0,4000}?(type=[\"']?(email|tel)|<textarea|name=[\"']?(email|phone|message|mobile))", re.I)
TEL = re.compile(r"href=[\"']tel:", re.I)
PRINTED_PHONE = re.compile(r"(\+?\d[\d\s().-]{8,16}\d)")


def _text(html: str) -> str:
    t = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", html, flags=re.I)
    return re.sub(r"<[^>]+>", " ", t)


def detect(html: str | None) -> tuple[dict, dict]:
    """(signals, evidence). With no HTML every signal is None (unknown), never False."""
    keys = ("booking", "chat", "whatsapp", "form", "phone_visible")
    if not html:
        return {k: None for k in keys}, {}
    low = html.lower()
    sig: dict = {}
    ev: dict = {}

    host = next((h for h in BOOKING_HOSTS if h in low), "")
    words = BOOKING_WORDS.search(_text(html)[:20000])
    sig["booking"] = bool(host or words)
    if host:
        ev["booking"] = host.rstrip("/")
    elif words:
        ev["booking"] = f'"{words.group(0)[:40].strip()}"'

    chat = next((h for h in CHAT_HOSTS if h in low), "")
    sig["chat"] = bool(chat)
    if chat:
        ev["chat"] = chat

    wa = WHATSAPP.search(html)
    sig["whatsapp"] = bool(wa)
    if wa:
        ev["whatsapp"] = "WhatsApp link" if "wa.me" in wa.group(0).lower() or "send" in wa.group(0).lower() else "WhatsApp widget"

    sig["form"] = bool(FORM.search(html))
    if sig["form"]:
        ev["form"] = "contact form"

    if TEL.search(html):
        sig["phone_visible"] = True
        ev["phone_visible"] = "tap-to-call link"
    else:
        digits = [m for m in PRINTED_PHONE.findall(_text(html)[:30000]) if 10 <= len(re.sub(r"\D", "", m)) <= 13]
        sig["phone_visible"] = bool(digits)
        if digits:
            ev["phone_visible"] = "number on the page"
    return sig, ev


def as_columns(signals: dict | None, evidence: dict | None, pagespeed: int | None = None) -> dict:
    """CSV columns: yes / no / "" (unknown), plus a short evidence line and the PageSpeed score when known."""
    signals = signals or {}
    col = lambda v: "yes" if v is True else "no" if v is False else ""
    out = {f"site_has_{k}": col(signals.get(k)) for k in ("booking", "chat", "whatsapp", "form", "phone_visible")}
    out["site_signal_evidence"] = "; ".join(f"{k}: {v}" for k, v in (evidence or {}).items())[:300]
    out["site_pagespeed"] = "" if pagespeed is None else str(int(pagespeed))
    return out
