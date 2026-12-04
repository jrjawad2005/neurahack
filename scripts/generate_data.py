"""Seeded generator for the extended history and the labelled validation sets.

Original Data_Pack rows are never modified. Every generated row carries
record_source = "generated" (or "generated_completion") and generator = GENERATOR.

Outputs
  data/generated/dma_metrics_history.csv        6+ weeks of daily metrics per DMA, before the starter rows
  data/generated/citizen_reports_history.csv    background complaint stream (for per-DMA complaint baselines)
  data/generated/pressure_events_history.csv    background pressure events
  data/generated/holdout_injection_completed.csv  holdout rows with the missing metric fields supplied
  data/validation/metrics_validation.csv        30 synthetic DMAs x 60 days with injected, labelled events
  data/validation/validation_events.csv         one row per injected event (type, onset, magnitude)
  data/validation/pressure_events_validation.csv
  data/validation/reports_validation.csv        labelled reports: true DMA, incident, duplicate, complaint type

Run:  python scripts/generate_data.py            (deterministic, seed 42)
"""
from __future__ import annotations

import csv
import math
import os
import random
from datetime import datetime, timedelta, timezone

import numpy as np

SEED = 42
GENERATOR = "generate_data.py v1.0 seed=42"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK = os.path.join(ROOT, "data", "Data_Pack", "samples")
OUT_GEN = os.path.join(ROOT, "data", "generated")
OUT_VAL = os.path.join(ROOT, "data", "validation")

rng = np.random.default_rng(SEED)
prng = random.Random(SEED)

METRIC_COLS = ["dma_id", "ts", "metered_consumption_kl", "night_flow_kl_h", "inflow_kl",
               "data_quality_flags", "ground_truth_tag", "record_source", "generator"]


def iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def day(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=timezone.utc)


def write(path: str, cols: list[str], rows: list[dict]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in cols})
    print(f"wrote {len(rows):>5} rows  {os.path.relpath(path, ROOT)}")


