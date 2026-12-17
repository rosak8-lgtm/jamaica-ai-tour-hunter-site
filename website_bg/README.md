# Independent website BG planner (S52)

This package is deliberately separate from the existing tour bot and its
systemd units, queues, credentials, databases and Telegram. No bot imports.
No HTTP, no browser, no dispatch, no file writes. Standard library only.

Input is an explicitly supplied JSON snapshot of jointly observed date/night
pairs from an authorized website data source, not a live provider integration.
Schema: jamaica.website-bg-calendar.v1; source: BG;
classification: OBSERVED_CALENDAR_NOT_OFFERS; observed_at_utc: ISO UTC time;
scopes: list of origin_id, origin, country_id, country, slots (null = unknown,
or array of [YYYY-MM-DD,nights]), calendar_observed_at_utc (when slots known).
Registry age <=24h, calendar age <=2h. These are local planning limits,
not authorization or BG quotas. The planner checks shape/freshness, not
the provenance of an arbitrary supplied file. No invented combinations.

```sh
python3 -B -m unittest -v website_bg.test_plan
python3 -B -m website_bg.plan --snapshot /path/to/authorized-website-snapshot.json
```

All results are planning tasks, never prices, flights or inventory.
Explicitly unknown/stale scopes are counted separately. Date filtering is
UTC-based and not flight-level availability verification. Future dispatch
must independently enforce aggregate provider quotas, authorization, holds,
BEST PRICE and both green flight indicators, without modifying the bot.
Do not run a second live provider consumer without an approved independent
access arrangement and proven aggregate limit compliance.

Rollback: remove this package/its separate CI or revert the PR.
No installation or production integration in S52.

## S54 — automated read-only projection

Use only owner-approved, trusted exports (not arbitrary customer inputs).
The export directory is private and contains the existing Irkutsk exact-source,
route receipt and DOM-price JSON files and/or private-bg-scoped-staging.
The registry and directory must be current; provide explicit paths. The
existing validators are reused without modifying the bot or publisher.

```sh
python3 -B -m unittest discover -v -s website_bg -p 'test_*.py'
python3 -B -m website_bg.project_exports --export-dir /approved/export \\
  --registry /approved/registry.json --directory /approved/destination-directory.json
```

The default prints counts only. Optional --candidate prints a private paired
feed/proof envelope to stdout, not a production catalog. Do not redirect it to
existing bot or publication files. No provider calls, credential access,
service control, Git mutation, booking or payment. Local file permissions
and proof shape do not independently establish origin or redistribution
rights. Use stable export snapshots, not concurrently edited inputs. No
manager-led sales flow. Existing contact functionality is not an automated
booking mechanism. Rollback: revert website-only PR.

## S55 — isolated atomic cache

For a trusted stable export snapshot only, `python3 -B -m website_bg.cache --refresh-private-cache --export-dir /approved/export --registry /approved/registry.json --directory /approved/destination-directory.json` writes an atomic paired private snapshot under `~/.local/state/jamaica-website-engine/`. The parent must already exist and the target must be owner-only and not a symlink. No bot state or public catalog is written. `python3 -B -m website_bg.cache --read-private-cache` returns counts after rechecking expiry. An expired registry, invalid input or missing fresh evidence results in an empty/hold snapshot; readers must use current() rather than reading raw snapshot.json as inventory. Original observation and source validity times are retained. A 30-second reserve is kept before proof expiry. No public publication, scheduling, network requests or booking is enabled. The cache must be integrated into a separately reviewed website reader before production use. Rollback: revert website-only PR; remove only the isolated cache after review.

## S56 — minute-local import (no operator calls)

`python3 -B -m website_bg.minute_local` reads the existing Oracle website export paths and writes only the separate website cache. Expected holds are reported as data statuses; they do not authorize a network retry. The Python audit hook rejects socket and subprocess operations; it is defence in depth, not a general OS sandbox. Use only if those existing exports are owner-approved. The supplied user units are named jamaica-website-local-cache, use lower CPU/I/O priority, a 384 MiB memory cap and a 50-second job timeout, with a 60-second delay AFTER completion. Install only in an isolated reviewed release at ~/.local/opt/jamaica-website-engine/release; never replace existing bot or publisher units. Test the module first, verify actual resource compatibility and unit state on Oracle. No public feed, booking or payment activation. The existing authorized acquisition controller must supply fresh evidence; the local timer cannot refresh the operator registry. Rollback: disable/stop only jamaica-website-local-cache.timer and remove its own reviewed units/release after stopping its service. Preserve all existing bot/Telegram state.

## S57 — private publication staging

Run `python3 -B -m website_bg.stage_catalog` to inspect counts, or add `--stage-private` to atomically write catalog-stage.json in the existing independent website state directory. The envelope contains Pages-compatible root/shards and paired visual proof, canonical JSON digests (not hashes of arbitrary pretty-printed file bytes), and a short validity deadline. No Git write, live publication, operator call, or booking activation. Registry, directory, source scope and hotel identity must still be current. The envelope is not permission to publish; a future publisher must revalidate the current source snapshot, authorization, current time and public client compatibility before committing, and remove superseded shards atomically. A hold replaces the private stage with an empty envelope; old public assets are not touched. Rollback: revert this website-only PR; remove only the independent private stage after review.

