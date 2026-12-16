"""Website-only exact route holds; no network or automatic release."""
from scripts.bg_origin_scope import IRKUTSK_ID

# Incident 191: exact origin/country/list/date; adjacent routes remain eligible.
# A reviewed resolution is required before removal.
INCIDENT_QUARANTINE = frozenset({(IRKUTSK_ID, "100410419078", "121110244039", "2027-01-11")})
