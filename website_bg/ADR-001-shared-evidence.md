# ADR-001: Shared BG evidence, independent customer channels

Date: 2026-12-15. Status: proposed architecture; no production migration.

## Context
Telegram serves Irkutsk only. Website serves all actually available origins.
Existing bot, timers, state, credentials, queues and publisher must not be
modified by website work. Both channels may share the same BG account, IP
or contractual quota; independence of processes does not prove independent
provider entitlement. HTTP 429 history requires explicit review.
The website S52 planner is offline only. The S39 deployment and HOLD
publisher work do not authorize activation. S51 sandbox acceptance failed.

## Decision
Phase A: preserve existing bot and all services. Website may reuse only
explicitly permitted, already exported observations via a read-only copy
or documented read-only interface. No dependency on private browser
sessions, credentials, direct database writes or a bot restart. No
additional BG requests. If a trusted export does not exist, keep website
network disabled rather than assume a contract or manufacture offers.
Separate website-owned storage and publication, with bounded CPU/I/O.

Phase B (requires operator authorization and separately approved migration):
one cooperating acquisition authority per actual shared quota, durable
deduplicated requests, shared hold/cooldown, conservative budgeting of
multi-request jobs, priority for existing Irkutsk workload, fair residual
coverage of other origins. All existing provider consumers must be included
in verified accounting before dispatch. No second autonomous network
consumer on uncoordinated quota. A site planner cannot grant dispatch.
If an independent authorized feed is provided, its documented budget can
be used separately only when aggregate limits are also satisfied.

Phase C: independently versioned Telegram and website projections from
immutable evidence. Website search/filter/sort/cache never triggers one
provider request per customer click. Separate delivery queues and channel
failure isolation. Shared data plane is not a shared application.

## Evidence contract
Stable identity includes provider, origin, destination, departure date,
nights, hotel/room/meal and exact party; include other fare/transport
dimensions when they affect price. A calendar is not inventory.
Reuse a price only with its exact same-observation BEST PRICE and both
green flight proofs, trusted source provenance, matching party and scope,
original observation time, current validity and permission to redistribute.
Preserve existing stricter TTL and validation rules; current public visual
gate is 15 minutes, not a seat hold. Never extend TTL on import. Unknown or
expired evidence is hidden, not classified as no stock. No raw credentials,
private provider IDs or customer data in public output.
Reference offers are not bookable or chargeable; final quote and actual
booking/payment require separate authorization and validation.

## Capacity and safety
Existing origin-queue code has minimum 180s local gap, not a proven supplier
quota. At 180s, theoretical maximum 480 completed jobs/day with zero
service time, no holds and one job per interval; real capacity is lower.
For historical 638 scopes, even one job per scope takes >31h at that
illustrative gap. Do not promise simultaneously fresh complete inventory.
Prioritize Vietnam, Thailand, China within available website capacity;
rotate every eligible city without starving remaining countries.
Parallelize only local work within resource budgets; give bot priority.
No extra paid services without approval.

## Acceptance
1. No changes to any bot file, state, service, timer or Telegram dispatch.
2. Reuse test: identical proven observation imported by two consumers,
   zero additional provider calls; expired/mismatched proofs rejected.
3. Separate website failure does not mutate bot or impede bot delivery;
   measure CPU, memory and I/O with agreed budgets on Oracle.
4. Track evidence age, unique scopes attempted, verified observations per
   provider call, dedupe hits, holds, and per-channel freshness separately.
5. Before any live network integration: prove authorized feed, aggregate
   quota/accounting, rollback and bot-first priority in isolated acceptance.
6. Before commerce: exact final quote, seller/disclosures, booking and
   payment verification. No false sale or completeness claims.

Rollback: revert website-only code and remove only its isolated staging
after review. Never reset the existing bot's state or restart its services.
