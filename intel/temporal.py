"""Role 1: Temporal NRW intelligence (robust baseline, CUSUM, EWMA, graded multi-label patterns).

Input: chronologically sorted metric rows for ONE DMA, each a dict with
  observed_at (ISO str), metered_consumption_kl, night_flow_kl_h, inflow_kl, flags (list[str]), record_source.
Only rows observed at or before `as_of` are used (chronological, no look-ahead).
"""
from __future__ import annotations

import statistics as st

from .fusion import normalise, validate_mass

BASELINE_DAYS = 28
CUSUM_K, CUSUM_H = 0.5, 5.0
EWMA_LAMBDA = 0.3
EWMA_LIMIT = 3 * (EWMA_LAMBDA / (2 - EWMA_LAMBDA)) ** 0.5   # L=3 control limit in z units (~1.26)
Z_CAP = 10.0
BURST_Z = 4.0                      # one-step burst: day-on-day jump in night flow vs the baseline's day-on-day changes
BAD_FLAGS = {"billing_batch", "stale", "estimated", "interpolated"}


def s(z: float) -> float:
    """Strength from a robust z: 0 at z<=2, 1 at z>=6."""
    return min(1.0, max(0.0, (z - 2.0) / 4.0))


def robust(values: list[float], resolution: float, rel_floor: float) -> tuple[float, float]:
    """Median and MAD scale, floored by measurement resolution and a relative floor.

    Values are recorded to 0.1 units; on small DMAs the MAD of rounded data underestimates the true noise and a
    single rounding step would look like z~2. The floor stops that (resolution x 1.5, or rel_floor of the level).
    """
    med = st.median(values)
    mad = st.median([abs(v - med) for v in values]) * 1.4826
    return med, max(mad, 1.5 * resolution, rel_floor * abs(med), 1e-6)


def conflict_pre(z_nf: float, z_bal: float, flags: set) -> bool:
    return z_nf > 2 and z_bal < -3 and "billing_batch" not in flags


def z(x: float, med: float, sc: float) -> float:
    return max(-Z_CAP, min(Z_CAP, (x - med) / sc))


