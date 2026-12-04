"""Evidence-bound explanations (English and Bangla). Templates only; every number comes from the stored run item."""
from __future__ import annotations

BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
BAND_BN = {"High": "উচ্চ", "Medium": "মাঝারি", "Low": "কম", "Not assessed": "মূল্যায়ন হয়নি"}
ACTION_BN = {
    "acoustic_verification": "শব্দ শনাক্তকারী যন্ত্র দিয়ে পাইপে লিক আছে কি না যাচাই করতে মাঠে দল পাঠানো",
    "verify_first": "সরেজমিনে চাপ পরীক্ষা ও অভিযোগকারীদের সঙ্গে যোগাযোগ করে আগে যাচাই করা",
    "meter_review": "মিটার ও বিলিং তথ্য পর্যালোচনা করা (লিক দল পাঠানোর প্রয়োজন নেই)",
    "monitor": "পর্যবেক্ষণ চালিয়ে যাওয়া",
    "review": "মানুষের পর্যালোচনা",
}
GUARDRAIL_EN = ("Written automatically from the stored readings only; every number comes from the data. A suspected leak still "
                "needs checking on the ground. This is not a finding of theft or fault.")
GUARDRAIL_BN = "এই লেখা শুধু সংরক্ষিত তথ্য থেকে তৈরি। এটি সন্দেহজনক অবস্থা, যাচাই প্রয়োজন।"


def bn(x) -> str:
    return str(x).translate(BN_DIGITS)


def _facts(item: dict) -> dict:
    r1 = (item.get("roles") or {}).get("temporal_nrw", {})
    r3 = (item.get("roles") or {}).get("citizen_nlp", {})
    nf = next((e for e in r1.get("evidence", []) if e.get("unit") == "kL/h"), None)
    nf_pct = round(100 * (nf["value"] / nf["baseline"] - 1)) if nf and nf.get("baseline") else None
    s = r3.get("summary", {})
    lp = item.get("loss_proxy_kl_day") or {}
    return {"nf_pct": nf_pct, "raw": s.get("raw_submissions", 0), "distinct": s.get("distinct_incidents", 0),
            "loss_range": lp.get("range"), "feed": item.get("freshness", {}).get("pressure"),
            "last_live": item.get("freshness", {}).get("pressure_last_live_at"),
            "sites": [f"{x['site_type']} ({x['name']})" for x in item.get("critical_sites", [])]}


# ------------------------------------------------------------------ English: plain sentences, every number from stored fields
WO_TYPE_EN = {"suspected_leak": "suspected leak", "pressure_survey": "pressure survey", "meter_audit": "meter audit",
              "repair": "repair"}
ACTION_EN = {
    "acoustic_verification": "Send a crew with acoustic (listening) equipment to pinpoint the leak before anyone digs.",
    "verify_first": "Check on site first: test the water pressure and call back the people who complained.",
    "meter_review": "Ask the billing team to check the meter and billing data. No leak crew is needed.",
    "monitor": "No action needed now. Keep watching the area.",
    "review": "A person needs to look at this area by hand.",
}
STRENGTH_EN = {"High": "fairly sure", "Medium": "somewhat sure", "Low": "not very sure"}
SEVERITY_EN = {"high": "serious", "medium": "moderate", "low": "minor"}
ARTICLE = {"hospital": "a hospital", "clinic": "a clinic", "school": "a school"}


def _dhaka(ts: str | None) -> str:
    """'2025-12-01T16:14:00Z' -> '1 Dec, 22:14 (Dhaka time)'. Empty string if missing or malformed."""
    from datetime import datetime, timedelta
    try:
        d = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ") + timedelta(hours=6)
    except (TypeError, ValueError):
        return ""
    return f"{d.day} {d.strftime('%b')}, {d.strftime('%H:%M')} (Dhaka time)"


def _days_between(a: str | None, b: str | None) -> int | None:
    from datetime import datetime
    try:
        return round((datetime.strptime(b, "%Y-%m-%dT%H:%M:%SZ") - datetime.strptime(a, "%Y-%m-%dT%H:%M:%SZ")).total_seconds() / 86400)
    except (TypeError, ValueError):
        return None


