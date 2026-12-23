"""Role 3: Citizen intelligence (Bangla / English / Banglish).

normalise -> concepts -> complaint type -> DMA resolution -> duplicate-aware incident clustering
-> count anomaly against each DMA's own history -> evidence mass.

The channel is kept as provenance only; there are no channel credibility weights.
"""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import datetime, timedelta
from difflib import SequenceMatcher

from scipy.stats import nbinom, poisson

from .fusion import normalise as norm_mass, validate_mass
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
SUPPLY_TYPES = {"no_water", "low_pressure", "visible_leak"}
SUPPLY_CONCEPTS = {"WATER", "PRESSURE", "NONE", "LOW", "LEAK_VISIBLE"}
WINDOW_H = 6
LINK_WINDOW_MIN = 120            # reports link only within two hours of each other
SIM_THRESHOLD = 0.6              # TF-IDF character n-gram cosine for an algorithmic duplicate

# concept lexicon: Bangla script, Banglish and English surface forms -> canonical concept
LEXICON = {
    "WATER": ["পানি", "পানির", "পানিতে", "জল", "pani", "panir", "panite", "water", "wasa", "line", "taps", "tap"],
    "PRESSURE": ["চাপ", "chap", "pressure"],
    "NONE": ["নেই", "নাই", "না", "nai", "nei", "na", "no", "dry", "ashe na", "nei kono", "not"],
    "LOW": ["কম", "আস্তে", "kom", "aste", "low", "trickle", "weak"],
    "LEAK_VISIBLE": ["ফেটে", "বের হচ্ছে", "পড়ছে", "fete", "ber hocche", "porche", "burst", "gushing", "leak", "leaking"],
    "DIRTY": ["ময়লা", "গন্ধ", "moyla", "gondho", "dirty", "smelly", "smell"],
    "BILL": ["বিল", "bill"],
    "FLOOD": ["জলাবদ্ধতা", "জলাবদ্ধ", "waterlogging", "waterlogged", "jome", "flood"],
    "HELP": ["help", "সাহায্য"],
}
BANGLISH_MARKERS = {"pani", "panir", "nai", "nei", "kom", "chap", "e", "te", "ashe", "theke", "khub", "rastay",
                    "porche", "moyla", "onek", "beshi", "jome", "ache", "er", "sokal"}


def normalise(text: str) -> str:
    t = unicodedata.normalize("NFC", text or "").translate(BN_DIGITS).lower()
    t = re.sub(r"[-_,.!?;:()\"'।]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def detect_script(norm: str) -> str:
    if any("ঀ" <= ch <= "৿" for ch in norm):
        return "bn"
    toks = set(norm.split())
    return "banglish" if len(toks & BANGLISH_MARKERS) >= 2 else "en"


def concepts(norm: str) -> set[str]:
    found = set()
    padded = f" {norm} "
    for concept, forms in LEXICON.items():
        for f in forms:
            if any("ঀ" <= ch <= "৿" for ch in f):
                if f in norm:                          # Bangla: substring (suffixes like -এ attach to words)
                    found.add(concept)
                    break
            elif f" {f} " in padded:
                found.add(concept)
                break
    return found


def complaint_type(c: set[str]) -> tuple[str, bool]:
    """Returns (type, ambiguous_type). Supply problems win over waterlogging when both appear."""
    supply = None
    if "LEAK_VISIBLE" in c:
        supply = "visible_leak"
    elif "PRESSURE" in c or "LOW" in c:
        supply = "low_pressure"
    elif "NONE" in c and ("WATER" in c or "PRESSURE" in c):
        supply = "no_water"
    if supply:
        return supply, "FLOOD" in c or "BILL" in c
    if "FLOOD" in c:
        return "waterlogging", False
    if "BILL" in c:
        return "billing", False
    if "DIRTY" in c:
        return "dirty_water", False
    return "unclear", True


# ------------------------------------------------------------------ location resolution
def haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def point_in_polygon(lon, lat, poly) -> bool:
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1 + 1e-15) + x1:
            inside = not inside
    return inside


