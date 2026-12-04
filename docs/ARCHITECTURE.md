# Architecture (as built, v1.1): Water Loss & Leak Prioritization Command Platform

> Source of truth: the NeuraHack problem statement and the team's implementation brief (v1.1 alignment). The
> referenced `ARCHITECTURE11.md` / `ARCHITECTURE_v3.md` files were not present in the build workspace; every formula
> below is taken from the brief and is implemented and tested as written. Deviations are listed in §11.

## 0. The core problem
The data is tiny (~20 starter metric rows). The engineering problem is:

> Turn a few **unreliable, late, contradictory, multilingual** signals into a queue a coordinator can act on,
> under a hard crew limit, showing **risk, evidence strength and crew feasibility separately**, and keeping every
> decision **traceable, reversible and owned by a human**.

| # | Sub-problem | Design answer |
|---|---|---|
| 1 | Time and validity | Bitemporal facts (`observed_at` / `ingested_at`), quality overlays as separate events, per-feed freshness watermark, replay clock `as_of` (≠ wall-clock `created_at`) |
| 2 | Entity resolution | Normalise → concept tokens → hint / gazetteer / polygon / centroid resolution → time- and place-aware duplicate clustering |
| 3 | Uncertainty and conflict | Each role emits a **structured evidence object** with explicit mass mappings; fusion = reliability discounting (once) + **order-independent multi-source Yager** combination → Bel / Pl / ignorance / conflict / BetP, then a **published policy table** that decides actions |
| 4 | Constrained ranking | **Fixed-anchor weighted risk score** (AHP weights, de-duplicated criteria, no rank reversal); separate **evidence strength**; separate **crew feasibility** from an exact capacity-constrained assignment |
| 5 | Staying correct | `ingest_batch` with file hash (idempotent), row-level rejections, one transaction + one ranking run per replay bundle, append-only case events, circuit breaker + fallback with its own version, metrics and JSON logs |

**Framework:** both services use **Starlette** (the ASGI core FastAPI is built on) + uvicorn. This keeps the image
small, and the whole stack could be run and tested in our build environment. The circuit breaker, Prometheus
exposition and load tester are small in-repo modules with no extra dependencies.

**Out of the build (deliberately):** Gemini/LLMs (templates are deterministic, offline and auditable), Isolation
Forest, learned hydraulic weights, a file-watching worker, Kafka/Kubernetes/Postgres/Redis.

## 1. Deployment view (`docker compose up`)

```mermaid
flowchart LR
  DP[Data_Pack + generated history] -->|CLI / upload / replay button| API
  subgraph API[api :8000 Starlette - source of truth]
    ING[Ingest + JSON-schema validation\ningest_batch, rejections]
    DB[(SQLite WAL)]
    CASES[Cases: append-only events]
    CREW[Crew feasibility\nexact assignment]
    FB[Fallback ranker v-fallback]
    UI[Operator UI\nstatic HTML/JS + SVG map, offline]
  end
  API -->|snapshot JSON, breaker| INTEL
  subgraph INTEL[intel :8001 Starlette - stateless]
    R1[Role 1 Temporal NRW]
    R2[Role 2 Hydraulic + operational]
    R3[Role 3 Citizen NLP]
    FU[Fusion: DS + policy table]
    RK[Risk ranking: fixed-anchor weighted]
  end
  INTEL -->|ranked run JSON| API
  API --> PROM[Prometheus + Grafana\noptional profile]
  INTEL --> PROM
```

| Service | Owns | Failure behaviour |
|---|---|---|
| `api` | All DB writes; ingest and replay; replay clock; cases and audit; crew feasibility; fallback ranker; UI; explanations | DB error → last-good snapshot, read-only banner, retries. Always shows the latest **saved** run, never blocks on `intel` |
| `intel` | Pure function: snapshot → role evidence, fusion, risk ranking | Called through a 3-state circuit breaker (closed → open after 3 failures → half-open probe after 30 s). While open, `api` uses the fallback ranker |
| `prometheus` / `grafana` | Metrics, provisioned dashboard | Optional profile (`--profile monitoring`) |
| `locust` | Load test | Optional profile (`--profile loadtest`) |

`intel` never touches the database file (single writer, no shared ownership).

