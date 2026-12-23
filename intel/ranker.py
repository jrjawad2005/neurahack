"""Operational priority: AHP-weighted, fixed-anchor additive score + evidence strength + crew feasibility.

Everything needed to reproduce the weights is here: the pairwise matrix, the eigenvector weights and the
consistency ratio. Run `python -m intel.ranker` to print them.
"""
from __future__ import annotations

import numpy as np

CRITERIA = ["likelihood", "magnitude", "consequence", "urgency"]
# Saaty 1-9 scale; row criterion vs column criterion
PAIRWISE = np.array([
    [1.0, 1.5, 1.5, 2.0],     # likelihood
    [1 / 1.5, 1.0, 1.0, 2.0],  # magnitude
    [1 / 1.5, 1.0, 1.0, 2.0],  # consequence
    [0.5, 0.5, 0.5, 1.0],     # urgency
])
RANDOM_INDEX = {3: 0.58, 4: 0.90, 5: 1.12, 6: 1.24}
POLICY_VERSION = "policy-1.0"


def ahp(matrix: np.ndarray = PAIRWISE) -> tuple[dict, float]:
    vals, vecs = np.linalg.eig(matrix)
    k = int(np.argmax(vals.real))
    w = np.abs(vecs[:, k].real)
    w = w / w.sum()
    n = matrix.shape[0]
    cr = ((vals.real[k] - n) / (n - 1)) / RANDOM_INDEX[n]
    return dict(zip(CRITERIA, (float(x) for x in w))), float(cr)


WEIGHTS, CONSISTENCY_RATIO = ahp()
SITE_POINTS = {"hospital": 40, "clinic": 30, "school": 20}       # other site types: 0 (not in the published table)


def clamp(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))


def criteria(fused: dict, loss_range: list | None, sites: list[dict], population: int,
             open_wos: list[dict], hours_left: dict, evidence_wos: set | None = None) -> tuple[dict, dict]:
    """Returns (x: criterion -> 0..100, detail). Fixed anchors only: no value depends on any other DMA.

    likelihood  = 100 * (BetP(LEAK) + 0.5 * BetP(ARTIFACT))   (artifacts stay visible for meter review)
    magnitude   = proxy-range midpoint: 0 kL/day -> 0, >= 150 kL/day -> 100
    consequence = min(70, hospital 40 + clinic 30 + school 20) + 30 * min(1, population / 60000)
    urgency     = max over open work orders of max(SLA urgency, age urgency) where
                  SLA urgency = 100 if overdue else 100 * (1 - hours_left / 120), age urgency = 5 * age_days (cap 100).
    Double counting: a work order that Role 2 already used as LEAK evidence (open suspected leak > 7 days, i.e. its
    age) contributes only its SLA to urgency here, never its age again.
    """
    evidence_wos = evidence_wos or set()
    leak, art = fused["LEAK"]["betp"], fused["ARTIFACT"]["betp"]
    like = clamp(100 * (leak + 0.5 * art))
    mid = (sum(loss_range) / 2) if loss_range else 0.0
    magnitude = clamp(100 * mid / 150.0)
    site_pts = min(70, sum(SITE_POINTS.get(s["site_type"], 0) for s in sites))
    consequence = clamp(site_pts + 30 * min(1.0, population / 60000))
    urg, urg_detail = 0.0, []
    for w in open_wos:
        h = hours_left.get(w["wo_id"])
        sla = 0.0 if h is None else (100.0 if h <= 0 else clamp(100 * (1 - h / 120)))
        age = 0.0 if w["wo_id"] in evidence_wos else clamp(5 * w.get("age_days", 0))
        urg = max(urg, sla, age)
        urg_detail.append({"wo_id": w["wo_id"], "sla_urgency": round(sla, 1), "age_urgency": round(age, 1),
                           "age_excluded_as_evidence": w["wo_id"] in evidence_wos})
    x = {k: round(v, 1) for k, v in {"likelihood": like, "magnitude": magnitude, "consequence": consequence, "urgency": urg}.items()}
    return x, {"likelihood_basis": "BetP(LEAK) + 0.5 x BetP(ARTIFACT) (belief-derived decision value, not a calibrated probability)",
               "betp_leak": round(leak, 3), "betp_artifact": round(art, 3),
               "loss_proxy_midpoint_kl_day": round(mid, 1), "site_points": site_pts, "urgency_detail": urg_detail}


