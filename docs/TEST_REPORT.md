# Test report: v1.1 spec alignment (2026-12-04)

Everything below was actually run in the build environment (Linux, 2 vCPU, **no internet**). Numbers are copied
from the run outputs; nothing is estimated.

## Commands run and results

| # | Command | Result |
|---|---|---|
| 1 | `python -m pytest -q tests` | **55 passed** (24 rule-level, 5 storage, 11 intelligence/scenario, 15 live-API) |
| 2 | `python scripts/validate.py` | `docs/VALIDATION.md` regenerated: Role 1 17/17 synthetic leaks, mean delay 3.2 d, 2 false-alarm days; Role 3 location 304/305 resolved, 36/36 ambiguous "Mirpur" flagged, clustering pairwise P/R 0.855/0.834; AHP CR 0.0076; top-3 stable in 32/32 ±20% weight perturbations |
| 3 | `docker compose build && docker compose up -d` (offline stand-in base image, `fastapi` line removed because it cannot be downloaded offline) | `intel` healthy → `api` healthy; `/ready` ok; `/api/version` reports `Starlette (FastAPI not installed)`, `intel-1.1` |
| 4 | Scenario replays A–E against the containers | Identical to `docs/VALIDATION.md` §4: A JTR-002 data_artifact/meter_review; B DHN-003 report_driven_suspicion/verify_first, Low, review; C GUL-014 suspected_loss_degraded_evidence, Medium, review (MDP-007 offline → Low); D MDP-007 multi_cause (leak + demand); E GUL-014 no_current_anomaly after closure |
| 5 | `docker compose stop intel`, 4× re-rank, `docker compose start intel` | fallback `fallback-1.0`, every item review_required; after 30 s half-open probe → `intel`, breaker closed |
| 6 | `python loadtest/loadtest.py --base http://localhost:8000 --users 10 25 50 --seconds 15` (against the containers) | ~58,000 requests, **0 errors**; p95 at 50 users: queue 143 ms, ingest/reports 181 ms, re-rank 977 ms (`docs/LOADTEST.md`) |
| 7 | Headless Chromium click-through (offline) | Reset → B (2 distinct incidents, case summary with supporting/contradicting/unknown), Bangla alert, C (per-DMA degraded tags, capped bands), case proposed → assigned → acknowledged, intel killed (fallback banner with version), intel restarted (recovered). **0 page errors**; the only console messages are the expected Leaflet CDN miss before the SVG fallback |

## What the tests cover (spec checklist)

| Spec requirement | Test |
|---|---|
| Invalid fixture rows rejected with reasons, count from the fixture itself | `test_api::test_invalid_rows_rejected_and_logged_idempotent` (file name, row, raw, reasons, timestamp) |
| Re-ingesting identical files and scenarios creates no duplicates | `test_storage::test_reimport_same_file_and_scenario_creates_no_duplicates`, `test_api::test_reports_alias_and_reingest_no_duplicates` |
| Replay bundle is transactional | `test_storage::test_replay_bundle_is_all_or_nothing` |
| B: duplicates clustered, ≤ 2 distinct incidents, live metrics visible, verify first, review, no leak verdict | `test_intelligence::test_scenario_B_*`, `test_api::test_scenario_B_end_to_end` |
| C: per-DMA status, original observation times kept, stale flag closed on recovery, never High, hydraulic tied to last_live_at | `test_api::test_scenario_C_degraded_per_dma`, `test_api::test_scenario_C_recovery_closes_stale_flag`, `test_spec_rules::test_role2_stale_feed_freezes_evidence_at_last_live` |
| D: leak and demand both kept | `test_intelligence::test_scenario_D_*`, `test_api::test_scenario_D_api_keeps_leak_and_demand` |
| E: owner preserved, closure in audit, normalised metrics ingested, ranking refreshed | `test_api::test_scenario_E_closure_audit_and_rank` |
| Unknown is not normal | `test_spec_rules::test_unknown_is_not_normal_and_total_ignorance_is_not_leak`, Role 2/3 no-data tests |
| Failed role / service → degraded / fallback | `test_api::test_intel_failure_fallback_breaker_recovery`, `test_api::test_role_down_and_db_down` |
| Case transitions, escalation from an active state, corrections, audit | `test_api::test_case_workflow_rules` |
| SLA stored once from the snapshot as_of | `test_api::test_sla_due_at_stored_once_and_counted_from_as_of` |
| Role 1 / 2 / 3 formulas, reliability, discounting, Yager, bands | `test_spec_rules::*` (one test per rule) |
| Ranking in range, weights sum to 1, anchors, fixed-anchor invariance | `test_spec_rules::test_anchors_weights_and_ranges`, `test_fixed_anchor_scores_do_not_depend_on_candidate_set` |
| Work-order age not double counted | `test_spec_rules::test_work_order_age_not_double_counted` |
| ±20% weight sensitivity | `test_spec_rules::test_weight_sensitivity_plus_minus_20_percent` + `docs/VALIDATION.md` §5 |
| ground_truth_tag never reaches ranking | `test_storage::test_snapshot_never_contains_ground_truth_and_carries_provenance` |
| Negative apparent balance accepted; flags normalised; "null" → empty | `test_storage::test_negative_apparent_balance_is_not_rejected`, `test_flag_normalisation_and_null_literal` |
| Health, readiness, versions, metrics | `test_api::test_every_ranking_response_is_versioned`, `test_api::test_metrics_exposed` |

## Not run here (blocked by no internet), with what to do