## 2. Data model (SQLite, WAL)
| Group | Table | Notes |
|---|---|---|
| Reference | `dma`, `critical_site`, `crew`, `landmark` | Polygons only for GUL-014 and MDP-007; other DMAs are **marked as centroid-only** in the UI |
| Source facts | `metric` | key `(dma_id, observed_at)`; `record_source` = original / generated / scenario / generated_completion; `batch_id`; `ingested_at`; `ground_truth_tag` stored, never read by ranking |
| | `pressure_event`, `sensor_status`, `report`, `work_order` | `"null"` → NULL; derived report fields (`lang_detected`, `dma_resolved`, `resolve_method`, `ambiguous`, `concepts`, `cluster_id`, `complaint_type`) |
| Ingestion | `ingest_batch` | `batch_id`, file name, **sha256**, entity, `replay_session_id`, accepted/rejected/duplicate counts, status. Same hash twice → no-op |
| | `rejection` | batch, row number, raw row, reasons (replayable dead-letter table) |
| | `data_quality_event` | `dma_id`/`sensor_id`, flags, `effective_at`, **`effective_until`** (NULL = open), source batch. **Never overwrites** the reading (scenario C); a later `live` status or clean reading **closes** the open flag event, so stale flags cannot outlive a recovery |
| Replay | `replay_session` | scenario id, started_at, as_of before/after, status |
| Intelligence | `ranking_run` | `run_id`, `replay_session_id`, **`as_of`**, **`created_at`**, `input_watermark`, `input_summary`, `baseline_version`, `policy_version`, `model_version` (`intel-1.1` or `fallback-1.0`), `intelligence_status`, `fallback_used`, latency |
| | `ranking_item` | rank, risk 0–100, factor contributions, evidence strength (band + reasons), belief interval, conflict K, patterns[], `review_required`, recommended action, crew feasibility, **rank change vs previous run + reason** |
| | `role_evidence` | one row per evidence item (see §4.0), linked to `run_id` |
| Operations | `case_event` (append-only) → `case` (projection) | owner, sent_to, next_step, status, sla_due; undo = compensating event |

A replay bundle is applied in **one transaction**, then exactly **one** ranking run is produced, so the UI never
shows a half-applied scenario.

## 3. Ingest
* Validators come from the JSON schemas plus semantic checks: UTC timestamps; `dma_id` in master; numbers ≥ 0;
  flags from the enum (split on `|`); literal `"null"` → NULL. `invalid_ingest.csv` → 6/6 rejected, each with
  its reason.
* Entry points: CLI `python -m app.ingest FILE`, `POST /ingest/{entity}`, `POST /scenarios/{A-E}/replay`,
  `POST /scenarios/reset`. Replaying the same scenario twice creates no duplicates (batch hash + natural keys).
* **Scenario C:** apply sensor status + `last_live_at`; overlay rows → `data_quality_event` at 18:00Z; readings
  keep their original `observed_at`.
* **Scenario E:** case event `wo.closed` (owner kept; closed_at, resolution, notes recorded) + new metric → new run.
  Closed work orders no longer count towards urgency.
* **Clock:** `as_of` = the latest event time in the loaded data (baseline load: 2025-12-01T16:14Z, the last
  sample report), advanced by replays (B/C → 18:00Z, E → 20:15Z); all staleness and SLA countdowns use `as_of`.
* **SLA:** on first import `sla_due_at = snapshot_as_of + sla_hours_remaining` is stored once; afterwards
  `hours_left = sla_due_at − as_of` (never the wall clock).
* **Feed watermark:** `fresh_until = last_live_at + expected_interval` per sensor; values are always displayed as
  value + observed time + quality.

## 4. Intelligence (`intel`)

### 4.0 Role output contract (agree on this before writing code)
```json
{
  "role": "temporal_nrw | hydraulic_ops | citizen_nlp",
  "role_version": "1.0",
  "dma_id": "DMA-GUL-014",
  "status": "available | degraded | insufficient_data | unavailable",
  "observed_at": "2025-12-01T00:00:00Z",
  "inputs_quality": {"freshness": "fresh | stale | offline | unknown", "last_live_at": "...", "age_min": 0,
                     "baseline_days": 28, "baseline_generated_share": 0.93, "location_confidence": 1.0},
  "patterns": [{"name": "suspected_physical_loss", "status": "active", "strength": 0.0}],
  "mass": {"LEAK": 0.0, "ARTIFACT": 0.0, "DEMAND": 0.0, "NORMAL": 0.0, "LEAK|DEMAND": 0.0, "THETA": 1.0},
  "evidence": [{
    "evidence_id": "ev-…", "source_type": "metric | pressure | report | work_order | sensor",
    "source_record_ids": ["…"], "observed_at": "…", "ingested_at": "…", "kind": "measured | derived",
    "status": "supports | contradicts | unknown", "hypothesis": "LEAK",
    "value": 21.5, "baseline": 18.6, "unit": "kL/h", "explanation": "Night flow +15.6% vs 28-day baseline (z=10.8)"
  }],
  "limitations": ["baseline 44 days, 93% generated"]
}
```
Rules: roles report **raw evidence mass only**; reliability discounting happens **once**, in fusion (§4.4), from
`inputs_quality`. `insufficient_data` / `unknown` put all mass on THETA. They are never "normal".