def score(x: dict, weights: dict = None) -> tuple[float, dict]:
    w = weights or WEIGHTS
    contrib = {k: w[k] * x[k] for k in CRITERIA}
    return round(sum(contrib.values()), 1), {k: round(v, 1) for k, v in contrib.items()}


def strength(fused: dict, feed: str, caps: list[str]) -> tuple[str, list[str]]:
    reasons = []
    b, ign = fused["LEAK"]["bel"], fused["ignorance_leak"]
    betp_leak = fused["LEAK"]["betp"]
    if b >= 0.6 and ign <= 0.25 and feed not in ("stale", "offline"):
        band = "High"
    elif betp_leak >= 0.4:
        band = "Medium"
    else:
        band = "Low"
    order = ["Low", "Medium", "High"]
    if feed == "stale" and b >= 0.6 and ign <= 0.25:
        reasons.append("capped at Medium: pressure feed stale")
    if feed == "stale" and order.index(band) > 1:
        band = "Medium"; reasons.append("capped: pressure feed stale")
    if feed == "offline" and band != "Low":
        band = "Low"; reasons.append("capped: pressure feed offline")
    reasons += caps
    reasons.append(f"Bel(LEAK)={b:.2f}, ignorance={ign:.2f}, conflict={fused['conflict']:.2f}")
    return band, reasons


def assign_crews(items: list[dict], crews: list[dict], as_of: str) -> None:
    """Exact capacity-constrained proposal: maximise total priority of assignable items (tiny search space)."""
    from itertools import product
    need = {"acoustic_verification": "acoustic_survey", "verify_first": "pressure_survey",
            "meter_review": "meter_audit", "repair": "excavation_repair"}
    avail = [c for c in crews if c["status"] == "available" and c["shift_start"] <= as_of <= c["shift_end"]]
    cand = [i for i in items if i["action"]["code"] in need]
    options = []
    for it in cand:
        ok = [c["crew_id"] for c in avail if c["crew_type"] == need[it["action"]["code"]]
              or (it["action"]["code"] == "verify_first" and c["crew_type"] == "acoustic_survey")]
        options.append([None] + ok)
    best, best_val = None, -1.0
    cap = {c["crew_id"]: int(c.get("max_jobs_per_shift") or 1) for c in avail}
    space = 1
    for o in options:
        space *= len(o)
    if space <= 200000:
        for combo in product(*options):
            used = {}
            okay = True
            for cid in combo:
                if cid:
                    used[cid] = used.get(cid, 0) + 1
                    if used[cid] > cap[cid]:
                        okay = False
                        break
            if not okay:
                continue
            val = sum(it["priority"] for it, cid in zip(cand, combo) if cid)
            if val > best_val:
                best, best_val = combo, val
    else:                                              # fallback greedy (not reached with this data)
        used, best = {}, []
        for it, opts in zip(cand, options):
            pick = next((c for c in opts[1:] if used.get(c, 0) < cap[c]), None)
            if pick:
                used[pick] = used.get(pick, 0) + 1
            best.append(pick)
    for it, cid in zip(cand, best or [None] * len(cand)):
        it["crew"] = {"status": "proposed", "crew_id": cid} if cid else {
            "status": "queued", "reason": "no eligible crew in shift" if not any(
                o for o in options[cand.index(it)][1:]) else "eligible crew at capacity"}
    for it in items:
        it.setdefault("crew", {"status": "not_required"})


if __name__ == "__main__":
    print("pairwise matrix:\n", PAIRWISE)
    print("weights:", {k: round(v, 3) for k, v in WEIGHTS.items()}, "CR:", round(CONSISTENCY_RATIO, 4))