| Item | Why not run | Run it on a connected machine |
|---|---|---|
| FastAPI app object | `fastapi` cannot be downloaded offline; Starlette path ran instead (same routes) | `pip install -r requirements.txt` then `curl localhost:8000/api/version` → `"api_framework": "FastAPI"` |
| Locust profile | Locust and its image cannot be downloaded | `docker compose --profile loadtest up --build` → `loadtest/results/u10_stats.csv` … |
| Leaflet map | library and tiles need internet | open the UI online (CDN), or `python scripts/vendor_leaflet.py` once |
| Prometheus / Grafana profile | images cannot be downloaded | `docker compose --profile monitoring up --build` → Grafana :3000 |
| Windows `start.ps1` | no Windows here | double-click `start.bat`, then `run_tests.bat` |

## Update: live updates + plain-language screen (v1.2, 2026-12-04)

| # | Command | Result |
|---|---|---|
| 1 | `python -m pytest -q tests` | **65 passed, 0 warnings** (adds: live event stream in order, resume from Last-Event-ID incl. server restart, Reset clears every simulated problem and the breaker; plus the 7 self-healing tests from v1.1222) |
| 2 | `python tests/ui/full_user_test.py` (headless Chromium, both services as separate processes) | **60/60 checks passed, 0 JavaScript errors.** Browses every area and tab, search/filters, Bangla, copy, every scenario, spam-clicks scenario and case buttons (case step recorded once), spams the failure switch (screen and server agree), Reset via in-page dialog (cancel + confirm), database down, roles off, typing in a case note during a live update (text and focus kept), real intel crash and restart, API restart, random 60-click spree, 1280/900/390 px widths |
| 3 | Timings measured by that test, no clicks | simulated failure on screen **0.1 s**; real intel crash **1.5 s**; recovery **0.9 s**; API restart reconnected **1.5 s** |
| 4 | Docker Compose (offline stand-in base image) | stack healthy; `docker compose stop intel` / `start intel` pushed live over `/api/events` ("not answering" → backup ranking → "answering again" → restored); `docker compose stop api` with a stream open: **3.5 s** clean shutdown |

Fixed in this update: **Reset** now also clears every simulated problem and closes the circuit breaker; the screen
no longer waits for a poll (Server-Sent Events push); the breaker countdown ticks live; no browser `confirm()` pop-up
(in-page dialog); deprecated `datetime.utcnow()` replaced.


## Update: cases, crews and staff, activity log, natural alert text (v1.3, 2026-12-04)

| # | Command | Result |
|---|---|---|
| 1 | `python -m pytest -q tests` | **77 passed** (adds `test_crews_cases.py`: 11 tests; plus the plain-English alert test) |
| 2 | `python tests/ui/full_user_test.py` (both services running) | **90/90 checks passed**, no JavaScript errors |

What the new tests prove:
* Counters come from SQL and are right: 4 open cases, **2 without an owner** (v1.2 showed 3: it counted a work-order
  case that already had an owner).
* Assigning a crew lowers *Crews free* (1 → 0) and the crew shows the job; acknowledged/in progress keep it busy;
  **resolved / closed / reopen / handing to a team / work order closed by the feed** free it again.
* Refusals with a plain reason and nothing written: crew off shift, busy elsewhere, at its job limit (2 of 2), nobody on duty.
* Case board filters, sorting (priority, deadline) and search; the case summary endpoint; staff add/update with
  validation (bad name, unknown role or crew → 422); crew status change refused while the crew is on a job; call-in.
* Activity log: clicks, events, reads and writes are all stored with session and actor; notes are never copied into it;
  it survives a reset; CSV export; while the database is down writes return 503 and clicks wait, then are saved.
* Browser: "Go to the case" opens the case summary (not the note box); the map zooms to the selected area and re-zooms
  when another area is chosen; assigning in the panel changes the glance counters within a second.

Fixed in the same pass: the Leaflet attribution flag was stretched into a large blue-and-yellow box by a CSS rule meant
for the offline map (`#map svg` → `#map > svg`); the click logger crashed on map dots (SVG `className`).
Not run here: Windows `start.ps1` (no PowerShell in the build box) and Docker build (no internet).


## Update: redesign, dark mode, charts, data history (v1.4, 2026-12-04)

| # | Command | Result |
|---|---|---|
| 1 | `python -m pytest -q tests` | **79 passed** (adds data history and analytics tests) |
| 2 | `python tests/ui/full_user_test.py` | **118/118 checks passed**, no JavaScript errors |

New checks: the app opens on the Network overview with its charts; charts change by themselves after a scenario replay;
clicking a bar opens that area; the operator-activity chart counts clicks; legend clicks filter cases; tooltips;
dark mode switches and is remembered; **WCAG AA text contrast audited on every section in both themes** (the audit
found faint grey labels, violet tags and red rank numbers below 4.5:1 in light mode, fixed); Data history lists every
stored row (real and generated) with filters by source, area and type. Design follows ISA-101 (neutral surfaces, red /
amber only for problems), Endsley's situation-awareness levels (insights: what is happening / what it means / what
comes next) and glassmorphism accessibility guidance (solid fallback for reduced transparency, no motion for reduced motion).


## Update: whole-interface Bangla (v1.5, 2026-12-04)
`python tests/ui/full_user_test.py`: **121/121** (adds: বাংলা translates every section, button, chart, tooltip and digit;
switching back to English restores every label). Engine: `app/static/i18n.js` (about 600 phrases, template matching
with Bangla digits, MutationObserver so live updates stay in Bangla). Citizens' own complaint texts, people's names and
IDs are deliberately left as written.