## S58 — one local import and staging cycle

The independent minute service now refreshes its private cache, then stages the exact returned snapshot. The stage is revalidated against the current registry and directory; an input hold replaces the previous private stage with an empty envelope. The journal reports stage_status and staged_rows. Existing S56 installations need a reviewed update of the website-only release, with only its own timer paused. No existing bot service, provider ledger, live publisher or network admission is changed. No publication/booking authorization. A future publisher must check the stage deadline and compare against the current cache; a previous stage must never be consumed blindly after a failed cycle. Rollback: restore the previous independent release.

## S59 — exact price-list frontier

Group observed calendar entries by exact origin/country/date/id_price, retaining all advertised durations and alternative list identities. A candidate unit is NOT a measured HTTP call: the eventual authorized adapter must confirm that one list response covers those durations, and each tour still needs exact visual evidence. Do not multiply city/date/night combinations or skip distinct price lists. Round-robin across cities and countries, priority Vietnam/Thailand/China within city. The existing read-only v140 inspector supports only the Irkutsk file contract; the pure planner supports explicitly supplied validated multi-origin observations. `python3 -B -m website_bg.price_list_frontier --inspect-existing` prints counts only, fails closed on an expired registry and makes no supplier calls. Input scope and observation time must match the trusted attempt; unknown scopes are not zero inventory. No network scheduling, changes to existing workers, or publication. Rollback: revert website-only PR.

## S60 — FLTX reference response contract

Port of the V154 archive's `origin_queue.py` (SHA-256 `74c8b4979036946c494368dcfd27078163cd525b63f3cbf571909aa76192d217`) and `refresh.py` (`7ca1f366771a307fbdd28affd9eb336fe912476aba73461b9da12de7f7986875`). Preserves the official reference URL, strict matrix extraction without JS execution, flag >=2 rule, 12h minimum refresh interval, 24h registry TTL, 4MB decoded and wire bounds, HTTP Date/Age checks when supplied, and >50% route-count-drop review. Adds original-response completion time, digest, explicit reservation and no-redirect response metadata, a 5-minute handoff deadline, Irkutsk route presence, and strict current registry validation. `request_spec` is a due-check only; `prepare` accepts a trusted controller response in memory and returns a candidate, never writes the live registry. A metadata dict is not evidence of actual operator access or an authenticated ledger record. The common controller must add an explicitly reviewed fltx_reference operation, enforce its own aggregate admission and holds, persist reservation/result/receipt, verify provenance and commit under the existing registry writer lock with backup and compare-before-replace. Do not disguise it as browser_get or files, change the rate policy, run the old V154 network path, or fabricate completion times from historical files. No live launcher, no automatic retry, no other operator changes. Rollback: revert website-only PR.

## BG — minprice reference ranking (2026-12-17)

BG's [official price API documentation](https://export.bgoperator.ru/load-xml-prices.html)
section 5 describes a city-scoped XML hot-specials feed. The agency contact
referred JAMAICA to this documentation on 2026-12-17; it does not confirm a
numeric request quota or any equivalence to the BEST PRICE visual badge.

`controller_frontier.make_plan(..., minprice_snapshot=(raw_xml, receipt))`
accepts optional bytes from a trusted common controller, not a client upload.
The receipt schema is `jamaica.bg.minprice.receipt.v1` with origin_id,
url (the proposed HTTPS minprice endpoint), http_status=200, redirect_count=0,
completed_at_utc and body_sha256. The future controller must verify actual
response provenance, HTTPS compatibility, admission and aggregate limits.
Completion timestamp must come from actual receipt, never from import time.
The 15-minute age is a local ranking cutoff, not a price validity guarantee.

Only exact origin/country/id_price/departure/duration identities already in
the fresh, replay-linked catalog can be prioritized. Duplicate hints collapse;
missing/malformed/expired XML leaves the baseline plan intact. Hinted tasks
alternate with exploration, with existing historical ranking retained.
Neither URL nor quoted price leaves the parser. A missing hint is not proof
of no availability. No new route tasks are created or removed. The latched
gate, incident quarantine, registry freshness, visual proof and publication
restrictions are unchanged.

The controller currently supplies Irkutsk only; the parser is city-scoped,
but multi-city dispatch and real feed receipt linkage remain unimplemented.
No live transport, ledger operation, provider call, booking or public catalog
write is included. The source schema is tested using synthetic fixtures;
actual payload compatibility and yield improvement must be measured after
authorized integration. Rollback: omit the optional argument or revert this
website-only PR. No Oracle or Telegram state is changed.

Run: `python3 -B -m unittest discover -s website_bg -p 'test_*.py'`.