class Resolver:
    def __init__(self, dmas: dict, gazetteer: list[dict], polygons: dict | None = None):
        self.dmas = dmas                                  # dma_id -> {centroid_lat, centroid_lon, ...}
        self.polygons = polygons or {}                    # dma_id -> [[lon, lat], ...]
        self.aliases = []                                 # (normalised alias, dma_id, landmark)
        for g in gazetteer:
            for a in [g["landmark"]] + g["aliases"].split("|"):
                na = normalise(a)
                if na:
                    self.aliases.append((na, g["dma_id"], g["landmark"]))
        self.aliases.sort(key=lambda x: -len(x[0]))       # longest first: "mirpur 10" before "mirpur"
        self.landmark_dma = {normalise(g["landmark"]): g["dma_id"] for g in gazetteer}
        # broad place words: a first word shared by aliases of 2+ DMAs that is not itself an alias ("mirpur")
        first: dict[str, set] = {}
        full = {a for a, _, _ in self.aliases}
        for a, dma, _ in self.aliases:
            tok = a.split()[0]
            if len(a.split()) > 1:
                first.setdefault(tok, set()).add(dma)
        self.broad = {t: sorted(d) for t, d in first.items() if len(d) >= 2 and t not in full}

    def text_matches(self, norm: str) -> dict:
        hits = {}
        padded = f" {norm} "
        for alias, dma, lm in self.aliases:
            is_bn = any("ঀ" <= ch <= "৿" for ch in alias)
            if (is_bn and alias in norm) or (not is_bn and f" {alias} " in padded):
                hits.setdefault(dma, ("exact", lm))
        if not hits:                                      # fuzzy (typos) on Roman aliases
            toks = norm.split()
            for alias, dma, lm in self.aliases:
                if any("ঀ" <= ch <= "৿" for ch in alias):
                    continue
                n = len(alias.split())
                for i in range(len(toks) - n + 1):
                    if SequenceMatcher(None, " ".join(toks[i:i + n]), alias).ratio() >= 0.85:
                        hits.setdefault(dma, ("fuzzy", lm))
                        break
        return hits

    def resolve(self, report: dict, norm: str) -> dict:
        hint = (report.get("dma_id_hint") or "").strip()
        text_hits = self.text_matches(norm)
        toks = set(norm.split())
        broad = [(t, d) for t, d in self.broad.items() if t in toks and not set(d) & set(text_hits)]
        out = {"dma_id": None, "method": None, "confidence": 0.0, "ambiguous": False, "needs_review": False,
               "candidates": [], "notes": []}
        if hint:
            if hint in self.dmas:
                out.update(dma_id=hint, method="hint", confidence=1.0)
                if text_hits and hint not in text_hits:
                    out["notes"].append(f"text mentions {sorted(text_hits)} but hint says {hint}")
                    out["needs_review"] = True
                return out
            out["notes"].append(f"invalid dma_id_hint {hint!r} ignored")
        if len(text_hits) == 1 and not broad:
            dma, (kind, lm) = next(iter(text_hits.items()))
            out.update(dma_id=dma, method=f"gazetteer_{kind}", confidence=0.9 if kind == "exact" else 0.8)
            return out
        if len(text_hits) > 1 or broad:
            cands = sorted(set(text_hits) | {x for _, d in broad for x in d})
            out.update(ambiguous=True, needs_review=True, method="ambiguous_text", candidates=cands)
            out["notes"].append(f"broad place name {broad[0][0]!r} matches {broad[0][1]}" if broad
                                else f"text matches several DMAs {sorted(text_hits)}")
            return out
        lm = normalise(report.get("landmark") or "")
        if lm in self.landmark_dma:
            out.update(dma_id=self.landmark_dma[lm], method="landmark_field", confidence=0.85)
            return out
        lat, lon = report.get("lat"), report.get("lon")
        if lat not in (None, "") and lon not in (None, ""):
            lat, lon = float(lat), float(lon)
            for dma, poly in self.polygons.items():
                if point_in_polygon(lon, lat, poly):
                    out.update(dma_id=dma, method="polygon", confidence=0.9)
                    return out
            dists = sorted((haversine_m(lat, lon, d["centroid_lat"], d["centroid_lon"]), k) for k, d in self.dmas.items())
            if dists and dists[0][0] <= 600 and (len(dists) == 1 or dists[1][0] >= 2 * dists[0][0]):
                out.update(dma_id=dists[0][1], method="centroid", confidence=0.6)
                return out
        out.update(ambiguous=True, needs_review=True, method="unresolved")
        out["notes"].append("no usable hint, landmark or coordinates (nearest centroid not within 600 m and 2x closer)")
        return out