def read(name: str) -> list[dict]:
    with open(os.path.join(PACK, name), encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ----------------------------------------------------------------------------------------------
# 1. Extended history for the 8 real DMAs
# ----------------------------------------------------------------------------------------------
master = read("dma_master.csv")
starter = read("dma_metrics.csv")
first_row = {}
for r in starter:                                   # baseline level = first clean starter row per DMA
    if r["dma_id"] not in first_row and r["data_quality_flags"] == "ok":
        first_row[r["dma_id"]] = r
first_day = {}
for r in starter:
    d = r["ts"][:10]
    first_day[r["dma_id"]] = min(first_day.get(r["dma_id"], d), d)

HIST_START = day("2025-10-15")
WEEKDAY_FACTOR = {4: 1.03, 5: 1.015}               # Fri, Sat (Bangladesh weekend): people at home
CITY_HEAT = (day("2025-10-18"), day("2025-10-20"))  # short city-wide heat spell: demand up, loss flat
BILLING_DAYS = {"DMA-DHN-003": ["2025-10-31"], "DMA-JTR-002": ["2025-11-02"], "DMA-MOT-012": ["2025-11-15"]}
PAST_LEAK = {"dma": "DMA-MDP-019", "start": day("2025-10-20"), "end": day("2025-10-27"), "peak_kl_day": 60.0}
INTERPOLATED = {("DMA-UTT-011", "2025-11-10")}
ESTIMATED = {("DMA-BRD-005", "2025-11-21")}


def daily_row(dma_id, d, base_c, base_i, base_nf, noise=True):
    base_loss = base_i - base_c
    season = 1 + 0.03 * max(0.0, (day("2025-11-27") - d).days) / 43     # warmer October -> a bit more demand
    c = base_c * season * WEEKDAY_FACTOR.get(d.weekday(), 1.0) * (1 + rng.normal(0, 0.01) if noise else 1)
    loss = max(0.5 * base_loss, base_loss * (1 + rng.normal(0, 0.08))) if noise else base_loss
    nf = base_nf * (1 + rng.normal(0, 0.02)) if noise else base_nf
    return c, loss, nf


hist = []
for m in master:
    dma = m["dma_id"]
    b = first_row[dma]
    base_c, base_i, base_nf = float(b["metered_consumption_kl"]), float(b["inflow_kl"]), float(b["night_flow_kl_h"])
    end = day(first_day[dma]) - timedelta(days=1)
    d = HIST_START
    while d <= end:
        c, loss, nf = daily_row(dma, d, base_c, base_i, base_nf)
        flags, tag = "ok", ""
        ds = d.strftime("%Y-%m-%d")
        if CITY_HEAT[0] <= d <= CITY_HEAT[1]:
            c *= 1.06                               # heat: consumption and inflow up together, night flow flat
            tag = "heat_demand_surge"
        if dma == PAST_LEAK["dma"] and PAST_LEAK["start"] <= d <= PAST_LEAK["end"]:
            frac = ((d - PAST_LEAK["start"]).days + 1) / ((PAST_LEAK["end"] - PAST_LEAK["start"]).days + 1)
            extra = PAST_LEAK["peak_kl_day"] * frac
            loss += extra
            nf += 1.5 * extra / 24
            tag = "physical_leak_onset" if frac < 0.5 else "physical_leak"
        inflow = c + loss
        if ds in BILLING_DAYS.get(dma, []):
            c *= 1.34                               # billing batch: metered consumption only
            flags, tag = "billing_batch", "billing_batch_artifact"
        if (dma, ds) in INTERPOLATED:
            flags = "interpolated"
        if (dma, ds) in ESTIMATED:
            flags = "estimated"
        nf = min(nf, 0.92 * inflow / 24)           # README invariant: night flow < inflow / 24
        hist.append({"dma_id": dma, "ts": iso(d), "metered_consumption_kl": round(c, 1),
                     "night_flow_kl_h": round(nf, 1), "inflow_kl": round(inflow, 1), "data_quality_flags": flags,
                     "ground_truth_tag": tag, "record_source": "generated", "generator": GENERATOR})
        d += timedelta(days=1)
write(os.path.join(OUT_GEN, "dma_metrics_history.csv"), METRIC_COLS, hist)

# Holdout rows only give night flow; supply consumption and inflow consistent with each DMA's baseline.
holdout = read("holdout_injection.csv")
comp = []
for h in holdout:
    b = first_row[h["dma_id"]]
    base_c, base_i, base_nf = float(b["metered_consumption_kl"]), float(b["inflow_kl"]), float(b["night_flow_kl_h"])
    nf = float(h["night_flow_kl_h"])
    excess = max(0.0, nf - base_nf) * 24 / 1.5     # same night-flow-to-loss ratio as the generator
    comp.append({"dma_id": h["dma_id"], "ts": h["ts"], "metered_consumption_kl": round(base_c, 1),
                 "night_flow_kl_h": nf, "inflow_kl": round(base_i + excess, 1), "data_quality_flags": "ok",
                 "ground_truth_tag": h["ground_truth_tag"], "record_source": "generated_completion",
                 "generator": GENERATOR})
write(os.path.join(OUT_GEN, "holdout_injection_completed.csv"), METRIC_COLS, comp)

# ----------------------------------------------------------------------------------------------
# 2. Citizen-report text model (Bangla / English / Banglish) shared by history and validation
# ----------------------------------------------------------------------------------------------
gaz = read("landmark_gazetteer.csv")
LM = {}
for g in gaz:
    aliases = g["aliases"].split("|")
    LM[g["dma_id"]] = {
        "landmark": g["landmark"], "lat": float(g["lat"]), "lon": float(g["lon"]),
        "bn": [a for a in aliases if any("ঀ" <= ch <= "৿" for ch in a)],
        "en": [a for a in aliases if not any("ঀ" <= ch <= "৿" for ch in a)],
    }
TYPOS = {"Dhanmondi": ["Danmondi", "Dhanmondhi"], "Beribadh": ["Beribad", "Beri badh"], "Jatrabari": ["Jatrabri"],
         "Mohammadpur": ["Mohammadpu", "Muhammadpur"], "Motijheel": ["Motijhil"], "Pallabi": ["Pollobi"]}

TEMPLATES = {
    "no_water": {
        "bn": ["{lm} এলাকায় পানি নেই", "{lm}-এ সকাল থেকে পানি আসছে না", "{lm} পুরো রাত পানি নেই"],
        "en": ["No water in {lm} since morning", "{lm} no water supply", "Taps dry at {lm}"],
        "banglish": ["{lm} e pani nai", "{lm} e sokal theke pani ashe na", "{lm} te pani nei kono"],
    },
    "low_pressure": {
        "bn": ["{lm}-এ পানির চাপ খুব কম", "{lm} এলাকায় পানির চাপ একদম কম", "{lm} এ পানি খুব আস্তে আসে"],
        "en": ["Very low water pressure at {lm}", "Low pressure near {lm} WASA line", "{lm} water only a trickle"],
        "banglish": ["{lm} e panir chap kom", "{lm} e pani khub aste ashe", "{lm} er line e chap nai"],
    },
    "visible_leak": {
        "bn": ["{lm} রাস্তায় পাইপ ফেটে পানি পড়ছে", "{lm} এ রাস্তায় পানি বের হচ্ছে"],
        "en": ["Pipe burst near {lm}, water on the road", "Water gushing from the road at {lm}"],
        "banglish": ["{lm} rastay pipe fete pani porche", "{lm} e rasta diye pani ber hocche"],
    },
    "dirty_water": {
        "bn": ["{lm} এ ময়লা পানি আসছে", "{lm} এলাকায় পানিতে গন্ধ"],
        "en": ["Dirty water supply at {lm}", "Smelly water in {lm}"],
        "banglish": ["{lm} e moyla pani ashche", "{lm} er panite gondho"],
    },
    "billing": {                                    # not a hydraulic signal: must not raise leak suspicion
        "bn": ["{lm} এ পানির বিল অনেক বেশি এসেছে"],
        "en": ["Water bill too high this month, {lm}"],
        "banglish": ["{lm} e panir bill onek beshi"],
    },
    "waterlogging": {                               # rain/drainage, not supply
        "bn": ["{lm} রাস্তায় জলাবদ্ধতা"],
        "en": ["Waterlogging on the road at {lm}"],
        "banglish": ["{lm} rastay pani jome ache brishtir pore"],
    },
}
TYPE_WEIGHTS_BG = {"no_water": 0.22, "low_pressure": 0.34, "visible_leak": 0.06, "dirty_water": 0.14,
                   "billing": 0.16, "waterlogging": 0.08}
CHANNELS = ["app", "call_center", "social", "ward_booth"]
CHANNEL_W = [0.3, 0.25, 0.35, 0.10]


def landmark_text(dma: str, script: str, ambiguous: bool = False) -> str:
    if ambiguous:                                   # "Mirpur" alone could be MDP-007 or MDP-019
        return prng.choice(["Mirpur", "মিরপুর", "mirpur"])
    info = LM[dma]
    forms = info["bn"] if script == "bn" else info["en"]
    t = prng.choice(forms)
    if script != "bn":
        for k, v in TYPOS.items():
            if k in t and prng.random() < 0.15:
                t = t.replace(k, prng.choice(v))
        if script == "banglish" and prng.random() < 0.5:
            t = t.lower()
    return t


def report_text(dma: str, ctype: str, script: str, ambiguous: bool = False) -> str:
    return prng.choice(TEMPLATES[ctype][script]).format(lm=landmark_text(dma, script, ambiguous))


def label_for(script: str) -> str:
    """Language label as a real feed would give it: Banglish is often mislabelled en (Data_Pack quirk)."""
    if script == "bn":
        return "mixed" if prng.random() < 0.1 else "bn"
    if script == "banglish":
        return "en" if prng.random() < 0.45 else "mixed"
    return "en"


def make_report(rid, ts, dma, ctype, script, ambiguous=False, dup_of=None, mark_dup=True, text=None):
    info = LM[dma]
    has_hint = (not ambiguous) and prng.random() < 0.6
    has_geo = prng.random() < 0.5
    return {
        "report_id": rid, "ts": iso(ts), "channel": prng.choices(CHANNELS, CHANNEL_W)[0],
        "text": text or report_text(dma, ctype, script, ambiguous), "language": label_for(script),
        "landmark": "" if ambiguous or prng.random() < 0.3 else info["landmark"],
        "dma_id_hint": dma if has_hint else "",
        "lat": round(info["lat"] + rng.normal(0, 0.0015), 4) if has_geo else "",
        "lon": round(info["lon"] + rng.normal(0, 0.0015), 4) if has_geo else "",
        "duplicate_of": dup_of if (dup_of and mark_dup) else "",
    }


REPORT_COLS = ["report_id", "ts", "channel", "text", "language", "landmark", "dma_id_hint", "lat", "lon",
               "duplicate_of"]

# Background complaint stream: Poisson per DMA per day, rate scaled by population.
pop = {m["dma_id"]: int(m["population_est"]) for m in master}
bg = []
n = 0
d = HIST_START
while d <= day("2025-11-27"):
    for dma in pop:
        lam = 0.35 * pop[dma] / 45000
        if CITY_HEAT[0] <= d <= CITY_HEAT[1]:
            lam *= 2.0                              # heat -> more low-pressure complaints, no leak
        if dma == PAST_LEAK["dma"] and PAST_LEAK["start"] <= d <= PAST_LEAK["end"]:
            lam *= 3.0
        for _ in range(rng.poisson(lam)):
            n += 1
            ts = d + timedelta(minutes=int(rng.integers(6 * 60, 23 * 60)))
            ctype = prng.choices(list(TYPE_WEIGHTS_BG), list(TYPE_WEIGHTS_BG.values()))[0]
            script = prng.choices(["bn", "en", "banglish"], [0.45, 0.25, 0.30])[0]
            r = make_report(f"RPT-H-{n:05d}", ts, dma, ctype, script)
            r.update({"record_source": "generated", "gt_dma_id": dma, "gt_complaint_type": ctype})
            bg.append(r)
    d += timedelta(days=1)
write(os.path.join(OUT_GEN, "citizen_reports_history.csv"),
      REPORT_COLS + ["record_source", "gt_dma_id", "gt_complaint_type"], bg)

# Background pressure events (history)
pe_hist = []
k = 0
SENSORS = {"DMA-GUL-014": "SNS-GUL-14A", "DMA-MDP-007": "SNS-MDP-07B", "DMA-DHN-003": "SNS-DHN-03",
           "DMA-JTR-002": "SNS-JTR-02", "DMA-UTT-011": "SNS-UTT-11", "DMA-BRD-005": "SNS-BRD-05",
           "DMA-MOT-012": "SNS-MOT-12", "DMA-MDP-019": "SNS-MDP-19"}
d = HIST_START
while d <= day("2025-11-27"):
    for dma in pop:
        p = 0.03
        if CITY_HEAT[0] <= d <= CITY_HEAT[1]:
            p = 0.25
        if dma == PAST_LEAK["dma"] and PAST_LEAK["start"] <= d <= PAST_LEAK["end"]:
            p = 0.5
        if rng.random() < p:
            k += 1
            start = d + timedelta(hours=int(rng.integers(6, 22)))
            sev = prng.choices(["low", "medium", "high"], [0.6, 0.3, 0.1])[0]
            kpa = {"low": 155, "medium": 142, "high": 128}[sev] + int(rng.normal(0, 4))
            pe_hist.append({"event_id": f"PE-H-{k:04d}", "dma_id": dma, "ts_start": iso(start),
                            "ts_end": iso(start + timedelta(hours=int(rng.integers(1, 5)))), "severity": sev,
                            "pressure_kpa": kpa, "sensor_id": SENSORS[dma], "feed_status": "live",
                            "record_source": "generated"})
    d += timedelta(days=1)
PE_COLS = ["event_id", "dma_id", "ts_start", "ts_end", "severity", "pressure_kpa", "sensor_id", "feed_status",
           "record_source"]
write(os.path.join(OUT_GEN, "pressure_events_history.csv"), PE_COLS, pe_hist)

# ----------------------------------------------------------------------------------------------
# 3. Labelled validation set for Role 1 / Role 2 (30 synthetic DMAs x 60 days)
# ----------------------------------------------------------------------------------------------
VAL_START, VAL_DAYS = day("2025-09-01"), 60
PLAN = (["incipient_leak"] * 8 + ["burst"] * 6 + ["billing_batch"] * 5 + ["heat_surge"] * 4 +
        ["heat_plus_leak"] * 3 + ["control"] * 4)
prng.shuffle(PLAN)
val_rows, val_events, val_pe = [], [], []
for i, kind in enumerate(PLAN, start=1):
    dma = f"DMA-VAL-{i:03d}"
    base_c = float(rng.uniform(220, 650))
    base_loss = float(base_c * rng.uniform(0.015, 0.07))
    base_nf = float((base_c + base_loss) / 24 * rng.uniform(0.45, 0.68))
    k_nf = float(rng.uniform(1.0, 2.0))             # night-flow response per unit of leak (Data_Pack ratio is 1.3-2x)
    noisy = i % 3 == 0                              # every third DMA has noisier meters (harder cases)
    sd_c, sd_loss, sd_nf = (0.02, 0.15, 0.04) if noisy else (0.01, 0.08, 0.02)
    onset = int(rng.integers(35, 52))
    ev = {"event_id": f"EV-{i:03d}", "dma_id": dma, "event_type": kind, "onset_ts": "", "end_ts": "",
          "magnitude_kl_day": "", "notes": "noisy meters" if noisy else ""}
    leak_peak = burst = 0.0
    ramp = 1
    if kind in ("incipient_leak", "heat_plus_leak"):
        leak_peak = float(base_c * rng.uniform(0.015, 0.08)); ramp = int(rng.integers(5, 15))
        ev.update(onset_ts=iso(VAL_START + timedelta(days=onset)), magnitude_kl_day=round(leak_peak, 1),
                  notes=(ev["notes"] + "; " if ev["notes"] else "") + f"linear ramp over {ramp} days")
    if kind == "burst":
        burst = float(base_c * rng.uniform(0.10, 0.35))
        ev.update(onset_ts=iso(VAL_START + timedelta(days=onset)), magnitude_kl_day=round(burst, 1), notes="step")
    heat_days = set()
    if kind in ("heat_surge", "heat_plus_leak"):
        h0 = onset - int(rng.integers(0, 3)) if kind == "heat_plus_leak" else onset
        heat_days = set(range(h0, min(VAL_DAYS, h0 + int(rng.integers(3, 6)))))
        if kind == "heat_surge":
            ev.update(onset_ts=iso(VAL_START + timedelta(days=h0)),
                      end_ts=iso(VAL_START + timedelta(days=max(heat_days))), notes="consumption+inflow up, NF flat")
        else:
            ev["notes"] += f"; heat days {min(heat_days)}-{max(heat_days)}"
    bill_day = onset if kind == "billing_batch" else None
    if kind == "billing_batch":
        ev.update(onset_ts=iso(VAL_START + timedelta(days=onset)), notes="metered consumption only")
    stale_days = set(int(x) for x in rng.choice(VAL_DAYS, size=int(rng.integers(0, 3)), replace=False))
    val_events.append(ev)
    for t in range(VAL_DAYS):
        d = VAL_START + timedelta(days=t)
        c = base_c * WEEKDAY_FACTOR.get(d.weekday(), 1.0) * (1 + rng.normal(0, sd_c))
        loss = max(0.5 * base_loss, base_loss * (1 + rng.normal(0, sd_loss)))
        nf = base_nf * (1 + rng.normal(0, sd_nf))
        tag, flags = "ok", "ok"
        extra = 0.0
        if leak_peak and t >= onset:
            extra = leak_peak * min(1.0, (t - onset + 1) / ramp)
            tag = "physical_leak_onset" if t - onset < ramp else "physical_leak"
        if burst and t >= onset:
            extra = burst
            tag = "physical_leak_onset" if t == onset else "physical_leak"
        loss += extra
        nf += k_nf * extra / 24
        if t in heat_days:
            c *= float(rng.uniform(1.06, 1.12))
            tag = "heat_demand_surge" if tag == "ok" else tag + "+heat_demand_surge"
        inflow = c + loss
        if bill_day is not None and t == bill_day:
            c *= float(rng.uniform(1.25, 1.45)); flags = "billing_batch"; tag = "billing_batch_artifact"
        if t in stale_days:
            flags = "stale|estimated"
        nf = min(nf, 0.95 * inflow / 24)
        val_rows.append({"dma_id": dma, "ts": iso(d), "metered_consumption_kl": round(c, 1),
                         "night_flow_kl_h": round(nf, 1), "inflow_kl": round(inflow, 1), "data_quality_flags": flags,
                         "ground_truth_tag": tag, "record_source": "generated_validation", "generator": GENERATOR})
        # pressure events: leaks often, heat sometimes, otherwise rare false events
        p = 0.02 + (0.45 if extra > 0 else 0) + (0.3 if t in heat_days else 0)
        if rng.random() < p:
            sev = "high" if extra > 0.2 * base_c else ("medium" if extra > 0 else "low")
            kpa = {"low": 156, "medium": 142, "high": 127}[sev] + int(rng.normal(0, 4))
            st = d + timedelta(hours=int(rng.integers(5, 22)))
            val_pe.append({"event_id": f"PE-V-{len(val_pe) + 1:04d}", "dma_id": dma, "ts_start": iso(st),
                           "ts_end": iso(st + timedelta(hours=int(rng.integers(1, 6)))), "severity": sev,
                           "pressure_kpa": kpa, "sensor_id": f"SNS-VAL-{i:03d}", "feed_status": "live",
                           "record_source": "generated_validation"})
write(os.path.join(OUT_VAL, "metrics_validation.csv"), METRIC_COLS, val_rows)
write(os.path.join(OUT_VAL, "validation_events.csv"),
      ["event_id", "dma_id", "event_type", "onset_ts", "end_ts", "magnitude_kl_day", "notes"], val_events)
write(os.path.join(OUT_VAL, "pressure_events_validation.csv"), PE_COLS, val_pe)

# ----------------------------------------------------------------------------------------------
# 4. Labelled report validation set for Role 3 (incidents, duplicates, viral copies, ambiguity)
# ----------------------------------------------------------------------------------------------
val_rep = []
dmas = list(LM)
inc_start = day("2025-11-20")
for j in range(1, 91):
    dma = prng.choice(dmas)
    ctype = prng.choices(list(TYPE_WEIGHTS_BG), [0.25, 0.35, 0.12, 0.1, 0.1, 0.08])[0]
    ambiguous = dma in ("DMA-MDP-007", "DMA-MDP-019") and prng.random() < 0.25
    t0 = inc_start + timedelta(days=int(rng.integers(0, 10)), minutes=int(rng.integers(360, 1380)))
    viral = prng.random() < 0.12
    n_rep = int(rng.integers(8, 16)) if viral else int(min(6, 1 + rng.geometric(0.55)))
    first_id = None
    first_text = None
    for q in range(n_rep):
        rid = f"RPT-V-{len(val_rep) + 1:05d}"
        ts = t0 + timedelta(minutes=int(rng.integers(0, 25 if viral else 150)) if q else 0)
        script = prng.choices(["bn", "en", "banglish"], [0.45, 0.25, 0.30])[0]
        if q == 0:
            r = make_report(rid, ts, dma, ctype, script, ambiguous)
            first_id, first_text = rid, r["text"]
        elif viral and prng.random() < 0.6:          # copy-paste of the first post
            r = make_report(rid, ts, dma, ctype, script, ambiguous, dup_of=first_id,
                            mark_dup=prng.random() < 0.5, text=first_text)
            r["channel"] = "social"
        else:                                         # same incident reported independently (paraphrase)
            r = make_report(rid, ts, dma, ctype, script, ambiguous, dup_of=first_id, mark_dup=prng.random() < 0.3)
        r.update({"record_source": "generated_validation", "gt_incident_id": f"INC-{j:03d}", "gt_dma_id": dma,
                  "gt_complaint_type": ctype, "gt_is_first_report": int(q == 0),
                  "gt_ambiguous_location": int(ambiguous)})
        val_rep.append(r)
val_rep.sort(key=lambda r: r["ts"])
write(os.path.join(OUT_VAL, "reports_validation.csv"),
      REPORT_COLS + ["record_source", "gt_incident_id", "gt_dma_id", "gt_complaint_type", "gt_is_first_report",
                     "gt_ambiguous_location"], val_rep)