## BG — Oracle verified frontier handoff (2026-12-17)

`python3 -B -m website_bg.oracle_frontier` is a separate offline process,
not a dispatcher or a replacement for the Telegram service. It verifies the
exact deployed RESUME_191 source manifest (7f2e6070...), full source file set,
the historical 191/196 and chain-51 anchors, independent incident hold, and
replays the existing quiet ledger using the pinned controller reader.
The registry and ledger must remain unchanged during the snapshot. An active
batch, changed source, expired registry or inconsistent evidence is not a
reason to retry automatically. The Python audit hook blocks network,
subprocess, file mutations and advisory locks (defence in depth, not an OS
sandbox). The deployed source must remain owner-only; no live driver is called.

The default prints a redacted aggregate. `--private-plan` emits a private,
non-executable queue with all current registry scopes and exact catalog tasks;
the current replay supplies real catalog data only from Irkutsk. Missing
scopes are discovery intents, not available tours. Linked duration-level price
metrics improve ranking without emitting prices; older receipts with no
duration metric or country identity are counted and skipped for ranking.
Neither budget thresholds nor operator quotas are changed. Plans have a local
five-minute handoff deadline, not a price validity guarantee. Outputs must
never enter public feed/booking paths. No automatic retry or timer is installed.

A separate reviewed deployment bundle may stage the snapshot in an isolated
owner-only website frontier directory. Rollback is simply removing that
directory; no running service is affected. Git rollback: revert this PR.
Synthetic unit tests cover the stable snapshot, advancing ledger/registry,
receipt substitution, source pin, private permissions and real audit denial.
Oracle full replay, actual source payload compatibility, and runtime yield
are not established by these tests; confirm them using the provided
controlled one-shot invocation before any schedule or consumer is added.

## BG — independent private frontier service (2026-12-17)

The actual Oracle #223 replay returned PLANNED: 634 registered origin/country
scopes, 3 fresh catalog scopes, 2 stale, 4266 price-list tasks, 631 discovery
intents and 31753 duration memberships. These were planning counts only, not
tour inventory. The private queue expired after five minutes. An independent
local service is therefore needed to renew the snapshot without asking the
owner to run a terminal command each time.

`frontier_service` starts the pinned, read-only replay in an isolated Python
child with a 90s timeout and bounded files/address space. It atomically
replaces only the website-owned frontier.json, under the same directory lock
as #223. Missing or inconsistent source, active provider operations, malformed
output or timeout produce a private HOLD; an existing local plan cannot be
used after expiry. The child has no provider transport and invokes no driver.
A local timer runs after completion, not a second BG network scheduler.
The actual network driver still supports only the pinned Irkutsk/priority
scope. No provider quotas, Telegram services, other operators or public
catalogs are changed. The service must pass real Oracle first-run and timer
checks. No verified tour count is implied.

Rollback: disable/stop only jamaica-website-frontier.timer and its service;
remove its unit files and reviewed release. Preserve shared controller files
and all bot or provider state. Git rollback: revert this PR.


## BG — commercial evidence ranking (2026-12-17)

The owner-run commercial shadow report at ledger row 269 observed zero
budget-reference rows across 175 price receipts: 75 promising catalog hints
and 39 over-budget hints were comparable, while 61 legacy receipts were not.
83 of the 114 comparable samples might have incomplete pagination. A catalog
hint or a low absolute historical price does not establish commercial yield.

The private frontier now reads the pinned replay's exact duration budget
counts only when its per-duration and aggregate contract agrees. It does not
redefine the controller's budget policy or infer a price for another duration.
Budget references improve recheck ordering; an exact minprice hint remains
a reference, not a quote. Incomplete and unknown budget evidence stays in
exploration. Tasks where all advertised eligible durations have reported
no budget rows and no pagination warning are interleaved in a dedicated
sampled lane, not discarded. That observation does NOT prove exhaustion.
Legacy metrics without the complete budget contract retain their previous
ranking behavior and cannot become budget hits. Newer measured observations
supersede older observations of the same exact scope.

The plan exposes only classification counts and rank reasons, never the
historical prices or availability. The three queues are interleaved inside
each existing city/country round-robin, maintaining the entire eligible
frontier and incident quarantine. No network admission, provider calls,
publication, booking, bot changes or limits changes are introduced.
Synthetic regression tests verify ordering, invalid aggregate counts,
exact duration matching, partial pagination, newer negative observations,
and a 6,000-task no-starvation case. Actual budget yield and production
effect remain unmeasured.

Deployment: run the website_bg tests and one-shot pinned oracle_frontier
summary in a separate candidate release before changing the website-only
timer. Compare task identities and duration memberships with the preceding
release on the same stable replay; reject any coverage loss or safety flag
change. Validate the commercial_reference_counts sum equals price_tasks.
Do not replace the current release on HOLD or mismatch. Rollback: restore
the previous website frontier release/unit, preserving shared BG controller
and all Telegram state; revert the PR if needed.