# ------------------------------------------------------------------ processing + clustering
def _ts(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")


def enrich(reports: list[dict], resolver: Resolver) -> list[dict]:
    out = []
    for r in reports:
        norm = normalise(r["text"])
        c = concepts(norm)
        ctype, amb_type = complaint_type(c)
        loc = resolver.resolve(r, norm)
        out.append({**r, "norm": norm, "script": detect_script(norm), "language_label_ok": None,
                    "concepts": sorted(c), "complaint_type": ctype, "type_ambiguous": amb_type, "location": loc})
    for e in out:
        lab = e.get("language")
        e["language_label_ok"] = {"bn": e["script"] == "bn", "en": e["script"] == "en",
                                  "mixed": e["script"] in ("banglish", "bn")}.get(lab)
    return out


def signature(r: dict) -> tuple:
    """Concept signature: complaint type + the supply concepts present (BILL/FLOOD/DIRTY words do not split it)."""
    return r["complaint_type"], tuple(sorted(set(r["concepts"]) & SUPPLY_CONCEPTS))


def cluster(reports: list[dict]) -> list[dict]:
    """Union-find incident grouping.

    Two reports are linked only if they resolve to the SAME DMA (unambiguous location) and are at most
    LINK_WINDOW_MIN apart, and one of these holds (strongest first):
      explicit duplicate_of link                         -> linked_duplicate
      TF-IDF character n-gram cosine >= SIM_THRESHOLD   -> algorithmic_duplicate
      equal, non-empty concept signature                 -> same_signature (independent report of the same incident)
    Linked reports are merged with union-find, so chains of duplicates end up in one incident consistently.
    The channel is provenance only.
    """
    if not reports:
        return []
    reps = sorted(reports, key=lambda r: (r["ts"], r["report_id"]))
    n = len(reps)
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5))
    sim = cosine_similarity(vec.fit_transform([r["norm"] for r in reps]))
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    times = [_ts(r["ts"]) for r in reps]
    sigs = [signature(r) for r in reps]
    links = []                                            # (i, j, kind, similarity)
    rank_kind = {"linked_duplicate": 3, "algorithmic_duplicate": 2, "same_signature": 1}
    best_link: dict[int, str] = {}
    for i in range(n):
        ri = reps[i]
        if not ri["location"]["dma_id"] or ri["location"]["ambiguous"]:
            continue
        for j in range(i + 1, n):
            if (times[j] - times[i]).total_seconds() / 60 > LINK_WINDOW_MIN:
                break
            rj = reps[j]
            if rj["location"]["ambiguous"] or rj["location"]["dma_id"] != ri["location"]["dma_id"]:
                continue
            if (rj.get("duplicate_of") or "") == ri["report_id"] or (ri.get("duplicate_of") or "") == rj["report_id"]:
                kind = "linked_duplicate"
            elif sim[i, j] >= SIM_THRESHOLD:
                kind = "algorithmic_duplicate"
            elif sigs[i] == sigs[j] and sigs[i][1]:
                kind = "same_signature"
            else:
                continue
            links.append((i, j, kind, round(float(sim[i, j]), 3)))
            if rank_kind[kind] > rank_kind.get(best_link.get(j), 0):
                best_link[j] = kind
            a, b = find(i), find(j)
            if a != b:
                parent[max(a, b)] = min(a, b)
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    out = []
    for root, members in sorted(groups.items(), key=lambda kv: kv[1][0]):
        mem = [reps[j] for j in members]
        types = [m["complaint_type"] for m in mem]
        ctype = max(sorted(set(types)), key=types.count)
        if "visible_leak" in types:
            ctype = "visible_leak"
        elif ctype not in SUPPLY_TYPES and any(t in SUPPLY_TYPES for t in types):
            ctype = max(sorted(t for t in types if t in SUPPLY_TYPES), key=types.count)
        kinds = [best_link.get(j, "first") for j in members]
        cl_links = [l for l in links if l[0] in members]
        out.append({
            "cluster_id": f"CL-{mem[0]['report_id']}", "dma_id": mem[0]["location"]["dma_id"],
            "start": mem[0]["ts"], "end": mem[-1]["ts"], "complaint_type": ctype,
            "report_ids": [m["report_id"] for m in mem], "raw": len(mem),
            "linked_duplicates": kinds.count("linked_duplicate"),
            "algorithmic_duplicates": kinds.count("algorithmic_duplicate"),
            "independent_reports": 1 + kinds.count("same_signature"),
            "explicit_links": [[reps[i]["report_id"], reps[j]["report_id"]] for i, j, k, _ in cl_links if k == "linked_duplicate"],
            "algorithmic_links": [[reps[i]["report_id"], reps[j]["report_id"], sm] for i, j, k, sm in cl_links
                                  if k == "algorithmic_duplicate"],
            "signature_links": [[reps[i]["report_id"], reps[j]["report_id"]] for i, j, k, _ in cl_links if k == "same_signature"],
            "channels": sorted({m.get("channel", "") for m in mem}),
            "location_confidence": round(sum(m["location"]["confidence"] for m in mem) / len(mem), 2),
            "ambiguous": any(m["location"]["ambiguous"] for m in mem),
            "needs_review": any(m["location"].get("needs_review") for m in mem),
            "candidate_dmas": sorted({c for m in mem for c in m["location"].get("candidates", [])}),
            "ingested_at": min((m.get("ingested_at") or "" for m in mem), default="") or None,
            "candidate_links": [],
        })
    return out


