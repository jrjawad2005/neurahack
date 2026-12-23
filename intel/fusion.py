"""Evidence fusion: reliability discounting + order-independent multi-source Yager combination.

Frame of discernment: LEAK, ARTIFACT, DEMAND, NORMAL (mutually exclusive explanations of a DMA's state).
Mass functions are dicts keyed by focal-set names: "LEAK", "LEAK|DEMAND", "THETA", ...
"""
from __future__ import annotations

from itertools import product

FRAME = frozenset({"LEAK", "ARTIFACT", "DEMAND", "NORMAL"})


def to_set(key: str) -> frozenset:
    return FRAME if key == "THETA" else frozenset(key.split("|"))


def to_key(s: frozenset) -> str:
    if s == FRAME:
        return "THETA"
    order = ["LEAK", "ARTIFACT", "DEMAND", "NORMAL"]
    return "|".join(h for h in order if h in s)


def normalise(mass: dict) -> dict:
    """Clip negatives, cap the committed mass at 0.95 and put the remainder on THETA."""
    m = {k: max(0.0, float(v)) for k, v in mass.items() if k != "THETA"}
    total = sum(m.values())
    if total > 0.95:
        m = {k: v * 0.95 / total for k, v in m.items()}
        total = 0.95
    m["THETA"] = 1.0 - total
    return {k: v for k, v in m.items() if v > 1e-12}


def validate_mass(mass: dict, tol: float = 1e-9) -> dict:
    """A valid basic mass assignment: known focal sets, no negative mass, total exactly 1 (THETA included)."""
    for k, v in mass.items():
        if not to_set(k) <= FRAME or not to_set(k):
            raise ValueError(f"unknown focal set {k!r}")
        if v < -tol:
            raise ValueError(f"negative mass on {k}")
    total = sum(mass.values())
    if abs(total - 1.0) > tol:
        raise ValueError(f"mass sums to {total!r}, not 1")
    return mass


def discount(mass: dict, alpha: float) -> dict:
    """Shafer discounting: m'(A) = a*m(A) for A != THETA, m'(THETA) = 1 - a + a*m(THETA)."""
    alpha = min(1.0, max(0.0, alpha))
    out = {k: alpha * v for k, v in mass.items() if k != "THETA"}
    out["THETA"] = 1.0 - alpha + alpha * mass.get("THETA", 0.0)
    return out


def combine_yager(masses: list[dict]) -> tuple[dict, float]:
    """Multi-source Yager combination in one pass (order-independent).

    Every tuple of focal elements contributes its product mass to the intersection; empty intersections go to the
    conflict K, which is then assigned to THETA. Returns (combined mass, K).
    """
    combined: dict[frozenset, float] = {}
    conflict = 0.0
    items = [[(to_set(k), v) for k, v in m.items() if v > 0] for m in masses]
    for combo in product(*items):
        inter = FRAME
        w = 1.0
        for s, v in combo:
            inter = inter & s
            w *= v
        if inter:
            combined[inter] = combined.get(inter, 0.0) + w
        else:
            conflict += w
    combined[FRAME] = combined.get(FRAME, 0.0) + conflict
    return {to_key(s): v for s, v in combined.items()}, conflict


def bel(mass: dict, h: str) -> float:
    return sum(v for k, v in mass.items() if to_set(k) <= frozenset({h}))


def pl(mass: dict, h: str) -> float:
    return sum(v for k, v in mass.items() if h in to_set(k))


def betp(mass: dict, h: str) -> float:
    """Pignistic probability (Smets): spread each focal mass evenly over its members."""
    return sum(v / len(to_set(k)) for k, v in mass.items() if h in to_set(k))


def fuse(role_masses: dict[str, dict], reliabilities: dict[str, float]) -> dict:
    """role_masses: {"temporal_nrw": mass, ...}; reliabilities: {"temporal_nrw": alpha, ...} (missing role -> 0)."""
    discounted = [discount(normalise(m), reliabilities.get(r, 0.0)) for r, m in role_masses.items()]
    if not discounted:
        discounted = [{"THETA": 1.0}]
    for d in discounted:
        validate_mass(d)
    m, k = combine_yager(discounted)
    validate_mass(m)
    out = {"mass": m, "conflict": k, "discounted": {r: {kk: round(vv, 4) for kk, vv in d.items()}
                                                     for r, d in zip(role_masses, discounted)}}
    for h in sorted(FRAME):
        out[h] = {"bel": bel(m, h), "pl": pl(m, h), "betp": betp(m, h)}
    out["ignorance_leak"] = out["LEAK"]["pl"] - out["LEAK"]["bel"]
    out["betp_note"] = "BetP is a belief-derived decision value, not an empirically calibrated probability of a leak"
    return out