def _n(x) -> str:
    """Numbers as people write them: 160.0 -> '160', 17.5 -> '17.5'."""
    try:
        x = float(x)
    except (TypeError, ValueError):
        return "unavailable"
    return f"{x:.0f}" if abs(x - round(x)) < 0.05 or abs(x) >= 100 else f"{x:.1f}"


def _plural(n, one, many=None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def english(item: dict, run: dict) -> dict:
    roles = item.get("roles") or {}
    ev = {k: (roles.get(k) or {}).get("evidence", []) for k in ("temporal_nrw", "hydraulic_ops", "citizen_nlp")}
    f = _facts(item)
    name = f"{item.get('dma_name') or item['dma_id']} ({item['dma_id']})"
    v, fr = item["verdict"], item.get("freshness") or {}
    stale = fr.get("pressure") in ("stale", "offline")
    since = _dhaka(fr.get("pressure_last_live_at"))

    headline = {
        "corroborated_suspected_loss": f"{name} probably has a hidden leak. The meters, the pressure data and citizen complaints all point the same way.",
        "suspected_loss": f"{name} may have a hidden leak.",
        "suspected_loss_degraded_evidence": f"{name} may have a hidden leak, but its pressure sensor has not sent data"
                                            + (f" since {since}" if since else " recently") + ", so part of this is based on older readings.",
        "multi_cause": f"{name} probably has a hidden leak, and water demand there is unusually high at the same time.",
        "report_driven_suspicion": f"{name} has {_plural(f['raw'], 'complaint')} in the last 6 hours, which look like "
                                   f"{_plural(f['distinct'], 'separate problem')}. The meters and pressure look normal, so this is not a confirmed leak yet.",
        "data_artifact": f"The meter readings in {name} jumped because of a billing batch, not because water went missing. "
                         "This looks like a billing or meter error, not a leak.",
        "possible_loss_partial_evidence": f"{name} shows one unusual sign, but the other measurements do not back it up yet.",
        "unknown_not_normal": f"There is not enough reliable data on {name} to tell whether everything is fine.",
        "no_current_anomaly": f"Nothing unusual in {name} right now.",
        "unassessed_fallback": f"The intelligence service is offline, so {name} has not been analysed. Its place in the list is "
                               "based only on open work orders, deadlines and critical sites.",
    }.get(v, f"{name}: {v.replace('_', ' ')}.")

    seen = []
    for e in ev["temporal_nrw"]:
        if e.get("status") == "supports" and e.get("hypothesis") == "ARTIFACT":
            seen.append("The latest meter readings were flagged as part of a billing batch.")
            continue
        if e.get("status") != "supports" or not e.get("baseline"):
            continue
        val, base = e.get("value"), e.get("baseline")
        if e.get("unit") == "kL/h":
            seen.append(f"Water use at night is {_n(100 * (val / base - 1))}% above normal ({_n(val)} kL an hour, against about {_n(base)} normally).")
        elif e.get("unit") == "kL/day" and e.get("hypothesis") == "LEAK":
            seen.append(f"Water going into the area but not billed: {_n(val)} kL a day, against about {_n(base)} kL normally.")
        elif e.get("unit") == "kL/day" and e.get("hypothesis") == "DEMAND":
            seen.append(f"Billed water use is up {_n(100 * (val / base - 1))}% on normal ({_n(val)} kL a day, against about {_n(base)}).")
    for e in ev["hydraulic_ops"]:
        if e.get("source_type") == "pressure" and e.get("status") == "supports":
            sev = SEVERITY_EN.get(str(e.get("severity")).lower(), "")
            seen.append(f"The pressure sensor flagged a {sev + ' ' if sev else ''}pressure event (pressure at {_n(e.get('value'))} kPa) "
                        f"starting {_dhaka(e.get('observed_at')) or 'recently'}.")
        elif e.get("source_type") == "work_order":
            days = _days_between(e.get("observed_at"), run.get("as_of"))
            wo = (e.get("source_record_ids") or ["?"])[0]
            kind = WO_TYPE_EN.get(e.get("wo_type"), str(e.get("wo_type") or "work order").replace("_", " "))
            seen.append(f"Work order {wo} ({kind}) has been open for {_plural(days, 'day')}." if days is not None
                        else f"Work order {wo} ({kind}) is still open.")
    if f["raw"] and v != "report_driven_suspicion":
        seen.append("A citizen sent 1 complaint." if f["raw"] == 1 else
                    f"Citizens sent {f['raw']} complaints, all about the same problem." if f["distinct"] == 1 else
                    f"Citizens sent {f['raw']} complaints, which look like {f['distinct']} separate problems.")
    if stale and v != "suspected_loss_degraded_evidence":            # that headline already says it
        state = "is offline" if fr["pressure"] == "offline" else "has stopped sending fresh data"
        seen.append(f"The pressure sensor {state}" + (f"; its last reading was at {since}." if since else "."))
    if f["loss_range"] and f["loss_range"][1] >= 5 and v not in ("data_artifact", "no_current_anomaly"):
        seen.append(f"Rough estimate of extra water lost: {_n(f['loss_range'][0])} to {_n(f['loss_range'][1])} kL a day "
                    "(an estimate from the meters, not a measurement).")
    sites = item.get("critical_sites") or []
    if sites:
        seen.append("Important places in the area: " + ", ".join(f"{ARTICLE.get(s['site_type'], 'a ' + s['site_type'])} ({s['name']})"
                                                                for s in sites) + ".")

    sure_why = []
    if stale:
        sure_why.append("pressure data is out of date")
    if (item.get("ignorance_leak") or 0) > 0.4:
        sure_why.append("a lot is still unknown")
    if (item.get("conflict") or 0) > 0.3:
        sure_why.append("the data sources disagree")
    if item.get("gaps"):
        sure_why.append("some analysis is switched off")
    strength = STRENGTH_EN.get(item.get("evidence_strength"))
    sure = (f"How sure we are: {strength}" + (f", because {' and '.join(sure_why)}." if sure_why else ".")) if strength \
        else "How sure we are: not assessed (backup ranking)."

    todo = ACTION_EN.get(item["action"]["code"], item["action"]["text"])
    if v == "multi_cause":
        todo += " Because demand is also high, first check that the leak signal is not just extra water use."
    elif v == "suspected_loss_degraded_evidence":
        todo = "First get the pressure sensor working again or read it by hand. Then " + todo[0].lower() + todo[1:]
    elif v == "possible_loss_partial_evidence":
        todo = "Check the meter data for errors and keep an eye on night-time water use before sending a crew."
    decide = ("A person must review this before anyone is sent." if item.get("review_required")
              else "A person decides whether to act on this.") + " Nothing is sent automatically."

    paras = [headline]
    if seen:
        paras.append("What we see:\n" + "\n".join(f"• {x}" for x in seen))
    paras += [f"What to do next: {todo}", f"{sure} {decide}",
              f"(Ranked #{item['rank']} of the areas, priority {_n(item['priority'])} out of 100. "
              f"Based on data up to {_dhaka(run.get('as_of')) or run.get('as_of')}.)"]
    return {"lang": "en", "text": "\n\n".join(paras), "guardrail": GUARDRAIL_EN, "technical": technical(item, run)}


def technical(item: dict, run: dict) -> str:
    """The compact audit format (role tags, z-scores, belief values, run id) for engineers and judges."""
    f = _facts(item)
    evidence = []
    for role in ("temporal_nrw", "hydraulic_ops", "citizen_nlp"):
        for e in ((item.get("roles") or {}).get(role, {}) or {}).get("evidence", [])[:3]:
            if e.get("status") in ("supports", "unknown"):
                evidence.append(f"[{role}] {e['explanation']} ({e['status']})")
    caveats = list(item.get("strength_reasons", []))
    if f["feed"] in ("stale", "offline"):
        caveats.insert(0, f"Pressure feed {f['feed']} since {f['last_live']}: pressure evidence frozen at that time")
    lines = [
        f"PRIORITY CASE: {item['dma_id']} | Rank #{item['rank']} | Priority {item['priority']}",
        f"Pattern: {', '.join(dict.fromkeys(item.get('patterns') or [])) or 'none'} -> {item['verdict'].replace('_', ' ')}",
        "Evidence: " + ("; ".join(evidence[:5]) if evidence else "no supporting evidence recorded"),
        "Impact: " + (f"estimated additional loss proxy {f['loss_range'][0]}-{f['loss_range'][1]} kL/day; "
                      if f["loss_range"] and f["loss_range"][1] >= 5 else "") + (", ".join(f["sites"]) or "no critical sites mapped"),
        f"Next step: {item['action']['text']}" + (" (human review required)" if item.get("review_required") else ""),
        f"Evidence strength: {item['evidence_strength']}",
        "Caveat: " + ("; ".join(caveats) if caveats else "none"),
        f"Run {run.get('run_id')} as of {run.get('as_of')} ({run.get('model_version')}, {run.get('policy_version')})",
    ]
    return "\n".join(lines)


def bangla(item: dict, run: dict) -> dict:
    f = _facts(item)
    name = f"{item.get('dma_name') or ''} ({item['dma_id']})"
    v = item["verdict"]
    parts = []
    if v in ("corroborated_suspected_loss", "suspected_loss", "suspected_loss_degraded_evidence", "multi_cause"):
        parts.append(f"{name} এলাকায় সন্দেহজনক পানি অপচয়ের লক্ষণ দেখা যাচ্ছে।")
        if f["nf_pct"] is not None:
            parts.append(f"রাতে পানির প্রবাহ স্বাভাবিকের চেয়ে {bn(f['nf_pct'])}% বেশি।")
        if v == "multi_cause":
            parts.append("একই সময়ে পানির চাহিদাও বেড়েছে, তাই দুটি কারণই বিবেচনায় রাখা হয়েছে।")
    elif v == "report_driven_suspicion":
        parts.append(f"{name} এলাকায় গত ৬ ঘণ্টায় {bn(f['raw'])}টি অভিযোগ এসেছে, যা {bn(f['distinct'])}টি আলাদা ঘটনায় ভাগ করা হয়েছে।")
        parts.append("মিটার ও চাপের তথ্য স্বাভাবিক আছে, তাই এটি এখনো নিশ্চিত লিক নয়।")
    elif v == "data_artifact":
        parts.append(f"{name} এলাকায় বিলিং ব্যাচের কারণে মিটারকৃত ব্যবহার বেড়েছে কিন্তু ইনফ্লো বাড়েনি; এটি তথ্যগত সমস্যা, পাইপ লিকের প্রমাণ নয়।")
    elif v == "possible_loss_partial_evidence":
        parts.append(f"{name} এলাকায় আংশিক অস্বাভাবিকতা দেখা গেছে; আরও যাচাই প্রয়োজন।")
    elif v == "unassessed_fallback":
        parts.append("বিশ্লেষণ সেবা এখন চালু নেই; এই তালিকা শুধু কাজের অগ্রাধিকার, SLA ও গুরুত্বপূর্ণ স্থাপনার ভিত্তিতে তৈরি।")
    else:
        parts.append(f"{name} এলাকায় বর্তমানে কোনো উল্লেখযোগ্য অস্বাভাবিকতা ধরা পড়েনি।")
    if f["feed"] in ("stale", "offline") and f["last_live"]:
        parts.append(f"পানির চাপ মাপার সেন্সর থেকে তথ্য আসছে না (সর্বশেষ {bn(f['last_live'][11:16])} UTC)।")
    if item.get("evidence_strength") in BAND_BN:
        parts.append(f"তাই এই মূল্যায়নের ওপর আস্থা {BAND_BN[item['evidence_strength']]}।")
    parts.append(f"পরবর্তী নিরাপদ পদক্ষেপ: {ACTION_BN.get(item['action']['code'], item['action']['text'])}।")
    if item.get("review_required"):
        parts.append("মানুষের পর্যালোচনা প্রয়োজন; স্বয়ংক্রিয়ভাবে দল পাঠানো হবে না।")
    return {"lang": "bn", "text": " ".join(parts), "guardrail": GUARDRAIL_BN, "technical": technical(item, run)}
