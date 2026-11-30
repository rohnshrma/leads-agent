# Changes: lead pipeline upgrade (leads-agent)

## 2026-11-30: website signals and optional PageSpeed
- `leadagent/site_signals.py`: from the home page already fetched (no extra requests): online booking, live chat, WhatsApp
  link or widget, contact form, phone visible. True / False / None (unknown), with short evidence ("calendly.com").
- Sent to the CRM as `site_has_booking|chat|whatsapp|form|phone_visible` (yes / no / blank), `site_signal_evidence`,
  `site_pagespeed`, and only for the business's OWN website: a site Google supplied is never graded into stored data.
- `leadagent/pagespeed.py`: mobile PageSpeed score for the best WEAK own sites, at most 15 a run (`pagespeed:` in the
  configs). Needs the GitHub secret `PAGESPEED_API_KEY` (its own free key, not the Places key); skipped without it.
- Also recorded here (merged 2026-11-26 in #9, missing from this file): India `drop_other_trades`, `lead_mix.max_per_search`,
  email-domain duplicate merge, Indian free-mail list, plain-word broken-site reasons.

## 2026-11-26: fixes from the first India run
- Overture leads are relabelled when the name plainly says another chosen type (a family dental clinic found
  under dermatology becomes a dental lead). They are still never dropped.
- `g.co` Google short links count as no website (never fetched), like maps.app.goo.gl.
- Pristyn Care added to the Indian chains.

## 2026-11-26: India (the owner's own market), Gurgaon first
- `config-in.yaml`: country IN, 9 Gurgaon areas marked `priority: true` then 14 Delhi NCR areas, 6 km radius,
  11 business types with exact Overture categories, Indian directory sites (Justdial, Practo, Sulekha...) count as no website.
- `priority_share` (0.7): runs with no typed area spend 70% of their searches on Gurgaon and 30% on the rest of NCR
  (`todays_pairs` in run.py; India does not use the CRM's Canadian queue).
- Phones: `phones.use_country("IN")` reads Indian numbers (+91, STD landlines); Canadian runs are unchanged.
- Google Text Search uses the run's country (`"... in Sohna Road, Gurugram, India"`, regionCode IN).
- Indian chains and franchises skipped (Clove Dental, Lenskart, Aakash, Kidzee, cult.fit, Livspace and more).
- Business-type check by name for the Indian types; typed areas match aliases ("Gurgaon" -> Gurugram).
- Workflow: `market: in` runs `config-in.yaml`. Tests: `tests/test_india.py`.

## What changed
- **Sources:** Google Places (Text Search, only inside a shared call budget kept by the CRM backend), then Overture on every fetch (cached per area), then OpenStreetMap. Merged and de-duplicated in memory by place id, phone, website domain, then name within 75 m (branches more than 5 km apart are never merged).
- **Google data is held in memory only.** A Google lead leaves the agent as place_id, source, score, type and time. The field mask is exactly the approved list; a test fails if it changes.
- **Leads with no phone are kept** and marked `phone_status = missing`. A phone is looked for in this order: Google results already fetched, one Places lookup (if budget remains), the lead's own website (one page, `robots.txt` honoured, 10 s, strict pattern; never social or directory sites). Phones are saved as +1XXXXXXXXXX.
- **Overpass:** three mirrors from config, backoff with jitter (2, 5, 12 s), `Retry-After`, matching query and HTTP timeouts, large areas split into tiles, at most 2 requests at once, and a failed search is recorded as failed, never as 0 results.
- **Public-repo hardening:** read-only token, only `workflow_dispatch` and `schedule`, per-market concurrency, 45-minute timeout (the agent stops itself at 40 and requeues the rest), no artifact upload, a cache holding only Overture open data and pip packages, counts-only logs with a masking filter, chunked ingest, and a failed delivery now fails the step.
- **Email scraping removed** (the auditor no longer reads emails from websites; finder rows carry no email).
- **Safe fetching:** public addresses only, every redirect re-checked, no social or directory sites, `robots.txt` honoured.

## Settings (config-ca.yaml)
| Setting | Default |
| --- | --- |
| `discovery` | `[google, overture, overpass]` (US config: `[overpass]`) |
| `overpass.mirrors` / `tile_km` | three mirrors / 25 |
| `overture.cache_dir` | `cache/overture` |
| `max_places_per_query` | 100 (was 40) |
| `google_verify.enabled` / `max_per_run` | true / 15 (US: false) |
| `output.write_html` | false |
Removed: `google_verify.monthly_call_cap`, `keep_google_fields`, `quality_filters.require_phone`.

## Secrets and variables
`CRM_URL` (secret preferred, variable still works), `CRM_INGEST_TOKEN`, `GOOGLE_MAPS_API_KEY`. New workflow input `provinces` (set by the CRM).

## Compliance fixes (existing code that broke the rules)
- The workflow uploaded the lead CSV and HTML as public artifacts and printed business names in the log. Both removed.
- The lead ledger was cached between runs (lead ids in a cache). Removed; the CRM de-duplicates.
- The Google check kept its own call counter in a cached SQLite file (could reset, double-spend). Now uses the backend budget.
- The auditor harvested email addresses from business websites. Removed.
- A missing phone cost 25 score points, which pushed leads under the minimum and dropped them. No longer.

## Not done / notes
- Provincial statutory holidays are not built in.
- Overture was not downloaded for real in tests (mocked); the first real run will download and cache it.
- No `LICENSE` file was added (public code is visible but not licensed for reuse). Add one only if you want to.
- Old runs' artifacts may still be visible on GitHub until they expire; delete them from the Actions tab.