**Frame of discernment** Θ = {LEAK, ARTIFACT, DEMAND, NORMAL}, mutually exclusive explanations of a DMA's state:
LEAK = *physical loss present* (with or without extra demand); ARTIFACT = *data/billing artifact only*;
DEMAND = *demand change only*; NORMAL. Co-occurring patterns (scenario D) are reported separately as
**multi-label patterns**; in the frame they resolve to LEAK.

**Source ownership (independence):** Role 1 = DMA flow/meter observations only; Role 2 = pressure sensors + work
orders only; Role 3 = citizen reports only. No record feeds two roles.

Strength helper used below: `s(z) = clip((z − 2) / 4, 0, 1)` (z = 2 → 0, z ≥ 6 → 1), with robust z capped at ±10.

### 4.1 Role 1: Temporal NRW (statistics)
* Baseline: median/MAD over the previous 28 **clean** days (past only, chronological; excludes flagged rows and
  days the detector already marked anomalous). Reports `baseline_days` and `baseline_generated_share`.
* Estimators (units kept separate): **night flow** `z_nf` (kL/h) and the night-flow ratio `NF/(inflow/24)`;
  **apparent daily balance** `z_bal` from `inflow − consumption` (kL/day); consumption `z_c` (kL/day).
* Detectors: modified z-score; one-sided CUSUM on robust z of night flow (k = 0.5, h = 5); EWMA (λ = 0.3, L = 3
  limit ≈ 1.26) → `gradual_trend` early-warning pattern (ℓ ≥ 0.35); **one-step burst detector**: robust z of the
  day-on-day night-flow jump (against the baseline's own day-to-day changes) > 4 while z_nf > 2 → `sudden_burst`
  pattern + evidence (no mass term). Every role output's mass is validated (non-negative, total exactly 1). Night-flow ratio
  `NF/(inflow/24)` is reported as a diagnostic (same meters, not a separate evidence source).
  The robust scale is floored at 1.5× the measurement resolution (values are recorded to 0.1) and at a relative
  floor (night flow 2%, consumption 1%), because the MAD of rounded data underestimates noise on small DMAs.
  CUSUM and EWMA **restart after each signal**, so a repaired leak cannot keep a DMA in drift for weeks. Both fixes
  came from `scripts/validate.py` (false-alarm days 37 → 2).
* **Graded leak evidence:** both estimators must no longer agree before anything is reported.

  | Estimators | Pattern | Leak strength `ℓ` |
  |---|---|---|
  | Night flow and balance both up | `suspected_physical_loss` (strong) | `min(s(z_nf), s(z_bal))` |
  | Night flow up only | `possible_physical_loss` | `0.6·s(z_nf)` |
  | Balance up only | `possible_loss_anomaly`: check data quality | `0.4·s(z_bal)` |
  | Contradict (one up, other strongly down) | `estimators_conflict` → review | 0, mass to THETA |
  | CUSUM alarm on night flow | `persistent_drift` | `ℓ = max(ℓ, 0.5)` |

* Other multi-label patterns: `billing_artifact` (strength `a` = 1 if `billing_batch` flag, else
  `s(−z_bal)·s(z_c)`), `demand_surge` (strength `d = s(z_c)·(1 − a)` with night flow flat or rising).
* **Mass mapping:** `m(LEAK)=0.8ℓ`, `m(ARTIFACT)=0.8a`, `m(DEMAND)=0.6d·(1−ℓ)`,
  `m(NORMAL)=0.7·(1 − max(ℓ,a,d))` if the latest row is clean, else 0. If the sum exceeds 0.95 the masses are
  scaled to 0.95; the remainder is THETA.
* **Estimated additional loss indicator: proxy range.** It shows both estimates separately:
  ΔL = balance − baseline balance (kL/day) and ΔN = (NF − baseline NF) × 24 (kL/day, assumes the uplift persists
  all day). The range [min, max] is labelled a *proxy*, not measured leakage. Legitimate night consumption is not
  in the data, so the DMA's own baseline night flow stands in for it.
* Validated chronologically on `data/validation` by `scripts/validate.py` (reproducible; numbers in
  `docs/VALIDATION.md`).

### 4.2 Role 2: Hydraulic and operational (transparent rules)
Fixed, documented rules, no learned weights. There are 3 real pressure events, and learning from our own generated
labels would only prove the model can fit our generator. A logistic model may run in **shadow mode** in the
validation report only.

| Evidence | Mass |
|---|---|
| Pressure event active or ended within 24 h of `as_of`: high / medium / low | `m(LEAK|DEMAND)` += 0.5 / 0.35 / 0.2 (a pressure drop fits a leak or high demand) |
| Open `suspected_leak` work order older than 7 days | `m(LEAK)` += 0.15 |
| Feed live, no pressure event in 72 h | `m(NORMAL)` += 0.3 |
| Feed stale/offline, or no sensor | No mass from absence: "no event" ≠ "normal pressure" |

Masses are capped at 0.95; the rest is THETA. Values are labelled `measured` (kPa, timestamps) or `derived`.

**Work orders, counted once (chosen treatment, tested in `test_work_order_age_not_double_counted`).** A work order
has two meanings: its *type/status/age* ("an unresolved suspected leak for more than 7 days") is leak **evidence**
here, and its *SLA* is operational **urgency** in ranking. Age would otherwise count twice, so for a work order that
Role 2 used as evidence the ranker uses **only its SLA** for urgency and drops the age term; other open work orders
use `max(SLA urgency, age urgency)`. Each queue item shows this per work order (`urgency_detail`).

### 4.3 Role 3: Citizen NLP
1. Normalise (NFC, Bangla digits, case); detect the real script and Banglish markers (ignore the given label).
2. Concept tokens (BN / Banglish / EN lexicon): WATER, PRESSURE, NONE, LOW, LEAK_VISIBLE, DIRTY, BILL, FLOOD.
3. Resolve the DMA: valid hint → gazetteer alias (exact, then fuzzy ≥ 0.85) → point-in-polygon (2 DMAs) → nearest
   centroid only if ≤ 600 m and the second-nearest is ≥ 2× further → otherwise **ambiguous → review** (bare
   "Mirpur" is never guessed). Each step sets `location_confidence` (1.0 / 0.9 / 0.9 / 0.6 / 0).
4. Complaint type from concepts; billing and waterlogging are not supply evidence.
5. **Union-find incident grouping.** Two reports are linked only if they resolve to the **same DMA** (unambiguous
   location) and are **≤ 2 h apart**, and one of: explicit `duplicate_of` (explicit duplicate link); TF-IDF character
   3–5-gram cosine **≥ 0.6** (algorithmic duplicate link); or an **equal, non-empty concept signature** (complaint
   type + the supply concepts WATER/PRESSURE/NONE/LOW/LEAK_VISIBLE; BILL/FLOOD/DIRTY words do not split it). Linked
   reports are merged with union-find so chains merge consistently. Ambiguous-location reports are never merged;
   they flag every candidate DMA for review. A broad place word shared by several DMAs' aliases ("Mirpur") is
   detected from the gazetteer, not hard-coded.
6. Shown separately: **raw submissions → explicit duplicate links → algorithmic duplicate links → distinct
   incidents** (with each incident's report IDs); the channel is provenance only (**no channel credibility weights**).
7. **Count anomaly** on distinct supply incidents in a 6-h window vs the DMA's historical rate. The dispersion
   index (variance/mean of historical 6-h counts) is checked first: ≤ 1.5 → Poisson upper tail; > 1.5 → negative
   binomial (method of moments); fewer than 20 historical windows → empirical threshold. The p-value measures how
   **unusual the count is**, not the probability of a leak.
8. **Mass mapping:** `c = clip((−log10 p − 1)/3, 0, 1)` (p = 0.1 → 0, p ≤ 1e-4 → 1).
   `m(LEAK|DEMAND)=0.6c` (a complaint can't separate leak from demand); `m(LEAK)` += `0.2c` if a distinct
   incident is a visible leak. No reports → all THETA (silence is not evidence of normal).

### 4.4 Fusion
**Reliability (computed once, here):**
* α₁ (temporal) = 0.9 if the latest reading is clean, 0.5 if `stale/estimated/interpolated`, × 0.9 if the baseline
  is > 50% generated.
* α₂ (hydraulic) = live 1.0; stale `0.6·exp(−age_h/6)`; offline 0.1; no sensor 0.
* α₃ (citizen) = mean `location_confidence` of the incidents.
* A role that is `unavailable` or disabled gets α = 0.

Discounting: `m'(A) = α·m(A)`, `m'(Θ) = 1 − α + α·m(Θ)`.

**Combination: multi-source Yager in one operation**, order-independent: for every triple of focal elements
(B₁, B₂, B₃) from the three discounted roles, the product `m₁(B₁)m₂(B₂)m₃(B₃)` goes to `B₁∩B₂∩B₃`. If the
intersection is empty it goes to the conflict K, and K is then added to Θ. (At most 6³ = 216 terms, so it is
cheap and exact.)

**Outputs:** `Bel(LEAK)`, `Pl(LEAK)`, ignorance = Pl − Bel, conflict K, and the **pignistic** value
`BetP(LEAK) = Σ_{A∋LEAK} m(A)/|A|` (Smets) for decisions. Total ignorance gives BetP = 0.25, not 1, so an unknown
DMA does not jump to the top. Labelled **evidence strength**, not a calibrated probability.

**Decision layer: published policy table (`policy 1.0`):**

| Temporal NRW | Hydraulic | Citizen | Verdict | Action |
|---|---|---|---|---|
| Physical-loss signal | Stress | Incidents present | Corroborated suspected loss | Acoustic verification (crew) |
| Normal | Normal / live | Incident spike | Report-driven suspicion | **Verify first** (pressure check, contact reporters), `review_required` |
| Physical-loss signal | Stale / offline | Any | Suspected loss, **degraded evidence** | Verify feed + acoustic. **Only pressure evidence is frozen** at `last_live_at`; temporal and citizen evidence keep refreshing and the priority is recalculated with the stale caveat |
| Billing artifact | Normal | None | Data artifact | Meter / billing data review, no leak crew |
| Physical loss + demand surge | Any | Any | Multi-cause event | Acoustic verification; note demand context |
| Possible loss (one estimator) | Any | Any | Possible loss, partial evidence | Investigate; check meter data quality |
| Estimators conflict / insufficient data | Any | Any | Unknown, not normal | Review; never auto-downgraded |

Overrides: ignorance > 0.4, conflict K > 0.3, or an ambiguous location → `review_required`. Strength band: High if
`Bel ≥ 0.6` and ignorance ≤ 0.25 and no cap; Medium if `BetP ≥ 0.4`; else Low. Stale → capped at Medium; offline
→ Low. A role down → fuse the rest and list the gap. **No auto-dispatch, ever.**

### 4.5 Three separate outputs per DMA
1. **Risk priority 0–100**, a **fixed-anchor weighted sum** `Σ wⱼ·xⱼ` (replacing TOPSIS: every contribution is
   exact, and adding a DMA never changes another DMA's score, so no rank reversal). Criteria are de-duplicated so no
   observation counts twice (complaints act only through Likelihood):

   | Criterion | Weight (AHP, CR 0.008) | Normalisation (fixed anchors) |
   |---|---|---|
   | Likelihood | 0.348 | `100·(BetP(LEAK) + 0.5·BetP(ARTIFACT))`, so artifacts stay visible for meter review. BetP is a belief-derived decision value, not a calibrated probability; total ignorance gives 37.5, never 100 |
   | Magnitude | 0.255 | proxy-range midpoint: 0 kL/day → 0, ≥ 150 kL/day → 100 |
   | Consequence | 0.255 | sites: hospital 40, clinic 30, school 20 (cap 70) + population `30·min(1, pop/60 000)` |
   | Urgency | 0.142 | open WOs only: SLA overdue → 100, else `clamp(100·(1 − hours_left/120), 0, 100)`; age `clamp(5·days)`; max of the two. `hours_left = sla_due_at − as_of`, never the wall clock |

   The weights are a documented policy checked against scenarios A–E, not universal truths. `scripts/validate.py`
   includes a **sensitivity test** (±20% on each weight) reporting top-3 stability.
2. **Evidence strength** High / Medium / Low with reasons ("Medium: pressure feed stale since 14:32").
3. **Crew feasibility** `assignable (CREW-N1)` / `queued: no eligible crew in shift` / `capacity full`. Exact
   search over crew type, status, shift window, `max_jobs_per_shift` and existing assignments; proposals only.

Each item stores the **rank change vs the previous run** and why.

## 5. Cases
States `proposed → assigned → acknowledged → in_progress → resolved → closed`, plus `escalated` from any active
state; `closed → proposed` reopens. Validated transitions; a note is required for every transition, an owner for
`assigned`, a target (`sent_to`) for `escalated`. Every change is an append-only `case_event` (actor, actor role,
`as_of`, `created_at`, payload, policy version); `case_projection` is rebuilt from the events
(`POST /cases/rebuild`). **Corrections** (`POST /cases/{id}/correct`) append a compensating `case.correction` event
holding the new and previous values; history is never edited. Each case shows **sent to / owner / next step /
status / `sla_due_at`** (stored once at import = snapshot `as_of` + supplied hours remaining); `GET /cases/{id}/audit`,
`GET /audit/export.csv`.

### 5.1 Crews and staff (v1.3)
Crews (`crews.csv`), their **staff** (`crew_member`, a synthetic roster in `data/generated/crew_members.csv`) and every
**crew-to-case assignment** (`crew_assignment`) live in SQLite; every change is an append-only `crew_event`
(`app/crews.py`). A crew's live state is computed from the database and the data clock:
`free → on a job → at job limit`, or `off shift` (status or outside its shift hours), `busy with other work`,
`nobody on duty` (no staff member on duty). Choosing a crew as a case's owner in `assigned`/`escalated` checks it can
go (409 with a plain reason otherwise) and writes the assignment **in the same transaction** as the case event;
`resolved`, `closed`, reopening, handing the case to a team, or the work-order feed closing it releases the crew.
The ranker sees only crews that can take work, with their remaining job slots, so crew suggestions for other areas
change as crews are sent. `POST /crews/{id}/status` (note required; refused while the crew is on a job) and
`call_in: true` (an extra shift of 1–12 h from the data time) are recorded. Staff can be added and their duty status,
role or crew changed (`POST /staff`, `POST /staff/{id}`; names validated, never written to logs or audit payloads).

### 5.2 Activity log (v1.3)
`activity_log` records **screen clicks** (batched from the browser via `POST /ui-events`, validated, no typed text),
**changes** (every event-bus event), **writes** and **reads** (every API call except the live stream and status
polls, with status, duration, session and actor). A background writer batches rows every 0.5 s; while the database is
(simulated) down rows wait in memory and are saved when it returns. The log survives a demo reset and is pruned
beyond 100 000 rows. `GET /activity-log?kind=&q=&case=&crew=&dma=&before=`, `GET /activity-log/export.csv`.

### 5.3 Case board and counters (v1.3)
`GET /cases?filter=open|needs_owner|with_crew|proposed|assigned|in_progress|escalated|resolved|overdue|closed|all
&sort=priority|updated|deadline|created|status|area&q=` and `GET /cases/summary` (all counters, computed in SQL).
`GET /cases/{id}` returns everything the case-summary panel shows. "Without an owner" means `owner` is empty; v1.2
counted every case at the first step, which included a work-order case that already had an owner (3 instead of 2).
While the database is down every write returns 503 with a plain message.

## 6. API (`api`)
`/health` `/ready` `/metrics` `/version` · `GET /queue` · `GET /dma/{id}` · `GET /alerts/{dma}?lang=bn|en` ·
`GET|POST /cases` · `POST /cases/{id}/transition` · `GET /cases/{id}/audit` · `GET /audit/export.csv` ·
`POST /ingest/{entity}` · `GET /ingest/rejections` · `GET /ingest/batches` · `POST /scenarios/{A-E}/replay` ·
`POST /scenarios/reset` · `POST /admin/faults` · `POST /cases/{id}/correct` · `POST /ingest/pressure_feed_status` ·
`GET /cases/summary` · `GET /cases/{id}` · `GET /crews` · `POST /crews/{id}/status` · `GET /crews/{id}/history` ·
`GET|POST /staff` · `POST /staff/{id}` · `POST /ui-events` · `GET /activity-log` · `GET /activity-log/export.csv`
(JSON feed document). Aliases: `/ingest/reports`, `/ingest/metrics`. All under `/api/` in the build. Every ranking
response carries `as_of`, `run_id`, `policy_version`, `model_version`.

**Framework.** Both services are ASGI apps built on Starlette routes. When FastAPI is installed (it is in
`requirements.txt`, so Docker and the start scripts install it) the app object is `FastAPI(...)`; otherwise plain
`Starlette(...)`. `/api/version` and intel `/health` report which one is running. The build environment had no
internet, so only the Starlette path was executed there.

**Transactional replay.** `db.transaction()` is nestable; `replay()` wraps the whole scenario bundle (all files +
clock advance + replay session) in one SQLite transaction, then produces exactly one ranking run. A failure in any
file rolls back the whole bundle (`test_replay_bundle_is_all_or_nothing`). The queue only ever shows saved runs.

**Database errors.** Reads of the latest run retry with exponential backoff (50, 100, 200 ms); after that the last-good
run is served read-only with a banner naming its run and `as_of`.

## 7. Operator UI ("Leak Priority Desk": single page, plain language, live)
* **Header:** one plain-language status ("All systems normal", "Backup ranking in use", "Database offline: read-only",
  "Some analysis switched off", "Some data is out of date"); click it for the technical chips (ranking source, circuit
  breaker, each role, database, policy/model versions, run id). A **Live** indicator shows the push connection and
  how fresh the screen is. Data time (replay clock, UTC and Dhaka), EN/বাংলা, **Demo controls**, **Help**.
* **Banner:** only when something is wrong, in plain words, with a one-click **Stop the simulation** / **Turn it back
  on** button for simulated failures and a live countdown to the next intelligence retry for real ones.
* **At a glance:** areas needing attention (click to filter), the most urgent area (click to open), open cases (and
  how many still need an owner), crews free, and a one-sentence **What to do now**.
* **Areas by risk:** cards with rank, area name, priority 0–100 with High/Medium/Low, a plain-language verdict
  ("Likely leak: several sources agree", "Many complaints, but meters look normal: check on site first"), the next
  step, badges (needs a human check, evidence Strong/Moderate/Weak, crew, case status, stale sensor, complaints →
  incidents, rank change) and a thin factor bar. Search box and All / Need attention filter.
* **Area details (tabs):** *Summary* (verdict, priority/evidence/crew tiles, **What you need to decide**, suggested
  next step, EN/BN control-room message with Copy), *Why this rank* (supports / goes against / unknown, the
  Bel–Pl "how sure" bar, the four priority factors, per-source details with provenance, glossary), *Readings* (night
  flow and balance vs normal, data-quality warnings with their validity window, sensor, work orders, critical sites),
  *Map* (**Leaflet** when it can be loaded: local copy from `python scripts/vendor_leaflet.py`, else the CDN; otherwise
  an offline SVG map with polygons for the 2 supplied DMAs and dots for the others).
* **Follow-up:** the case stepper (New → Assigned → Seen → Working → Fixed → Closed, or Escalated), owner, deadline
  counted from the replay clock, note (required), only the allowed next actions, and the history. A live update never
  wipes a note being typed.
* **Live activity:** every change as it happens (scenario loaded, file received, case moved, intelligence lost/back).
  **Data log** (collapsed): rejected rows with reasons, files received, ranking runs.
* **Demo controls** (side drawer): scenarios A–E, Holdout, Bad data file, with one-line descriptions; switches to
  simulate intelligence offline, database offline or a role switched off; **Clear all problems**; **Re-rank now**;
  **Reset demo** (in-page confirmation; also clears every simulated problem and the circuit breaker).

### 7.1 Live updates (no refresh, no polling delay)
* `app/events.py` keeps an in-process event bus (last 500 events, sequence numbers). Handlers publish on every
  screen-relevant change: ranking run (with "lost"/"back" wording when the source flips), simulated faults, reset,
  replay, ingest, case created/moved, circuit-breaker transitions, and the supervisor's intelligence health changes.
* A watcher thread compares `service.status()`'s fingerprint every 0.5 s (`WATCH_S`) and publishes a `state` event for
  anything not announced explicitly (e.g. the breaker cool-down ending).
* `GET /api/events` streams the bus as Server-Sent Events (heartbeat every ~15 s, reconnect after 5 min, resume from
  `Last-Event-ID`; if the server restarted, it resumes from "now" and the `hello` event resyncs the screen).
  `GET /api/activity` returns the recent events. The supervisor probes intelligence every 1 s (`AUTO_RECOVER_S`).
* The browser subscribes with `EventSource`, coalesces reloads (never two at once), and falls back to polling
  `/api/status` every 2.5 s while the stream is down. Measured in the browser test: simulated failure visible in
  0.1 s, real intel crash in 1.5 s, recovery in 0.9 s, API restart reconnected in 1.5 s, no clicks.
* Timing middleware is pure ASGI (no response buffering), and uvicorn uses `timeout_graceful_shutdown=3` so open
  streams never block Ctrl+C or `docker compose stop` (measured 3.5 s).

## 8. Resilience matrix
| Failure | Behaviour |
|---|---|
| `intel` down | Breaker opens; fallback ranker (`fallback-1.0`, its own provenance); banner; everything `review_required`; half-open probe restores it. A background supervisor (`AUTO_RECOVER_S`, default 1 s) re-ranks automatically when intel returns or disappears, and the change is pushed to every open screen over `/api/events` (§7.1), so no click is needed. **Reset** also clears every simulated failure and closes the breaker |
| One role down | Fuse the rest; the gap is shown; strength lowered |
| Pressure stale | Keep the last valid measurement and its time; rank frozen; strength ≤ Medium |
| Pressure offline | Hydraulic evidence unavailable (THETA); strength ≤ Low |
| Invalid ingest | Row-level rejection with reasons; the rest loads |
| DB error | Last-good snapshot with timestamp, read-only |
| Old intelligence | Never re-labelled as new: every item shows its `run_id` and `created_at` |

## 9. Observability, testing, load
* Metrics (hand-written Prometheus text, `nrw_` prefix): `http_requests_total`, `ingest_rows_total{entity,result}`, `fusion_verdict_total`,
  `review_required_total`, `fallback_activations_total`, `circuit_state`, `case_transitions_total`,
  `ranking_latency_seconds`, `feed_age_seconds{dma}`, `db_retries_total`. JSON logs for ingest / fusion / case /
  fallback / circuit-breaker events, phone numbers redacted. Load: `loadtest/loadtest.py` (measured) and an
  equivalent Locust profile (`docker compose --profile loadtest up`).
* `pytest`: 6 invalid rows; idempotent re-ingest and replay; B (≤ 2 distinct incidents from 10, verify first,
  review); C (never High, original timestamps kept, frozen rank); D (both patterns active); E (owner kept, audit,
  urgency drops); unknown ≠ normal; case state machine.
* `scripts/validate.py` (reproducible, writes `docs/VALIDATION.md`): chronological evaluation on
  `data/validation` (detection rate, delay, false alarms by event type; report location accuracy, incident-count
  error) + holdout + ranking weight sensitivity. Validation numbers are only quoted from that file.
* Locust headless at 10/25/50 users on `GET /queue` and `POST /ingest/reports`: p50/p95/p99 and error rate.

## 10. Plan (7 h), team split, freeze
| Time | Work |
|---|---|
| 0:00–0:30 | Skeleton, **role contract (§4.0)**, DB schema, replay clock |
| 0:30–1:30 | Ingest, validation, batches, rejections, load all data (generator ✅ done) |
| 1:30–2:30 | Three roles, unit-tested on starter + validation data |
| 2:30–3:30 | Fusion, risk ranking, crew feasibility, ranking runs |
| 3:30–4:15 | Cases, API, circuit breaker, fallback |
| 4:15–5:15 | UI and evidence views → **feature freeze at 5:15** |
| 5:15–6:15 | Replays A–E, pytest, fault injection |
| 6:15–6:45 | Compose, health, metrics, Locust |
| 6:45–7:00 | Docs, clean-machine run, rehearse B, C and "stop intel" |

Three people: (1) backend/data: ingest, DB, replay, cases, API; (2) intelligence: roles, fusion, ranking, crews;
(3) product/deploy: UI, explanations, compose, observability, tests, demo. Cut order if late: Grafana → separate
`intel` container (in-process with a fault flag). The core is never cut.

**Demo:** (1) Scenario B: 10 reports → clusters → fusion stops a complaint flood becoming a leak verdict;
(2) Scenario C: stale vs offline vs live, original timestamps, strength drops, platform keeps working;
(3) stop `intel`: breaker opens, fallback, restart, recovery.

## 11. Deviations and open items (honest list)
* **FastAPI / Locust / Leaflet** are wired in but could not be executed in the offline build environment (see §6, §7,
  §9). The measured numbers come from the Starlette path, the stdlib load tool and the SVG map fallback.
* **Burst detector** (one-step night-flow jump, robust z > 4 against the baseline's day-to-day changes) is reported as
  the `sudden_burst` pattern with its own evidence; the brief gives it no mass term, so it does not change `m(LEAK)`.
* **Role 2 reliability with no sensor is 0** (per the brief), so a sensor-less DMA's work-order evidence does not
  enter fusion; the work order still drives urgency (SLA) and shows in the case panel.
* **Shadow logistic model:** not built. Labels are generated, and the brief forbids it from changing ranking.

## References
Night-flow analysis and DMA balance (Bentley WaterSight notes; US EPA water-loss guidance; IWA/AWWA water balance:
apparent vs real losses) · CUSUM: Misiunas et al. (2005); robust self-starting CUSUM: Steins et al. (2026); EWMA
for gradual leaks: Wan et al. (2022); NIST e-Handbook (CUSUM, EWMA, modified z/MAD) · LeakDB (2018) and
BattLeDIM (2022) for leak injection · Microservice leak platform with sensors + GIS + CRM: Mazaev et al. (2023) ·
US EPA Customer Complaint Surveillance (2022) · Near-duplicate detection on Twitter: Tao et al. (2013) ·
Dempster–Shafer combination and Yager's rule: Sentz & Ferson (2002); pignistic transform: Smets & Kennes (1994,
transferable belief model) · AHP (Saaty) for weights; AHP-TOPSIS for leak work: Muzdalifah & Nursiyami (2024),
Sangroula et al. (2026), considered and replaced by fixed anchors to avoid rank reversal · Count overdispersion:
ECDC surveillance guidance (Poisson vs negative binomial) · WHO leakage guidance (minimum vs net night flow) · Levels of automation: Parasuraman, Sheridan, Wickens (2000) · ISA-101, ISA-18.2 ·
Dataflow model / watermarks (Akidau et al.) · Bitemporal data (Snodgrass) · Event sourcing (Fowler; Azure) ·
Circuit breaker (Nygard; Azure) · SQLite WAL · Dhaka WASA DMA programme (ADB).
