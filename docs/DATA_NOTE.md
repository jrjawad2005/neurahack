# Data note

All data in this project is synthetic. The organisers' `Data_Pack/` files are used **unchanged**. Every row we
generated carries `record_source` (`generated`, `generated_completion` or `generated_validation`) and
`generator = "generate_data.py v1.0 seed=42"`. Regenerate with `python scripts/generate_data.py` (deterministic:
the same seed gives byte-identical files).

## 1. Why we extended the data
The starter metrics cover four days for three DMAs and one day for the other five. A baseline needs weeks, so
we generated daily history from **2025-10-15** up to the day before each DMA's first starter row (44–47 days per
DMA, 367 rows). No generated row shares a `(dma_id, ts)` with an original row. **Generated share:** 367 of 384
metric rows (95.6%) in the operational baseline; each DMA's 28-day baseline is reported per run as
`baseline_generated_share` (about 93% at the baseline clock), and Role 1 reliability is multiplied by 0.9 when that
share exceeds 50%. Baselines use only past, clean rows (no future observation enters an earlier ranking).

## 2. How the history was generated (`data/generated/dma_metrics_history.csv`)
Each DMA is anchored on its **first clean starter row** (consumption, inflow, night flow), so the generated
history flows into the real data without a jump.

| Component | Rule |
|---|---|
| Metered consumption | anchor × weekday factor (Fri +3%, Sat +1.5%: Bangladesh weekend) × slight October warmth (+3% fading to 0) × noise (sd 1%) |
| Apparent loss (`inflow − consumption`) | anchor loss × noise (sd 8%), floored at 50% of the anchor: small and steady, as the Data_Pack README describes |
| Inflow | consumption + loss |
| Night flow | anchor × noise (sd 2%); always kept below `inflow / 24` (README invariant) |

Labelled events inside the history (so the platform has seen these patterns before):

| Event | Where | Signature | `ground_truth_tag` |
|---|---|---|---|
| City-wide heat spell | all DMAs, 2025-10-18 → 10-20 | consumption +6%, inflow up with it, night flow flat | `heat_demand_surge` |
| Billing batches | DHN-003 10-31, JTR-002 11-02, MOT-012 11-15 | consumption ×1.34, inflow unchanged → loss negative; flag `billing_batch` | `billing_batch_artifact` |
| Past leak, repaired | MDP-019, 10-20 → 10-27 | loss ramps to +60 kL/day, night flow up; back to normal 10-28 | `physical_leak_onset` / `physical_leak` |
| Data-quality flags | UTT-011 11-10 `interpolated`, BRD-005 11-21 `estimated` | flags only | — |

`ground_truth_tag` is used **only for offline validation**, never by the ranking logic (problem statement §12).

## 3. Other generated sources
* `citizen_reports_history.csv` (129 rows): a background complaint stream, Poisson per DMA per day with rate
  `0.35 × population / 45,000`, doubled during the heat spell and tripled during the MDP-019 leak. Complaint types:
  no water, low pressure, visible leak, dirty water, **billing** and **waterlogging** (the last two are not supply
  problems and must not raise leak suspicion). Text is template-based in Bangla script, English and Banglish, using
  the gazetteer's aliases with occasional typos. Language labels copy the Data_Pack quirk: 45% of Banglish
  is labelled `en`. 60% have a `dma_id_hint` and 50% have coordinates. Used to estimate each DMA's normal
  complaint rate.
* `pressure_events_history.csv` (18 rows): background pressure events (3% of DMA-days, 25% during the heat spell,
  50% during the past leak), using the Data_Pack's pressure levels (low ≈155, medium ≈142, high ≈128 kPa).
* `holdout_injection_completed.csv`: the organisers' holdout rows give only night flow. We supplied consumption =
  the DMA's anchor and inflow = anchor inflow + night-flow excess × 24 / 1.5 (the same ratio the generator uses).
  BRD-005 → leak (night flow +67%), UTT-011 → negative control.

## 4. Validation sets (`data/validation/`), never loaded into the live platform
* `metrics_validation.csv`: 30 synthetic DMAs (`DMA-VAL-001…030`) × 60 days, modelled on the way leak
  benchmarks such as LeakDB and BattLeDIM inject gradual and abrupt leaks:

  | Type | Count | Injection |
  |---|---|---|
  | Incipient (slow) leak | 8 | linear ramp to 1.5–8% of consumption over 5–14 days |
  | Burst | 6 | step of 10–35% of consumption |
  | Billing batch | 5 | consumption ×1.25–1.45 for one day, inflow unchanged |
  | Heat surge | 4 | consumption ×1.06–1.12 for 3–5 days, night flow flat |
  | Heat + leak | 3 | both at once |
  | Control | 4 | nothing |

  Every third DMA has noisier meters (sd ×2). Night-flow response per unit of leak varies 1.0–2.0×, matching the
  Data_Pack's own ratios. A few rows carry `stale|estimated` flags. Labels are per day in `ground_truth_tag`,
  plus one row per event in `validation_events.csv`.
* `pressure_events_validation.csv`: pressure events, more likely during leaks (+45%) and heat (+30%) than normal (2%).
* `reports_validation.csv` (341 reports, 90 incidents): each incident has 1–6 independent reports, and 12% are
  **viral floods** of 8–15 posts (copy-pastes and paraphrases). `duplicate_of` is set on only some duplicates,
  as in the Data_Pack. 25% of Mirpur incidents use the ambiguous "Mirpur". Ground truth: `gt_incident_id`,
  `gt_dma_id`, `gt_complaint_type`, `gt_is_first_report`, `gt_ambiguous_location`.

## 5. Checks run on the generated data
* All rows pass the official JSON schemas (flags split on `|`); night flow < inflow/24 in every row; no overlap with
  original rows; deterministic.
* Real events stand out against the generated baselines (robust z vs the previous 28 clean days):
  MDP-007 leak z ≈ 37–52 (night flow) and > 190 (loss); GUL-014 rises 3.8 → 10.8 over 11-29 → 12-01; billing
  batches give loss z < −170 with night flow z < 1; the 11-29 heat surge moves only consumption (z 2.9); scenario E
  falls back to z ≈ 2; holdout BRD-005 z ≈ 26, UTT-011 control z ≈ 0.
* Detector results on the validation set are produced by `python scripts/validate.py` with the real Role 1 code
  (`intel/temporal.py`, chronological, past-only baselines) and written to `docs/VALIDATION.md`: 17/17 leaks
  detected, mean delay 3.2 days (bursts same day, slow leaks 4.8 days), 2 false-alarm leak days in ~900
  non-leak DMA-days, 5/5 billing artifacts and 7/7 demand surges recognised. Quote only that file.

## 6. Assumptions and limitations
* Levels, noise and patterns are plausible but invented; the Data_Pack says night flow is not meant to match real
  network ratios, so all detection is relative to each DMA's own baseline.
* There is one row per day. Real SCADA has 15-minute data, so intraday patterns (true minimum night flow hours,
  pressure transients) are not modelled.
* Complaint text is template-based, so real text will be messier (slang, code-mixing within words, voice-to-text
  errors). The validation set can overstate how well reports are matched.
* Pressure events are generated independently of the hydraulics; we do not simulate the network (out of scope).
* No real customer data or PII is present.
