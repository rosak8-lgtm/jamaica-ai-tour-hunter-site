# JAMAICA S03 — ANEX priority, PEGAS STOP (2026-12-04)

- PEGAS: the browser no longer loads application-reference.json. Publisher defaults to empty PEGAS projection even if its legacy enable flag remains set. This is a site publication policy, not a systemd action. Retain R91.1 park and check timer status after reboot.
- BG: existing discovery, sharded catalog, and visual eligibility unchanged.
- ANEX: independent normalized site feed and an_ IDs; shared country/date/night/party filters and detail page. No supplier branding in UI.
- No API endpoints invented. A01–A06 synthetic outputs are not live evidence; use the existing ANEX project for transport and search/recalculate, once Russian operator authorization and actual API contract are verified.
- The public feed ships empty and is disabled. No customer inquiry, booking or payment for ANEX yet; use agency direct contact once S01–S02 is deployed.

## Owner-controlled server handoff (future live producer)

Private folder ~/.local/share/jamaica-oracle-catalog/private-anex-site mode 0700; evidence.json regular owner-only file mode 0600. Atomic replacement by the reviewed producer only. Never write a private response to GitHub. Schema jamaica.anex-site-private.v1, source_verified=true, publication_approved=true, rows array (max 5000). Each row contains provider=ANEX, evidence_type=AUTHORIZED_LIVE_OPERATOR_RESPONSE, synthetic=false, party={adults:2,children:0,child_ages:[]}, booked=false, reserved=false, payment_required=false, offer_key (opaque), origin/country/hotel/room/resort, depart_date, nights, currency=RUB, final_total_rub (integer), observed_at_utc (actual observation, no renewal), evidence flags defined in backend/anex_site_handoff.py. Both transfers, filters, cheapest eligible selection, exact recalculation, mandatory fees, same itinerary must be established. These are internal normalized fields, not ANEX endpoint names.

Enable JAMAICA_ENABLE_ANEX_SITE_HANDOFF=yes only after the real producer and written publication scope are reviewed. Default remains off. Freshness 15 minutes; same-day departure, conflicts and Vietnam 45/60 excluded. Rows only reference prices, not confirmed bookings. No operator secrets, source IDs or personal data published. The flag is an operator-controlled production gate, not independent verification of authenticity. A compromised producer could falsify evidence; never enable with test or manual fabricated payload.

## QA

Run from repository root:
```
node scripts/test-application-reference.mjs
python3 -B -m unittest -v backend.test_anex_site_handoff backend.test_oracle_site_publisher
```
Browser test: scripts/test_application_reference_browser.py (Playwright Chromium); synthetic intercepted fixture only. Full CI must pass before merge. No production deployment or live ANEX search performed by this patch.