# ------------------------------------------------------------------ count anomaly + mass
def history_rates(history: list[dict], resolver: Resolver, start: str, end: str) -> dict:
    """Per-DMA distribution of distinct supply incidents per 6-h window, from the historical complaint stream."""
    enriched = enrich(history, resolver)
    clusters = cluster(enriched)
    t0, t1 = _ts(start), _ts(end)
    n_win = int((t1 - t0).total_seconds() // (WINDOW_H * 3600))
    counts: dict[str, list[int]] = {}
    for c in clusters:
        if c["complaint_type"] not in SUPPLY_TYPES or not c["dma_id"]:
            continue
        k = int((_ts(c["start"]) - t0).total_seconds() // (WINDOW_H * 3600))
        if 0 <= k < n_win:
            counts.setdefault(c["dma_id"], [0] * n_win)[k] += 1
    rates = {}
    for dma in resolver.dmas:
        v = counts.get(dma, [0] * max(1, n_win))
        mean = sum(v) / len(v)
        var = sum((x - mean) ** 2 for x in v) / max(1, len(v) - 1)
        rates[dma] = {"windows": len(v), "mean": mean, "var": var}
    return rates


def count_p_value(n: int, rate: dict) -> tuple[float, str]:
    mean = max(rate["mean"], 0.02)                       # floor: never assume complaints are impossible
    if rate["windows"] < 20:
        return (0.01 if n >= 3 else 1.0), "empirical_threshold"
    disp = rate["var"] / mean if mean > 0 else 1.0
    if disp > 1.5:
        r = mean * mean / (rate["var"] - mean)
        p = r / (r + mean)
        return float(nbinom.sf(n - 1, r, p)), "negative_binomial"
    return float(poisson.sf(n - 1, mean)), "poisson"


def analyse(dma_id: str, clusters: list[dict], as_of: str, rate: dict) -> dict:
    t1 = _ts(as_of)
    t0 = t1 - timedelta(hours=WINDOW_H)
    recent = [c for c in clusters if c["dma_id"] == dma_id and t0 <= _ts(c["start"]) <= t1]
    supply = [c for c in recent if c["complaint_type"] in SUPPLY_TYPES]
    base = {"role": "citizen_nlp", "role_version": "1.0", "dma_id": dma_id, "observed_at": as_of,
            "window_hours": WINDOW_H, "clusters": recent}
    raw = sum(c["raw"] for c in recent)
    summary = {"raw_submissions": raw, "linked_duplicates": sum(c["linked_duplicates"] for c in recent),
               "algorithmic_duplicates": sum(c["algorithmic_duplicates"] for c in recent),
               "distinct_incidents": len(recent), "distinct_supply_incidents": len(supply),
               "explicit_duplicate_links": sum(len(c["explicit_links"]) for c in recent),
               "algorithmic_duplicate_links": sum(len(c["algorithmic_links"]) for c in recent),
               "signature_links": sum(len(c["signature_links"]) for c in recent),
               "candidate_links": 0}
    if not supply:
        return {**base, "status": "available" if recent else "insufficient_data", "summary": summary,
                "mass": {"THETA": 1.0}, "patterns": [], "inputs_quality": {"location_confidence": 0.0},
                "evidence": [], "limitations": ["no supply complaints in window: silence is not evidence of normal"]}
    n = len(supply)
    p, method = count_p_value(n, rate)
    c = min(1.0, max(0.0, (-math.log10(max(p, 1e-12)) - 1) / 3))
    visible = any(s["complaint_type"] == "visible_leak" for s in supply)
    mass = norm_mass({"LEAK|DEMAND": 0.6 * c, "LEAK": 0.2 * c if visible else 0.0})
    validate_mass(mass)
    loc_conf = sum(s["location_confidence"] for s in supply) / n
    pattern = "report_spike" if c > 0 else "reports_within_normal_rate"
    ev = [{"source_type": "report", "kind": "derived", "hypothesis": "LEAK|DEMAND",
           "status": "supports" if c > 0 else "unknown", "source_record_ids": [r for s in supply for r in s["report_ids"]],
           "observed_at": min(s["start"] for s in supply), "ingested_at": min((s["ingested_at"] or "" for s in supply)) or None,
           "value": n, "baseline": round(rate["mean"], 3), "unit": f"distinct supply incidents / {WINDOW_H} h",
           "explanation": f"{raw} raw submissions -> {len(recent)} distinct incidents ({n} supply-related); "
                          f"normal rate {rate['mean']:.2f}/{WINDOW_H} h; p={p:.2g} ({method})"}]
    for sc in supply:
        ev.append({"source_type": "report", "kind": "derived", "hypothesis": "LEAK" if sc["complaint_type"] == "visible_leak"
                   else "LEAK|DEMAND", "status": "supports" if c > 0 else "unknown", "source_record_ids": sc["report_ids"],
                   "observed_at": sc["start"], "ingested_at": sc["ingested_at"], "unit": "reports",
                   "value": sc["raw"], "explanation": f"Incident {sc['cluster_id']}: {sc['complaint_type']}, {sc['raw']} submissions "
                   f"({sc['linked_duplicates']} linked duplicates, {sc['algorithmic_duplicates']} algorithmic duplicates, "
                   f"{sc['independent_reports']} independent), location confidence {sc['location_confidence']}"})
    return {**base, "status": "available", "summary": summary, "count_test": {"p_value": p, "method": method,
            "dispersion": round(rate["var"] / max(rate["mean"], 0.02), 2), "windows": rate["windows"]},
            "c": round(c, 3), "visible_leak_incident": visible,
            "patterns": [{"name": pattern, "status": "active", "strength": round(c, 3)}],
            "mass": mass, "inputs_quality": {"location_confidence": round(loc_conf, 2)}, "evidence": ev,
            "limitations": ["a p-value measures how unusual the count is, not the probability of a leak"]}