def analyse(rows: list[dict], as_of: str, dma_id: str = "") -> dict:
    rows = [r for r in rows if r["observed_at"] <= as_of]
    if not rows:
        return {"role": "temporal_nrw", "dma_id": dma_id, "status": "insufficient_data", "mass": {"THETA": 1.0},
                "patterns": [], "evidence": [], "limitations": ["no metric observations"]}
    clean_hist: list[dict] = []
    cusum = ewma = 0.0
    anomalous_days: set[str] = set()
    out = None
    for i, r in enumerate(rows):
        base = [b for b in clean_hist if b["observed_at"] not in anomalous_days][-BASELINE_DAYS:]
        bal = r["inflow_kl"] - r["metered_consumption_kl"]
        flags = set(r.get("flags") or ["ok"])
        if len(base) >= 7:
            m_nf, s_nf = robust([b["night_flow_kl_h"] for b in base], 0.1, 0.02)
            m_c, s_c = robust([b["metered_consumption_kl"] for b in base], 0.1, 0.01)
            m_bal, s_bal = robust([b["inflow_kl"] - b["metered_consumption_kl"] for b in base], 0.1, 0.0)
            s_bal = max(s_bal, 0.01 * m_c)              # balance noise floor: 1% of consumption
            z_nf, z_bal, z_c = z(r["night_flow_kl_h"], m_nf, s_nf), z(bal, m_bal, s_bal), z(r["metered_consumption_kl"], m_c, s_c)
            if cusum > CUSUM_H or (rows[i - 1]["observed_at"] in anomalous_days if i else False):
                cusum = 0.0                             # restart after a signal (standard CUSUM practice)
                ewma = 0.0                              # EWMA is an early warning: restart once an alarm has fired
            if not flags & {"billing_batch"}:
                cusum = max(0.0, cusum + min(z_nf, 6.0) - CUSUM_K)
                ewma = EWMA_LAMBDA * z_nf + (1 - EWMA_LAMBDA) * ewma
            if (z_nf > 3 and z_bal > 3) or cusum > CUSUM_H:
                anomalous_days.add(r["observed_at"])      # keep an ongoing leak out of its own baseline
            prev = rows[i - 1] if i else None
            diffs = [b2["night_flow_kl_h"] - b1["night_flow_kl_h"] for b1, b2 in zip(base, base[1:])]
            z_step = None
            if prev is not None and len(diffs) >= 6:
                m_d, s_d = robust(diffs, 0.1, 0.0)
                s_d = max(s_d, 0.02 * m_nf)
                z_step = z(r["night_flow_kl_h"] - prev["night_flow_kl_h"], m_d, s_d)
            out = (r, base, z_nf, z_bal, z_c, m_nf, m_bal, m_c, bal, flags, z_step)
        else:
            out = (r, base, None, None, None, None, None, None, bal, flags, None)
        if not flags & BAD_FLAGS:
            clean_hist.append(r)
    r, base, z_nf, z_bal, z_c, m_nf, m_bal, m_c, bal, flags, z_step = out
    gen_share = (sum(1 for b in base if str(b.get("record_source", "")).startswith("generated")) / len(base)) if base else 0.0
    limitations = [f"baseline {len(base)} days, {gen_share:.0%} generated"]
    if z_nf is None:
        return {"role": "temporal_nrw", "dma_id": dma_id, "status": "insufficient_data", "mass": {"THETA": 1.0},
                "patterns": [], "evidence": [], "observed_at": r["observed_at"],
                "inputs_quality": {"baseline_days": len(base), "baseline_generated_share": gen_share},
                "limitations": limitations + ["fewer than 7 clean baseline days"]}

    # graded leak evidence
    patterns, ell = [], 0.0
    if z_nf > 2 and z_bal > 2:
        ell = min(s(z_nf), s(z_bal)); patterns.append(("suspected_physical_loss", ell))
    elif z_nf > 2 and z_bal < -3 and "billing_batch" not in flags:
        patterns.append(("estimators_conflict", 1.0))
    elif z_nf > 2:
        ell = 0.6 * s(z_nf); patterns.append(("possible_physical_loss", ell))
    elif z_bal > 2:
        ell = 0.4 * s(z_bal); patterns.append(("possible_loss_anomaly", ell))
    if cusum > CUSUM_H:
        ell = max(ell, 0.5); patterns.append(("persistent_drift", min(1.0, cusum / (2 * CUSUM_H))))
    if ewma > EWMA_LIMIT and z_nf > 1 and not conflict_pre(z_nf, z_bal, flags):
        ell = max(ell, 0.35); patterns.append(("gradual_trend", min(1.0, ewma / (2 * EWMA_LIMIT))))
    if z_step is not None and z_step > BURST_Z and z_nf > 2:
        # one-step detector: a sharp jump, not a slow drift. Reported as a pattern + evidence for the operator; the
        # published mass mapping has no burst term, so it does not change m(LEAK).
        patterns.append(("sudden_burst", s(z_step)))
    a = 1.0 if "billing_batch" in flags else s(-z_bal) * s(z_c)
    if a > 0:
        patterns.append(("billing_artifact", a))
    d = s(z_c) * (1 - a) if z_nf >= -1.0 else 0.0     # demand surge only when night flow is flat or rising
    if d > 0:
        patterns.append(("demand_surge", d))

    conflict = any(p == "estimators_conflict" for p, _ in patterns)
    clean_latest = not flags & BAD_FLAGS
    raw_mass = {} if conflict else {
        "LEAK": 0.8 * ell, "ARTIFACT": 0.8 * a, "DEMAND": 0.6 * d * (1 - ell),
        "NORMAL": 0.7 * (1 - max(ell, a, d)) if clean_latest else 0.0,
    }
    mass = normalise(raw_mass)                         # committed mass capped at 0.95, remainder on THETA
    validate_mass(mass)
    d_bal = bal - m_bal
    d_nf = (r["night_flow_kl_h"] - m_nf) * 24
    prov = {"source_record_ids": [f"metric:{r.get('id', r['dma_id'] + '@' + r['observed_at'])}"],
            "observed_at": r["observed_at"], "ingested_at": r.get("ingested_at")}
    evidence = [
        {**prov, "source_type": "metric", "kind": "measured", "hypothesis": "LEAK", "unit": "kL/h",
         "status": "supports" if z_nf > 2 else ("unknown" if not clean_latest else "contradicts"),
         "value": r["night_flow_kl_h"], "baseline": round(m_nf, 2),
         "explanation": f"Night flow {100 * (r['night_flow_kl_h'] / m_nf - 1):+.1f}% vs {len(base)}-day baseline (z={z_nf:.1f})"},
        {**prov, "source_type": "metric", "kind": "derived", "hypothesis": "LEAK", "unit": "kL/day",
         "status": "supports" if z_bal > 2 else ("contradicts" if z_bal < -3 else "unknown" if not clean_latest else "contradicts"),
         "value": round(bal, 1), "baseline": round(m_bal, 1),
         "explanation": f"Apparent daily balance (inflow - metered) {bal:.1f} kL vs baseline {m_bal:.1f} (z={z_bal:.1f})"},
        {**prov, "source_type": "metric", "kind": "measured", "hypothesis": "DEMAND", "unit": "kL/day",
         "status": "supports" if z_c > 2 else ("unknown" if not clean_latest else "contradicts"), "value": r["metered_consumption_kl"],
         "baseline": round(m_c, 1), "explanation": f"Metered consumption z={z_c:.1f}"},
    ]
    if "billing_batch" in flags:
        evidence.append({**prov, "source_type": "metric", "kind": "measured", "hypothesis": "ARTIFACT", "status": "supports",
                         "explanation": "Row flagged billing_batch: metered consumption up, inflow unchanged"})
    if z_step is not None and z_step > BURST_Z and z_nf > 2:
        evidence.append({**prov, "source_type": "metric", "kind": "derived", "hypothesis": "LEAK", "status": "supports",
                         "unit": "kL/h", "value": round(r["night_flow_kl_h"] - rows[-2]["night_flow_kl_h"], 2),
                         "explanation": f"Night flow jumped in one step (burst z={z_step:.1f})"})
    if "estimators_conflict" in [p for p, _ in patterns]:
        evidence.append({**prov, "source_type": "metric", "kind": "derived", "hypothesis": "THETA", "status": "unknown",
                         "explanation": "Night flow rises while the balance falls strongly: estimators disagree, mass sent to unknown"})
    lo, hi = sorted([max(0.0, d_bal), max(0.0, d_nf)])
    return {
        "role": "temporal_nrw", "role_version": "1.0", "dma_id": dma_id,
        "status": "available" if clean_latest else "degraded", "observed_at": r["observed_at"],
        "inputs_quality": {"baseline_days": len(base), "baseline_generated_share": round(gen_share, 2),
                           "latest_flags": sorted(flags), "freshness": "clean" if clean_latest else "flagged",
                           "last_live_at": r["observed_at"]},
        "raw_mass": {k: round(v, 4) for k, v in raw_mass.items()},
        "burst_z": round(z_step, 2) if z_step is not None else None,
        "z": {"night_flow": round(z_nf, 2), "balance": round(z_bal, 2), "consumption": round(z_c, 2)},
        "cusum": round(cusum, 2), "ewma": round(ewma, 2), "ewma_limit": round(EWMA_LIMIT, 2),
        "night_flow_ratio": {"value": round(r["night_flow_kl_h"] / (r["inflow_kl"] / 24), 3),
                             "baseline": round(st.median([b["night_flow_kl_h"] / (b["inflow_kl"] / 24) for b in base]), 3),
                             "note": "diagnostic only (same meters as night flow; not a separate evidence source)"},
        "patterns": [{"name": p, "status": "active", "strength": round(v, 3)} for p, v in patterns],
        "mass": mass,
        "loss_proxy_kl_day": {"balance_estimate": round(d_bal, 1), "night_flow_estimate": round(d_nf, 1),
                              "range": [round(lo, 1), round(hi, 1)], "label": "extra-loss proxy (not a measured leak volume)",
                              "assumptions": "night-flow estimate assumes the night-flow uplift continues all day; legitimate "
                                             "night use is approximated by this DMA's own baseline; balance estimate is "
                                             "inflow minus metered consumption against its baseline"},
        "evidence": evidence, "limitations": limitations,
    }
