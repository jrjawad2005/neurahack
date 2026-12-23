/* Leak Priority Desk: operator screen. Plain JS, no build step.
   Live: the server pushes every change over Server-Sent Events (/api/events); if that stream drops, the screen polls
   /api/status until it is back. Leaflet is used for the map when it loads; otherwise an offline SVG map is drawn. */
"use strict";

const S = {
  q: null, faults: { intel_down: false, db_down: false, disabled_roles: [] }, ready: null, sel: null, lang: "en",
  dtab: "summary", tab: "rejections", filter: "all", search: "", cases: [], closed: new Set(), drafts: {},
  detail: null, alert: null, fp: null, loadedAt: 0, breakerAt: 0, live: false, lastSeq: 0, es: null,
  pollTimer: null, loadTimer: null, loading: false, again: false, detailToken: 0, caseToken: 0, pendingCase: false,
  leaflet: null, lmap: null, llayer: null, toastSeen: {}, apiDown: false,
  view: "desk", cf: "open", csort: "priority", csearch: "", crewsData: null, logKind: "", logQ: "", logRows: [], logNext: null,
  openCase: null, caseData: null, mapFor: null, mapAll: false, staffOpen: false, viewToken: 0,
  dk: "metrics", dsrc: "all", ddma: "", dq: "",
  days: 14, balMode: "balance", an: null, anErr: null, mapData: null, kpiPrev: null, noAnim: false,
};
const SESSION = (() => { try { let s = sessionStorage.getItem("nrw_session"); if (!s) { s = "S-" + Math.random().toString(36).slice(2, 10); sessionStorage.setItem("nrw_session", s); } return s; } catch { return "S-" + Math.random().toString(36).slice(2, 10); } })();
const ACTOR = "coordinator";
const CREW_TYPE = { acoustic_survey: "Acoustic (listening) survey", excavation_repair: "Dig and repair", pressure_survey: "Pressure survey", meter_audit: "Meter audit" };
const MEMBER_ST = { on_duty: "On duty", off_duty: "Off duty", on_leave: "On leave", sick: "Sick" };
const TEAMS = { crew_lead_night: "Night crew lead", crew_lead_day: "Day crew lead", zone_engineer_mirpur: "Zone engineer (Mirpur)", meter_audit_team: "Meter audit team", nrw_analyst: "NRW analyst", billing_team: "Billing team" };
const ownerName = (o, crews) => { if (!o) return ""; const c = (crews || S.q?.crews || []).find((x) => x.crew_id === o); return c ? `${c.crew_name} (${o})` : (TEAMS[o] || hum(o)); };

/* ---------- plain-language vocabulary ---------- */
const PLAIN = {
  corroborated_suspected_loss: ["Likely leak: several sources agree", "red"],
  suspected_loss: ["Possible leak", "red"],
  suspected_loss_degraded_evidence: ["Possible leak, but some sensor data is out of date", "amber"],
  multi_cause: ["Likely leak, plus unusually high demand", "red"],
  report_driven_suspicion: ["Many complaints, but meters look normal: check on site first", "amber"],
  data_artifact: ["Probably a billing or meter error, not a leak", "blue"],
  possible_loss_partial_evidence: ["Something unusual, but only one sign so far", "amber"],
  unknown_not_normal: ["Not enough data to tell: needs a look", "amber"],
  no_current_anomaly: ["Normal: nothing unusual right now", "grey"],
  unassessed_fallback: ["Not assessed: backup ranking in use", "amber"],
};
const ACTION_PLAIN = {
  acoustic_verification: "Send a crew with listening equipment to find the leak",
  verify_first: "Check on site first: test the pressure and call back the people who complained",
  meter_review: "Ask the billing team to check the meters (no leak crew needed)",
  monitor: "Nothing to do now; keep watching",
  review: "A person needs to look at this area",
};
function actionText(it) {
  const a = it.action || {}; let t = ACTION_PLAIN[a.code] || a.text || "-";
  if (it.verdict === "multi_cause") t += ", but first rule out higher water use";
  else if (it.verdict === "suspected_loss_degraded_evidence") t = "Fix or hand-read the pressure sensor, then send a crew with listening equipment";
  else if (it.verdict === "possible_loss_partial_evidence") t = "Check the meter data and keep watching night-time use before sending a crew";
  return t;
}
const DECIDE = {
  corroborated_suspected_loss: "Approve an acoustic check by the proposed crew. Dig only after the leak is pinpointed.",
  suspected_loss: "Send an acoustic check now, or wait for pressure or complaint data to back it up?",
  suspected_loss_degraded_evidence: "Pressure data is out of date. Act on the last known readings, or get the sensor working first?",
  multi_cause: "Demand is also high. Make sure the leak signal is not just demand before any digging.",
  report_driven_suspicion: "Meters and pressure do not back up the complaints. Is a field check worth it, and do the complaints describe one place?",
  data_artifact: "Confirm the billing batch with the billing team. No field crew is needed.",
  possible_loss_partial_evidence: "Only one measure looks odd. Check the meter data before sending anyone.",
  unknown_not_normal: "Data is missing or contradictory. Review it by hand; do not assume it is fine.",
  no_current_anomaly: "Nothing to decide. Keep monitoring.",
  unassessed_fallback: "The intelligence service is offline. Prioritise by hand using work orders, deadlines and critical sites.",
};
const EVID = { High: "Strong", Medium: "Moderate", Low: "Weak" };
const prioBand = (p) => (p >= 60 ? "High" : p >= 35 ? "Medium" : "Low");
const FACTOR = {
  likelihood: ["Chance of a leak", "How strongly the evidence points to a leak"],
  magnitude: ["Water that may be lost", "Estimated extra loss, from the meter data"],
  consequence: ["Who is affected", "Hospitals, clinics, schools and population in the area"],
  urgency: ["How urgent", "Work-order deadlines and how long the problem has been open"],
};
const ROLE = { temporal_nrw: "Meter data (flow and billing)", hydraulic_ops: "Pressure and work orders", citizen_nlp: "Citizen complaints" };
const TRANSITIONS = { proposed: ["assigned", "escalated", "closed"], assigned: ["acknowledged", "escalated", "proposed"],
  acknowledged: ["in_progress", "escalated"], in_progress: ["resolved", "escalated"], resolved: ["closed", "in_progress", "escalated"],
  escalated: ["assigned", "in_progress", "closed"], closed: ["proposed"] };
const FLOW = ["proposed", "assigned", "acknowledged", "in_progress", "resolved", "closed"];
const STEP = { proposed: "New", assigned: "Assigned", acknowledged: "Seen", in_progress: "Working", resolved: "Fixed", closed: "Closed", escalated: "Escalated" };
const ACT = {
  assigned: ["Assign", "Give the case to the owner chosen above"], acknowledged: ["Mark as seen", "The owner confirms they have the case"],
  in_progress: ["Start work", "Work on the ground has begun"], resolved: ["Mark fixed", "The fix is done"],
  closed: ["Close case", "Nothing more to do"], escalated: ["Escalate", "Send it to the person chosen above for a higher-level decision"],
  proposed: ["Reopen / undo", "Put the case back to New"],
};
const cssv = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const VCOL = { red: "--red", amber: "--amber", blue: "--blue", grey: "--c8" };
const vcol = (verdict) => VCOL[plain(verdict)[1]] || "--c8";
const COL = new Proxy({}, { get: (_, k) => cssv(VCOL[k] || "--c8") || "#9aa0a6" });       // live theme colours for Leaflet

/* ---------- helpers ---------- */
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const hum = (s) => String(s ?? "").replace(/_/g, " ");
const plain = (v) => PLAIN[v] || [hum(v), "grey"];
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* storage unavailable: the screen still works */ } },
};
function local(ts) {
  if (!ts) return "";
  const d = new Date(ts); if (isNaN(d)) return "";
  d.setUTCHours(d.getUTCHours() + 6);
  return d.toISOString().replace("T", " ").slice(0, 16) + " Dhaka";
}
function clock(ts) { const d = ts ? new Date(ts) : new Date(); return isNaN(d) ? "" : d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }); }
async function api(path, opts = {}) {
  const ctl = new AbortController(); const t = setTimeout(() => ctl.abort(), opts.timeout || 15000);
  try {
    const r = await fetch(path, { headers: { "Content-Type": "application/json", "X-Session": SESSION, "X-Actor": ACTOR }, signal: ctl.signal, ...opts });
    const txt = await r.text();
    let d; try { d = txt ? JSON.parse(txt) : {}; } catch { d = { error: txt.slice(0, 200) }; }
    if (!r.ok) throw new Error(d.error || d.detail || r.statusText || `HTTP ${r.status}`);
    return d;
  } catch (e) {
    throw new Error(e.name === "AbortError" ? "the server took too long to answer" : e.message);
  } finally { clearTimeout(t); }
}
function toast(msg, level = "info", ms) {
  if (!msg) return;
  const now = Date.now();
  if (S.toastSeen[msg] && now - S.toastSeen[msg] < 3000) return;        // no duplicate toasts when buttons are spammed
  S.toastSeen[msg] = now;
  const box = $("toasts");
  while (box.children.length >= 3) box.firstChild.remove();
  const el = document.createElement("div");
  el.className = `toast ${level}`; el.textContent = msg; box.appendChild(el);
  setTimeout(() => el.remove(), ms || (level === "error" ? 7000 : 4500));
}
function confirmBox(title, text, okLabel = "OK") {
  return new Promise((resolve) => {
    $("modal-title").textContent = title; $("modal-text").textContent = text; $("modal-ok").textContent = okLabel;
    $("modal").classList.remove("hidden"); $("modal-ok").focus();
    const done = (v) => { $("modal").classList.add("hidden"); $("modal-ok").onclick = $("modal-cancel").onclick = null; document.removeEventListener("keydown", key); resolve(v); };
    const key = (e) => { if (e.key === "Escape") done(false); };
    $("modal-ok").onclick = () => done(true); $("modal-cancel").onclick = () => done(false);
    document.addEventListener("keydown", key);
  });
}

function promptBox(title, text, okLabel = "Save", label = "Note (saved in the history)", value = "") {
  return new Promise((resolve) => {
    $("modal-title").textContent = title; $("modal-text").textContent = text; $("modal-ok").textContent = okLabel;
    $("modal-in-wrap").classList.remove("hidden"); $("modal-in-lab").textContent = label; const inp = $("modal-input"); inp.value = value;
    $("modal-ok").className = "btn primary";
    $("modal").classList.remove("hidden"); inp.focus();
    const sync = () => { $("modal-ok").disabled = !inp.value.trim(); }; inp.oninput = sync; sync();
    const done = (v) => { $("modal").classList.add("hidden"); $("modal-in-wrap").classList.add("hidden"); $("modal-ok").className = "btn danger"; $("modal-ok").disabled = false;
      $("modal-ok").onclick = $("modal-cancel").onclick = inp.oninput = null; document.removeEventListener("keydown", key); resolve(v); };
    const key = (e) => { if (e.key === "Escape") done(null); };
    $("modal-ok").onclick = () => inp.value.trim() && done(inp.value.trim()); $("modal-cancel").onclick = () => done(null);
    document.addEventListener("keydown", key);
  });
}

/* ---------- click log: every screen action is stored in the database (batched; no typed text is sent) ---------- */
const TRACK = { q: [], timer: null };
function track(action, label, extra = {}) {
  TRACK.q.push({ ts: new Date().toISOString(), action, label: String(label || "").replace(/\s+/g, " ").trim().slice(0, 120), view: S.view, dma_id: extra.dma_id || S.sel || undefined, ...extra });
  if (TRACK.q.length >= 40) flushTrack(); else if (!TRACK.timer) TRACK.timer = setTimeout(flushTrack, 1500);
}
function flushTrack(beacon = false) {
  clearTimeout(TRACK.timer); TRACK.timer = null;
  if (!TRACK.q.length) return;
  const body = JSON.stringify({ session_id: SESSION, actor: ACTOR, events: TRACK.q.splice(0, 100) });
  if (beacon && navigator.sendBeacon) { navigator.sendBeacon("/api/ui-events", new Blob([body], { type: "application/json" })); return; }
  fetch("/api/ui-events", { method: "POST", headers: { "Content-Type": "application/json", "X-Session": SESSION }, body, keepalive: true }).catch(() => {});
}
function labelOf(el) {
  if (el.matches("input[type=checkbox]")) return (el.closest("label")?.querySelector("b")?.textContent || el.dataset.fault || el.dataset.role || "switch") + (el.checked ? ": on" : ": off");
  return String(el.getAttribute("aria-label") || el.textContent || el.value || el.title || el.id || el.tagName).trim();
}
document.addEventListener("click", (e) => {
  const el = e.target.closest("button, a, [role=button], [role=tab], summary, tr.click, input[type=checkbox], .ltip, .mdma");
  if (!el || el.closest("#modal-in-wrap")) return;
  const d = el.dataset || {}, row = el.closest("[data-case],[data-dma],[data-crew]")?.dataset || {};
  track(el.matches("[role=tab],[data-dtab],[data-view]") ? "tab" : el.matches("summary") ? "toggle" : el.matches("tr.click,.card") ? "select" : "click",
    labelOf(el), { target: el.id || d.to || d.view || d.dtab || d.filter || d.cf || d.replay || d.fault || d.role || String(el.getAttribute("class") || "").split(" ")[0] || el.tagName.toLowerCase(),
      case_id: d.case || row.case || undefined, crew_id: d.crew || row.crew || undefined, dma_id: d.dma || row.dma || S.sel || undefined, value: d.to || undefined });
}, true);
document.addEventListener("change", (e) => {
  const el = e.target;
  if (el.matches("select")) track("change", (el.closest("label")?.querySelector("span")?.textContent || el.name || el.getAttribute("class") || "choice") + ": " + (el.selectedOptions[0]?.textContent || el.value),
    { target: el.name || el.getAttribute("class") || el.id, value: el.value, case_id: el.closest("[data-case]")?.dataset.case, crew_id: el.closest("[data-crew]")?.dataset.crew || el.dataset.crew, });
}, true);
window.addEventListener("pagehide", () => flushTrack(true));
setInterval(() => flushTrack(), 5000);

/* ---------- loading (coalesced: never two loads at once, a request during a load is replayed after it) ---------- */
function scheduleLoad(ms = 120) { clearTimeout(S.loadTimer); S.loadTimer = setTimeout(load, ms); }
async function load() {
  if (S.loading) { S.again = true; return; }
  S.loading = true;
  try { await loadNow(); } finally { S.loading = false; if (S.again) { S.again = false; scheduleLoad(0); } }
}
async function loadNow() {
  let q;
  try { q = await api("/api/queue"); }
  catch (e) { showUnreachable(e.message); return false; }
  const [st, cases] = await Promise.all([api("/api/status").catch(() => null), api("/api/cases").catch(() => null), q.read_only ? null : loadAnalytics()]);   // database offline: charts keep their last values
  S.apiDown = false;
  S.q = q; S.ready = st; if (Array.isArray(cases)) S.cases = cases;
  if (st) { S.fp = st.fingerprint; S.faults = st.faults; }
  S.loadedAt = Date.now(); S.breakerAt = Date.now();
  if (!S.sel || !q.items.some((i) => i.dma_id === S.sel)) S.sel = q.items[0]?.dma_id || null;
  renderHeader(); renderGlance(); renderQueue(); syncDemo(); renderNav();
  await renderDetail();
  if (S.dtab === "map") await renderMap();
  if ($("datalog").open) renderOplog();
  refreshView();
  if (S.openCase) renderCasePanel();
  return true;
}
function showUnreachable(why) {
  S.apiDown = true;
  setPill("bad", "Cannot reach the platform");
  banner(`The screen cannot reach the platform (${esc(why)}). It will reconnect and refresh by itself.`, "red");
}

/* ---------- header, banner, glance ---------- */
function setPill(cls, text) { const p = $("status-pill"); p.className = `pill ${cls}`; p.textContent = `● ${text}`; }
function banner(text, kind, actions = "") {
  const b = $("banner");
  if (!text) { b.classList.add("hidden"); return; }
  b.className = "banner" + (kind === "amber" ? " amber" : "");
  $("banner-text").innerHTML = text; $("banner-actions").innerHTML = actions;
  b.querySelectorAll("[data-fix]").forEach((bt) => bt.onclick = () => clearFault(bt.dataset.fix, bt));
}
function breakerLeft() {
  const br = S.q?.breaker || {};
  if (br.state !== "open") return null;
  return Math.max(0, Math.round((br.retry_in_s || 0) - (Date.now() - S.breakerAt) / 1000));
}
function renderHeader() {
  const q = S.q, f = S.faults || {};
  $("asof").textContent = (q.as_of || "").replace("T", " ").replace("Z", " UTC"); $("asof-local").textContent = local(q.as_of);
  const disabled = q.input_summary?.disabled_roles || [];
  const stale = q.items.filter((i) => ["stale", "offline"].includes(i.freshness?.pressure));
  const br = q.breaker || {};
  // one plain-language status
  if (q.read_only) setPill("bad", "Database offline: read-only");
  else if (q.fallback_used) setPill("bad", "Backup ranking in use");
  else if (br.state && br.state !== "closed") setPill("warn", "Reconnecting to intelligence");
  else if (disabled.length) setPill("warn", "Some analysis switched off");
  else if (q.global_ingest_status !== "ok" || stale.length) setPill("warn", "Some data is out of date");
  else setPill("ok", "All systems normal");
  // banner: what is wrong, in plain words, with a fix button when it is a simulation
  const fixBtn = (k, label) => `<button class="btn" data-fix="${k}">${label}</button>`;
  if (q.read_only) banner(`<b>Database offline.</b> Showing the last good ranking (from ${esc(local(q.created_at) || q.run_id)}). Nothing can be saved until it is back.`, "red", f.db_down ? fixBtn("db_down", "Stop the simulation") : "");
  else if (q.fallback_used) {
    const left = breakerLeft();
    banner(`<b>Intelligence service offline.</b> A simple backup ranking is shown, so every area needs a human check. ${f.intel_down ? "This is a simulated failure." : `The screen will switch back by itself as soon as the service answers${left ? ` (next try in <span id="br-left">${left}</span> s)` : ""}.`}`, "red", f.intel_down ? fixBtn("intel_down", "Stop the simulation") : "");
  } else if (disabled.length) banner(`<b>Some analysis is switched off:</b> ${disabled.map((r) => esc(ROLE[r] || r)).join(", ")}. Rankings use the remaining sources and every area needs a check.`, "amber", fixBtn("roles", "Turn it back on"));
  else if (q.global_ingest_status !== "ok" || stale.length) banner(`<b>Some sensor data is out of date</b> in ${stale.length || "some"} area${stale.length === 1 ? "" : "s"}. Those areas are marked and their evidence is capped.`, "amber");
  else banner(null);
  // technical details (hidden until the status pill is clicked)
  const chip = (c, t, tip = "") => `<span class="chip ${c}" title="${esc(tip)}">${esc(t)}</span>`;
  $("status-details").innerHTML = [
    chip(q.intelligence_status === "intel" ? "ok" : "bad", `Ranking source: ${q.intelligence_status === "intel" ? "intelligence service" : "backup ranker"}`),
    chip(br.state === "closed" ? "ok" : br.state === "open" ? "bad" : "warn", `Circuit breaker: ${br.state}`, "Stops calling a failing service for a while, then tries again"),
    ...Object.entries(ROLE).map(([r, n]) => chip(disabled.includes(r) || q.fallback_used ? "bad" : (r === "hydraulic_ops" && stale.length) ? "warn" : "ok", `${n}: ${disabled.includes(r) || q.fallback_used ? "off" : (r === "hydraulic_ops" && stale.length) ? "partly stale" : "on"}`)),
    chip(S.ready?.database === "ok" ? "ok" : "bad", `Database: ${S.ready?.database === "ok" ? "ok" : S.ready ? "offline" : "?"}`),
    chip("", `Policy ${q.policy_version} · model ${q.model_version}`),
    chip("", `Run ${String(q.run_id).slice(4, 18)} · ${q.latency_ms} ms`, `${q.run_id}, created ${q.created_at}`),
  ].join("");
  $("run-meta").textContent = `Ranking ${q.model_version} · updated ${clock(q.created_at)} · ${q.items.length} areas`;
}
const needsAttention = (it) => it.verdict !== "no_current_anomaly" || it.review_required;
function renderGlance() {
  const q = S.q, items = q.items;
  const att = items.filter(needsAttention), top = items[0];
  $("g-attention-n").textContent = att.length; $("g-attention-sub").textContent = `of ${items.length} areas`;
  $("g-attention").classList.toggle("alert", att.length > 0);
  $("g-top-n").textContent = top ? (top.dma_name || top.dma_id) : "–";
  $("g-top-sub").textContent = top ? `${top.dma_id} · priority ${top.priority}` : "";
  const cc = q.case_counts || {}, cs = q.crew_summary || {};      // counted by the database, not the browser
  $("g-cases-n").textContent = cc.open ?? "–";
  $("g-cases-sub").textContent = cc.open === undefined ? "" : [cc.needs_owner ? `${cc.needs_owner} without an owner` : "all have an owner", cc.with_crew ? `${cc.with_crew} with a crew` : "", cc.overdue ? `${cc.overdue} overdue` : ""].filter(Boolean).join(" · ");
  $("g-cases").classList.toggle("alert", !!cc.overdue);
  $("g-crews-n").textContent = cs.free ?? "–";
  $("g-crews-sub").textContent = cs.total === undefined ? "" : `of ${cs.total} crews · ${cs.working || 0} on a job · ${cs.states?.off_shift || 0} off shift`;
  const review = items.filter((i) => i.review_required).length;
  let now;
  if (q.read_only) now = "The database is offline. Use the list as it was; changes cannot be saved yet.";
  else if (q.fallback_used) now = "The intelligence service is offline. Prioritise by hand from work orders and deadlines; every area needs a check.";
  else if (top && needsAttention(top)) now = `Start with <a href="#" data-go="${esc(top.dma_id)}"><b>${esc(top.dma_name || top.dma_id)}</b></a>: ${esc(actionText(top))}.${review > 1 ? ` ${review} areas need a human check.` : ""}`;
  else now = "Nothing unusual right now. Keep monitoring.";
  $("g-now").innerHTML = now;
  $("g-now").querySelectorAll("[data-go]").forEach((a) => a.onclick = (e) => { e.preventDefault(); select(a.dataset.go); });
}

/* ---------- queue ---------- */
function renderQueue() {
  const all = S.q?.items || [];
  const s = S.search.trim().toLowerCase();
  const items = all.filter((it) => (S.filter === "all" || needsAttention(it))
    && (!s || `${it.dma_id} ${it.dma_name || ""}`.toLowerCase().includes(s)));
  const cases = S.cases || [];
  $("queue").innerHTML = items.map((it) => {
    const [say, col] = plain(it.verdict);
    const c = it.contributions || {};
    const bar = Object.keys(FACTOR).filter((k) => c[k] !== undefined).map((k) => `<i style="width:${c[k]}%;background:var(--${k})" title="${esc(FACTOR[k][0])}: +${c[k]}"></i>`).join("");
    const crew = it.crew || {};
    const fr = it.freshness || {};
    const cs = cases.find((x) => x.dma_id === it.dma_id && x.status !== "closed");
    const rc = it.rank_change || {};
    const badges = [
      it.review_required ? `<span class="badge solid">Needs a human check</span>` : "",
      `<span class="badge ${it.evidence_strength === "High" ? "green" : it.evidence_strength === "Medium" ? "amber" : ""}" title="How strong the evidence is (separate from how urgent)">${esc(EVID[it.evidence_strength] || it.evidence_strength)} evidence</span>`,
      crew.status === "assigned" ? `<span class="badge blue" title="Sent from case ${esc(crew.case_id)}">Crew on site: ${esc(crew.crew_name || crew.crew_id)}</span>` : crew.status === "proposed" ? `<span class="badge green" title="A person still has to assign it">Crew suggested: ${esc(crew.crew_id)}</span>` : crew.status === "queued" ? `<span class="badge amber" title="${esc(hum(crew.reason))}">Crew: waiting</span>` : "",
      cs ? `<span class="badge blue">Case: ${esc(STEP[cs.status] || hum(cs.status))}${cs.owner ? " · " + esc(ownerName(cs.owner)) : ""}</span>` : "",
      ["stale", "offline"].includes(fr.pressure) ? `<span class="badge ${fr.pressure === "offline" ? "red" : "amber"}">Pressure sensor ${esc(fr.pressure)}</span>` : "",
      it.report_summary?.raw_submissions ? `<span class="badge">${it.report_summary.raw_submissions} complaints → ${it.report_summary.distinct_incidents} incident${it.report_summary.distinct_incidents === 1 ? "" : "s"}</span>` : "",
      rc.delta ? `<span class="badge" title="${esc(rc.reason || "")}">${rc.delta > 0 ? "▲" : "▼"} ${Math.abs(rc.delta)}</span>` : "",
    ].join("");
    return `<div class="card k-${col} ${S.sel === it.dma_id ? "sel" : ""}" data-dma="${esc(it.dma_id)}" role="button" tabindex="0" aria-pressed="${S.sel === it.dma_id}"
        aria-label="Rank ${it.rank}: ${esc(it.dma_name || it.dma_id)}, priority ${it.priority}, ${esc(say)}">
      <div class="row"><span class="rank">${it.rank}</span><div class="who"><div class="name">${esc(it.dma_name || it.dma_id)}</div><div class="code">${esc(it.dma_id)}</div></div>
        <div class="score" title="Priority from 0 to 100. Higher means look sooner.">${Charts.ring(it.priority, { size: 38, thick: 4, color: vcol(it.verdict) === "--c8" ? "--c1" : vcol(it.verdict) })}<div><b>${it.priority}</b><small>${prioBand(it.priority)} priority</small></div></div></div>
      <div class="say ${col}">${esc(say)}</div>
      <div class="next">Next: ${esc(actionText(it))}</div>
      ${S.an?.areas?.[it.dma_id] ? `<div class="trend">${Charts.spark(S.an.areas[it.dma_id].night, { w: 110, h: 26, color: vcol(it.verdict) === "--c8" ? "--c1" : vcol(it.verdict) })}<span>night use, 14 days</span></div>` : ""}
      <div class="badges">${badges}</div>
      <div class="prio-bar" title="What the priority score is made of">${bar}</div></div>`;
  }).join("") || `<div class="empty">${s ? `No area matches “${esc(S.search)}”.` : "Nothing needs attention right now."} <button class="btn ghost" id="q-showall">Show all areas</button></div>`;
  const sa = $("q-showall"); if (sa) sa.onclick = () => { $("search").value = ""; S.search = ""; setFilter("all"); };
}
function setFilter(f) {
  S.filter = f;
  document.querySelectorAll("[data-filter]").forEach((b) => { const on = b.dataset.filter === f; b.classList.toggle("sel", on); b.setAttribute("aria-pressed", on); });
  renderQueue();
}
function select(dma) {
  if (!dma) return;
  const changed = S.sel !== dma;
  if (changed) S.mapAll = false;
  S.sel = dma; renderQueue();
  if (changed) { $("detail").scrollTop = 0; $("center-pane").scrollTop = 0; }
  renderDetail().then(() => { if (S.dtab === "map") renderMap(); });
}

/* ---------- detail ---------- */
async function renderDetail() {
  const dma = S.sel;
  if (!dma) { $("detail-title").textContent = "Select an area"; $("detail").innerHTML = `<div class="empty">Pick an area on the left.</div>`; return; }
  const tok = ++S.detailToken;
  let d, al;
  try {
    [d, al] = await Promise.all([api(`/api/dma/${encodeURIComponent(dma)}`), api(`/api/alerts/${encodeURIComponent(dma)}?lang=${S.lang}`)]);
  } catch (e) {
    if (tok === S.detailToken) $("detail").innerHTML = `<div class="empty">Could not load this area: ${esc(e.message)}. It will retry automatically.</div>`;
    return;
  }
  if (tok !== S.detailToken) return;                  // a newer selection is already being drawn
  S.detail = d; S.alert = al;
  $("detail-title").textContent = `${d.dma?.name || dma} · ${dma}`;
  renderTab();
  renderCase();
}
function renderTab() {
  document.querySelectorAll("[data-dtab]").forEach((b) => { const on = b.dataset.dtab === S.dtab; b.classList.toggle("sel", on); b.setAttribute("aria-selected", on); });
  $("mapbox").classList.toggle("hidden", S.dtab !== "map");
  $("detail").classList.toggle("hidden", S.dtab === "map");
  if (S.dtab === "map") return;
  const d = S.detail, it = d?.item;
  if (!d) return;
  if (!it) { $("detail").innerHTML = `<div class="empty">This area is not in the current ranking.</div>`; return; }
  $("detail").innerHTML = S.dtab === "summary" ? tabSummary(d, it) : S.dtab === "evidence" ? tabEvidence(d, it) : tabReadings(d, it);
  $("detail").querySelectorAll("details.sec").forEach((el) => el.addEventListener("toggle", () => { el.open ? S.closed.delete(el.dataset.sec) : S.closed.add(el.dataset.sec); }));
  const cp = $("copy-msg");
  if (cp) cp.onclick = async () => { try { await navigator.clipboard.writeText(S.alert?.text || ""); toast("Message copied", "success"); } catch { toast("Copy is not allowed here; select the text instead.", "warning"); } };
  const oc = $("go-case");
  if (oc) oc.onclick = () => { const c = (S.detail?.cases || []).find((x) => x.status !== "closed"); if (c) openCase(c.case_id); else createCase(oc); };
}
function tabSummary(d, it) {
  const [say, col] = plain(it.verdict);
  const crew = it.crew || {};
  const crewMain = crew.status === "assigned" ? (crew.crew_name || crew.crew_id) : crew.status === "proposed" ? crew.crew_id : crew.status === "queued" ? "Waiting" : "Not needed";
  const crewSub = crew.status === "assigned" ? `on site for ${crew.case_id}` : crew.status === "proposed" ? "suggested; a person must assign it" : crew.status === "queued" ? hum(crew.reason) : "no crew job proposed";
  const why = (it.strength_reasons || []).filter((r) => !r.startsWith("Bel(")).join("; ");
  const fr = it.freshness || {};
  const al = S.alert || {};
  const hasCase = (d.cases || []).some((c) => c.status !== "closed");
  const ac = (d.cases || []).find((c) => c.status !== "closed");
  return `<div class="headline ${col}">${esc(say)}</div>
    <div class="muted">Rank ${it.rank} of ${S.q.items.length}${it.review_required ? " · <b>needs a human check</b>" : ""}${["stale", "offline"].includes(fr.pressure) ? ` · pressure sensor ${esc(fr.pressure)} since ${esc(local(fr.pressure_last_live_at))}` : ""}</div>
    <div class="tiles">
      <div class="tile" title="0 to 100: how soon to look at it">${Charts.ring(it.priority, { size: 46, thick: 5, color: vcol(it.verdict) === "--c8" ? "--c1" : vcol(it.verdict) })}<small>Priority</small><b>${it.priority}</b> <span class="sub2">/ 100 · ${prioBand(it.priority)}</span></div>
      <div class="tile" title="How strong the evidence is. Separate from priority."><small>Evidence</small><b>${esc(EVID[it.evidence_strength] || it.evidence_strength)}</b><div class="sub2">${esc(why || "based on all sources together")}</div></div>
      <div class="tile" title="Crew availability is shown separately from risk."><small>Crew</small><b>${esc(crewMain)}</b><div class="sub2">${esc(crewSub)}</div></div>
    </div>
    <div class="decide"><span class="lab">What you need to decide</span>${esc(DECIDE[it.verdict] || "Review this area.")}</div>
    <div class="decide"><span class="lab">Suggested next step</span>${esc(actionText(it))}.
      <div class="btnrow"><button class="btn primary" id="go-case" ${ac ? `data-case="${esc(ac.case_id)}"` : ""}>${hasCase ? `Go to the case (${esc(STEP[ac.status] || hum(ac.status))})` : "Open a case"}</button>
      <button class="btn ghost" data-jump="evidence">Why this rank?</button></div></div>
    <div class="msg-head"><h3>Message for the control room ${S.lang === "bn" ? "(বাংলা)" : ""}</h3><button class="btn ghost" id="copy-msg">Copy</button></div>
    <div class="msg ${S.lang === "bn" ? "bn" : ""}">${esc(al.text || "")}</div>
    <div class="guard">${esc(al.guardrail || "")}</div>
    ${al.technical ? `<details class="gloss" data-sec="tech-msg" ${S.closed.has("open-tech-msg") ? "open" : ""}><summary>Technical version (for audit and engineers)</summary><div class="msg tech-msg">${esc(al.technical)}</div></details>` : ""}`;
}
function tabEvidence(d, it) {
  const ev = Object.values(it.roles || {}).flatMap((r) => r.evidence || []);
  const col = (st, cls, title) => `<div class="evcol ${cls}"><h4>${title}</h4><ul>${ev.filter((e) => e.status === st).map((e) => `<li>${esc(e.explanation)}</li>`).join("") || "<li class='muted'>nothing</li>"}</ul></div>`;
  const b = it.belief?.LEAK || { bel: 0, pl: 0, betp: 0 };
  const k = Number(it.conflict || 0);
  const factors = Object.keys(FACTOR).map((f) => `<div class="factor" title="${esc(FACTOR[f][1])}"><span>${FACTOR[f][0]}</span><div class="fb"><i style="width:${it.criteria?.[f] ?? 0}%;background:var(--${f})"></i></div><span class="fv">+${it.contributions?.[f] ?? 0}</span></div>`).join("");
  let roles = "";
  for (const [key, title] of Object.entries(ROLE)) {
    const r = it.roles?.[key] || { status: "unavailable" };
    let body = "";
    if (r.patterns?.length) body += `<div class="badges">${r.patterns.map((p) => `<span class="badge">${esc(hum(p.name))} ${p.strength}</span>`).join("")}</div>`;
    if (key === "citizen_nlp" && r.summary) {
      const s = r.summary;
      body += `<div class="flow"><span>${s.raw_submissions} complaints</span>→<span>${s.explicit_duplicate_links ?? 0} marked duplicates</span>+<span>${s.algorithmic_duplicate_links ?? 0} look-alike texts</span>→<span><b>${s.distinct_incidents} separate incident${s.distinct_incidents === 1 ? "" : "s"}</b></span></div>`;
      if (r.count_test) body += `<div class="tech">How unusual this many complaints is: p = ${Number(r.count_test.p_value).toPrecision(2)} (${esc(r.count_test.method)}). This is not the chance of a leak.</div>`;
      for (const c of r.clusters || []) body += `<div class="ev"><span class="ic">•</span><span>${esc(hum(c.complaint_type))}: ${c.raw} complaint${c.raw === 1 ? "" : "s"} (${esc(c.report_ids.join(", "))})${c.needs_review ? " · location unclear, needs a check" : ""}</span></div>`;
    }
    for (const e of r.evidence || []) {
      const icon = e.status === "supports" ? "✓" : e.status === "contradicts" ? "✗" : "?";
      body += `<div class="ev"><span class="ic s-${esc(e.status)}">${icon}</span><span>${esc(e.explanation)}<div class="tech">${esc(e.status)} ${esc(e.hypothesis || "")} · ${esc(e.kind || "")}${e.unit ? " · " + esc(e.unit) : ""}${e.source_record_ids ? " · " + esc(e.source_record_ids.slice(0, 4).join(", ")) : ""}${e.observed_at ? " · observed " + esc(e.observed_at) : ""}</div></span></div>`;
    }
    for (const l of r.limitations || []) body += `<div class="tech">Limitation: ${esc(l)}</div>`;
    if (key === "temporal_nrw" && r.loss_proxy_kl_day) body += `<div class="tech">Estimated extra loss: ${r.loss_proxy_kl_day.range[0]}–${r.loss_proxy_kl_day.range[1]} kL/day. An estimate, not a measured leak volume.</div>`;
    if (r.mass) body += `<div class="tech">mass ${Object.entries(r.mass).map(([a, x]) => `${esc(a)} ${Number(x).toFixed(2)}`).join(" · ")} · trust α ${it.reliability?.[key] ?? "-"}</div>`;
    const stTxt = r.status === "available" ? "working" : r.status === "degraded" ? "partly out of date" : r.status === "insufficient_data" ? "not enough data" : "off";
    roles += `<details class="sec" data-sec="role-${key}" ${S.closed.has("open-role-" + key) ? "open" : ""}><summary><span>${esc(title)}</span><span class="badge ${r.status === "available" ? "green" : "amber"}">${stTxt}</span></summary>${body || '<div class="muted">No information from this source.</div>'}</details>`;
  }
  return `<h3 style="margin-top:0">What points which way</h3>
    <div class="cols3">${col("supports", "sup", "✓ Supports")}${col("contradicts", "con", "✗ Goes against")}${col("unknown", "unk", "? Unknown")}</div>
    <h3>How sure are we that it is a leak?</h3>
    <div class="meter" title="Solid: firm evidence. Striped: not ruled out yet."><div class="bel" style="width:${100 * b.bel}%"></div><div class="ign" style="left:${100 * b.bel}%;width:${100 * (b.pl - b.bel)}%"></div></div>
    <div class="muted">Solid part: firm evidence (${b.bel}). Striped part: not ruled out yet (up to ${b.pl}). The sources ${k < 0.1 ? "agree" : k < 0.3 ? "partly disagree" : "disagree strongly"}.${it.gaps?.length ? ` Missing sources: ${esc(it.gaps.map((g) => ROLE[g] || g).join(", "))}.` : ""}</div>
    <h3>What makes up the priority score (${it.priority})</h3>${factors}
    <h3>Details from each source</h3>${roles}
    <details class="gloss"><summary>Technical terms</summary><dl>
      <dt>Belief (Bel)</dt><dd>Evidence that directly supports a leak: the solid part of the bar.</dd>
      <dt>Plausibility (Pl)</dt><dd>What has not been ruled out. The striped part is the unknown.</dd>
      <dt>BetP</dt><dd>A single decision value used for ranking. Not a calibrated probability.</dd>
      <dt>Conflict K</dt><dd>How much the three sources disagree (now ${k}).</dd>
      <dt>Trust α</dt><dd>How much each source is trusted, 0 to 1, based on how fresh and complete its data is.</dd></dl></details>`;
}
function readingsCharts(d, it) {
  const sr = d.series || [];
  if (!sr.length) return `<div class="muted">No readings.</div>`;
  const ev = it?.roles?.temporal_nrw?.evidence || [];
  const nfB = ev.find((e) => e.unit === "kL/h")?.baseline, gapB = ev.find((e) => e.unit === "kL/day" && e.hypothesis === "LEAK")?.baseline;
  const labels = sr.map((r) => dayLab(r.observed_at));
  const w = Math.max(280, ($("detail").clientWidth || 520) - 30);
  const real = sr.map((r) => r.record_source !== "generated");
  const tipT = (i) => `${local(sr[i].observed_at).slice(0, 10)}${real[i] ? " · real reading" : " · generated history"}${(sr[i].flags || []).length ? " · " + sr[i].flags.join(", ") : ""}`;
  const a1 = Charts.area({ w, h: 170, labels, series: [{ name: "Night use (kL/h)", values: sr.map((r) => r.night_flow_kl_h), color: "--c1" }], refLine: nfB, refLabel: nfB ? `normal ≈ ${nfB}` : "", highlightLast: true, tipTitle: tipT, yfmt: (x) => Charts.fmt(x, 1), anim: !S.noAnim, label: "Night-time water use per day" });
  const a2 = Charts.area({ w, h: 170, labels, series: [{ name: "Not billed (kL/day)", values: sr.map((r) => Math.round((r.inflow_kl - r.metered_consumption_kl) * 10) / 10), color: "--c2" }], refLine: gapB, refLabel: gapB ? `normal ≈ ${gapB}` : "", highlightLast: true, tipTitle: tipT, anim: !S.noAnim, label: "Water into the area that was not billed, per day" });
  return `<div class="readings-chart"><div class="chart-legend-inline"><span><i style="background:var(--c1)"></i><b>Night-time use</b> (kL an hour; leaks show up most at night)</span></div>${a1}</div>
    <div class="readings-chart" style="margin-top:10px"><div class="chart-legend-inline"><span><i style="background:var(--c2)"></i><b>Water in minus water billed</b> (kL a day)</span></div>${a2}</div>
    <div class="muted" style="font-size:12px;margin-top:6px">Last ${sr.length} days, hover for each day. Dashed line: this area's normal level. ${real.filter(Boolean).length} of the days are real readings; the rest is generated history.</div>`;
}
function tabReadings(d, it) {
  let h = `<h3 style="margin-top:0">Readings compared with normal</h3>${readingsCharts(d, it)}`;
  if (d.quality_events?.length) h += `<h3>Data-quality warnings</h3>${d.quality_events.map((q) => { let fl = []; try { fl = JSON.parse(q.flags_json); } catch { /* keep empty */ }
    return `<div class="ev"><span class="ic s-unknown">!</span><span>${esc(fl.join(", "))} from ${esc(local(q.effective_at))}${q.effective_until ? " until " + esc(local(q.effective_until)) : " (still active)"}. The reading itself is kept unchanged (observed ${esc(q.applies_to_observed_at)}).</span></div>`; }).join("")}`;
  if (d.sensors?.length) h += `<h3>Pressure sensor</h3><div class="kv"><div>Sensor</div><div>${esc(d.sensors[0].sensor_id)}</div><div>Status</div><div>${esc(d.sensors[0].feed_status)}</div><div>Last live</div><div>${esc(local(d.sensors[0].last_live_at) || "-")}</div></div>`;
  if (d.work_orders?.length) h += `<h3>Work orders</h3>${d.work_orders.map((w) => `<div class="ev"><span class="ic">•</span><span><b>${esc(w.wo_id)}</b> ${esc(hum(w.type))} · ${esc(w.status)}${w.assignee_role ? " · " + esc(w.assignee_role) : ""} · opened ${esc(local(w.opened_at))}</span></div>`).join("")}`;
  if (d.critical_sites?.length) h += `<h3>Critical sites</h3>${d.critical_sites.map((s) => `<div class="ev"><span class="ic">▢</span><span>${esc(s.name)} (${esc(s.site_type)})</span></div>`).join("")}`;
  return h;
}

/* ---------- map (Leaflet when available, offline SVG otherwise) ---------- */
function loadScript(src, ms = 10000) {
  return new Promise((res) => {
    const el = document.createElement("script"); el.src = src; let done = false;
    const fin = (ok) => { if (!done) { done = true; res(ok && !!window.L); } };
    el.onload = () => fin(true); el.onerror = () => fin(false); setTimeout(() => fin(false), ms);
    document.head.appendChild(el);
  });
}
function loadCss(href, ms = 4000) {
  return new Promise((res) => { const l = document.createElement("link"); l.rel = "stylesheet"; l.href = href; l.onload = l.onerror = res; setTimeout(res, ms); document.head.appendChild(l); });
}
let leafletLoad = null;                          // one shared load, even when two maps ask at once
function initLeaflet() { return leafletLoad || (leafletLoad = loadLeaflet()); }
async function loadLeaflet() {
  const v = await api("/api/version").catch(() => ({}));
  const sources = [["https://unpkg.com/leaflet@1.9.4/dist/leaflet.js", "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"]];
  if (v.leaflet_vendored) sources.unshift(["/static/vendor/leaflet/leaflet.js", "/static/vendor/leaflet/leaflet.css"]);
  for (const [js, css] of sources) {
    if (await loadScript(js)) { await loadCss(css); S.leaflet = true; return true; }
  }
  S.leaflet = false; return false;
}
async function renderMap() {
  let m;
  try { m = await api("/api/map"); } catch (e) { $("map").innerHTML = `<div class="empty">Map unavailable: ${esc(e.message)}</div>`; return; }
  const colOf = (d) => COL[plain(d.verdict)[1]] || COL.grey;
  if (await initLeaflet()) {
    $("map-mode").textContent = "Map tiles © OpenStreetMap (plain background if tiles cannot load)";
    if (!S.lmap) {
      $("map").innerHTML = '<div id="lmap" style="height:100%"></div>';
      S.lmap = L.map("lmap"); L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 18, attribution: "&copy; OpenStreetMap" }).addTo(S.lmap);
      S.lmap.attributionControl.setPrefix('<a href="https://leafletjs.com" target="_blank" rel="noopener">Leaflet</a>');
      S.llayer = L.layerGroup().addTo(S.lmap);
      S.lmap.fitBounds(m.dmas.map((d) => [d.centroid_lat, d.centroid_lon]), { padding: [30, 30] });
    }
    S.llayer.clearLayers();
    for (const d of m.dmas) if (d.polygon) L.polygon(d.polygon.map((p) => [p[1], p[0]]), { color: colOf(d), weight: S.sel === d.dma_id ? 4 : 2, fillOpacity: S.sel === d.dma_id ? 0.28 : 0.12 }).on("click", () => select(d.dma_id)).addTo(S.llayer);
    for (const r of m.reports) L.circleMarker([r.lat, r.lon], { radius: 3, color: cssv("--c3"), weight: 1, fillOpacity: 0.7 }).bindTooltip(`${r.report_id}: ${r.text}`).addTo(S.llayer);
    for (const t of m.sites) L.circleMarker([t.lat, t.lon], { radius: 4, color: cssv("--map-ink"), fillColor: cssv("--map-site"), fillOpacity: 1, weight: 1.5 }).bindTooltip(`${t.site_type}: ${t.name}`).addTo(S.llayer);
    for (const d of m.dmas) {
      L.circleMarker([d.centroid_lat, d.centroid_lon], { radius: 6 + Math.sqrt((d.population_est || 30000) / 3000), color: S.sel === d.dma_id ? cssv("--ink") : cssv("--panel-solid"), weight: S.sel === d.dma_id ? 3 : 1, fillColor: colOf(d), fillOpacity: 0.85 })
        .bindTooltip(`#${d.rank ?? "-"} ${d.dma_id.slice(4)}`, { permanent: true, direction: "right", className: "ltip" }).on("click", () => select(d.dma_id)).addTo(S.llayer);
    }
    const selD = m.dmas.find((d) => d.dma_id === S.sel), want = S.mapAll || !selD ? "all" : S.sel;
    $("map-focus").textContent = want === "all" ? "Showing all areas" : `Zoomed to ${selD.name || selD.dma_id}`;
    $("map-all").disabled = want === "all"; $("map-sel").disabled = !selD || want !== "all";
    const zoom = S.mapFor !== want;
    S.mapFor = want;
    setTimeout(() => {
      if (!S.lmap) return;
      S.lmap.invalidateSize();
      if (!zoom) return;                                       // a live refresh never undoes the operator's own panning
      if (want === "all") S.lmap.fitBounds(m.dmas.map((d) => [d.centroid_lat, d.centroid_lon]), { padding: [30, 30] });
      else if (selD.polygon) S.lmap.fitBounds(selD.polygon.map((p) => [p[1], p[0]]), { padding: [40, 40], maxZoom: 16 });
      else S.lmap.setView([selD.centroid_lat, selD.centroid_lon], 15);
    }, 60);
    return;
  }
  $("map-mode").textContent = "Offline map (no map tiles). Two areas have outlines; the others are shown as a dot.";
  const selD = m.dmas.find((d) => d.dma_id === S.sel), focus = !S.mapAll && selD;
  $("map-focus").textContent = focus ? `Zoomed to ${selD.name || selD.dma_id}` : "Showing all areas";
  $("map-all").disabled = !focus; $("map-sel").disabled = !selD || !!focus; S.mapFor = focus ? S.sel : "all";
  $("map").innerHTML = svgMap(m, { W: 640, H: 420, focus: focus ? selD : null, sel: S.sel });
}

function svgMap(m, o) {
  const W = o.W, H = o.H, focus = o.focus;
  const pts = focus ? (focus.polygon || []).concat([[focus.centroid_lon, focus.centroid_lat]]) : m.dmas.flatMap((d) => (d.polygon || []).concat([[d.centroid_lon, d.centroid_lat]]));
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]), pad = focus ? 0.006 : 0.004;
  const x0 = Math.min(...xs) - 0.01 - pad, x1 = Math.max(...xs) + 0.03 + pad, y0 = Math.min(...ys) - 0.008 - pad, y1 = Math.max(...ys) + 0.008 + pad;
  const k = Math.min(W / (x1 - x0), H / (y1 - y0));
  const X = (lon) => (lon - x0) * k + (W - (x1 - x0) * k) / 2, Y = (lat) => H - ((lat - y0) * k + (H - (y1 - y0) * k) / 2);
  const cv = (d) => `var(${vcol(d.verdict)})`;
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Map of the areas coloured by status. The list of areas has the same information.">`;
  s += `<defs><pattern id="mgrid" width="28" height="28" patternUnits="userSpaceOnUse"><path d="M28 0H0V28" fill="none" style="stroke:var(--grid)"/></pattern></defs><rect width="${W}" height="${H}" fill="url(#mgrid)"/>`;
  for (const d of m.dmas) if (d.polygon) s += `<polygon class="map-poly" points="${d.polygon.map((p) => `${X(p[0])},${Y(p[1])}`).join(" ")}" style="fill:${cv(d)};fill-opacity:${o.sel === d.dma_id ? .28 : .14};stroke:${cv(d)}"/>`;
  if (o.reports !== false) for (const r of m.reports) s += `<circle class="map-report" cx="${X(r.lon)}" cy="${Y(r.lat)}" r="2.6" data-tip="${esc(r.report_id)}: ${esc(r.text)}"/>`;
  for (const t of m.sites) s += `<rect class="map-site" x="${X(t.lon) - 3.5}" y="${Y(t.lat) - 3.5}" width="7" height="7" rx="1.5" data-tip="${esc(hum(t.site_type))}: ${esc(t.name)}"/>`;
  for (const d of m.dmas) {
    const base = o.byPriority ? 5 + (d.priority || 0) / 7 : 6 + Math.sqrt((d.population_est || 30000) / 3000);
    const r = base, sel = o.sel === d.dma_id, cx = X(d.centroid_lon), cy = Y(d.centroid_lat), red = plain(d.verdict)[1] === "red";
    const tip = `#${d.rank ?? "-"} ${d.name || d.dma_id} (${d.dma_id})\n${plain(d.verdict)[0]}${d.priority !== undefined && d.priority !== null ? `\nPriority ${d.priority} / 100` : ""}\nClick to open`;
    if (red) s += `<circle class="map-ring" cx="${cx}" cy="${cy}" r="${r}" style="stroke:${cv(d)}" pointer-events="none"/>`;   // outside the clickable group so the target never moves
    s += `<g class="mdma" data-dma="${esc(d.dma_id)}" data-act="desk:${esc(d.dma_id)}" data-tip="${esc(tip)}" style="cursor:pointer" tabindex="0" role="button" aria-label="${esc(tip.replace(/\n/g, ", "))}">`
      + `<circle class="core" cx="${cx}" cy="${cy}" r="${r}" style="fill:${cv(d)};fill-opacity:.9;stroke:${sel ? "var(--ink)" : "var(--panel-solid)"};stroke-width:${sel ? 3 : 1.5}"/>`
      + `<text class="map-label" x="${cx + r + 4}" y="${cy + 4}" ${sel ? 'font-weight="800"' : 'font-weight="600"'}>#${d.rank ?? "-"} ${esc(d.dma_id.slice(4))}</text></g>`;
  }
  return s + "</svg>";
}

/* ---------- follow-up (case) ---------- */
function typingIn(id) { const a = document.activeElement; return !!(a && $(id) && $(id).contains(a) && (a.tagName === "TEXTAREA" || a.tagName === "SELECT" || a.tagName === "INPUT")); }
function typingInCase() { return typingIn("case"); }
function saveDrafts(where) {
  document.querySelectorAll(`#${where} .form[data-case]`).forEach((f) => {
    const note = f.querySelector(".note").value, owner = f.querySelector(".owner").value, k = `${where}:${f.dataset.case}`;
    if (note.trim() || owner !== f.dataset.owner) S.drafts[k] = { note, owner }; else delete S.drafts[k];
  });
}
function stepper(status) {
  if (status === "escalated") return `<div class="steps"><span class="esc">Escalated</span></div>`;
  const i = FLOW.indexOf(status);
  return `<div class="steps" role="list" aria-label="Case progress: ${esc(STEP[status] || status)}">${FLOW.map((s, n) => `<span role="listitem" class="${n < i ? "done" : n === i ? "now" : ""}" ${n === i ? 'aria-current="step"' : ""}>${STEP[s]}</span>`).join("")}</div>`;
}
function ownerSelect(c, sel) {
  const crews = S.q?.crews || [];
  const opt = (v, label, dis) => `<option value="${esc(v)}" ${v === sel ? "selected" : ""} ${dis ? "disabled" : ""}>${esc(label)}</option>`;
  const crewOpts = crews.map((k) => {
    const mine = c.crew_id === k.crew_id;
    const st = mine ? "on this case" : k.state === "on_job" ? `on a job (${k.job_count} of ${k.capacity})` : k.state_label.toLowerCase();
    return opt(k.crew_id, `${k.crew_name} · ${st}`, !k.assignable && !mine);
  }).join("");
  const extra = sel && !crews.some((k) => k.crew_id === sel) && !TEAMS[sel] ? opt(sel, hum(sel)) : "";
  return `<select class="owner sel-crew"><option value="" ${sel ? "" : "selected"}>— choose —</option><optgroup label="Field crews (go to the area)">${crewOpts}</optgroup><optgroup label="Teams and people">${Object.entries(TEAMS).map(([k, v]) => opt(k, v)).join("")}${extra}</optgroup></select>`;
}
function caseFormHtml(c, where) {
  const allowed = TRANSITIONS[c.status] || [];
  const dr = S.drafts[`${where}:${c.case_id}`] || {};
  const ownerSel = dr.owner ?? c.owner ?? "";
  const next = FLOW[FLOW.indexOf(c.status) + 1];
  const it = (S.q?.items || []).find((i) => i.dma_id === c.dma_id);
  const sug = it?.crew?.status === "proposed" && !c.crew_id ? (S.q?.crews || []).find((k) => k.crew_id === it.crew.crew_id) : null;
  return `<div class="form" data-case="${esc(c.case_id)}" data-owner="${esc(c.owner ?? "")}">
      <label><span>Who does it (crew or team)</span>${ownerSelect(c, ownerSel)}</label>
      ${sug ? `<div class="hint">Suggested crew: <a href="#" class="use-sug" data-crew="${esc(sug.crew_id)}">${esc(sug.crew_name)}</a> (free and the right type)</div>` : ""}
      <label><span>Note <span class="req">(required)</span></span><textarea class="note" rows="2" placeholder="What happened or why? Saved in the history.">${esc(dr.note || "")}</textarea></label>
      <div class="btnrow">${allowed.map((t) => `<button data-to="${t}" class="btn ${t === next ? "primary" : t === "escalated" ? "danger" : ""}" title="${esc((ACT[t] || [])[1] || "")}">${esc((ACT[t] || [hum(t)])[0])}</button>`).join("")}</div>
      <div class="hint st-hint"></div></div>`;
}
function wireCaseForm(box) {
  const btns = [...box.querySelectorAll("button[data-to]")], note = box.querySelector(".note"), owner = box.querySelector(".owner"), hint = box.querySelector(".st-hint");
  const crewIds = new Set((S.q?.crews || []).map((k) => k.crew_id));
  const sync = () => {
    const hasNote = note.value.trim().length > 0, hasOwner = !!owner.value;
    btns.forEach((b) => { b.disabled = !hasNote || (["assigned", "escalated"].includes(b.dataset.to) && !hasOwner); });
    hint.textContent = !hasNote ? "Write a short note first. Every step is saved in the history."
      : !hasOwner ? "Choose a crew or team to assign or escalate."
      : crewIds.has(owner.value) && owner.value !== box.dataset.owner ? "Ready. Assigning sends this crew: it will show as busy until the case is fixed or closed."
      : "Ready: pick what has happened.";
  };
  note.oninput = sync; owner.onchange = sync; sync();
  box.querySelectorAll(".use-sug").forEach((a) => a.onclick = (e) => { e.preventDefault(); owner.value = a.dataset.crew; sync(); note.focus(); });
  btns.forEach((btn) => btn.onclick = () => {
    const to = btn.dataset.to;
    act(async () => {
      btns.forEach((b) => { b.disabled = true; });
      const r = await api(`/api/cases/${encodeURIComponent(box.dataset.case)}/transition`, { method: "POST", body: JSON.stringify({ to, note: note.value, owner: owner.value || undefined, sent_to: owner.value || undefined, actor: ACTOR, actor_role: "control_room_coordinator" }) });
      Object.keys(S.drafts).filter((k) => k.endsWith(":" + box.dataset.case)).forEach((k) => delete S.drafts[k]);
      note.value = ""; if (document.activeElement) document.activeElement.blur();
      return r;
    }, (r) => `Case ${box.dataset.case}: ${(ACT[to] || [hum(to)])[0].toLowerCase()}${r?.crew_id ? ` · ${r.crew_id} sent` : ""}`, btn).then(() => { if (S.openCase === box.dataset.case) renderCasePanel(); });
  });
}
function crewStrip() {
  const cs = S.q?.crews || [];
  const free = cs.filter((k) => k.state === "free"), work = cs.filter((k) => ["on_job", "full"].includes(k.state));
  $("crew-strip").innerHTML = cs.length ? `Crews: <b>${free.length} free</b>${free.length ? ` (${free.map((k) => esc(k.crew_name)).join(", ")})` : ""} · ${work.length} on a job · <a data-view-go="crews">see all crews</a>` : "";
}
async function createCase(btn) {
  const r = await act(() => api("/api/cases", { method: "POST", body: JSON.stringify({ dma_id: S.sel, actor: ACTOR }) }), (c) => c?.note ? "This area already has an open case" : "Case opened", btn);
  if (r?.case_id) openCase(r.case_id);
}
async function renderCase() {
  const d = S.detail;
  crewStrip();
  if (!d) return;
  if (typingInCase()) { S.pendingCase = true; return; }        // never wipe what someone is typing
  S.pendingCase = false;
  saveDrafts("case");
  const tok = ++S.caseToken;
  const cs = d.cases || [];
  let h = "";
  if (!cs.some((c) => c.status !== "closed")) h += `<div class="casebox"><b>No open case for this area</b><p class="muted">A case records who does the follow-up and every decision. Opening one does not send anyone.</p><button class="btn primary" id="open-case">Open a case</button></div>`;
  for (const c of cs) {
    const hoursLeft = c.sla_due_at && S.q ? (new Date(c.sla_due_at) - new Date(S.q.as_of)) / 3.6e6 : null;
    const closed = c.status === "closed";
    h += `<div class="casebox" data-case="${esc(c.case_id)}"><div class="row-between"><div><b>${esc(c.case_id)}</b> ${c.wo_id ? `<span class="muted">· work order ${esc(c.wo_id)}</span>` : ""}</div><button class="btn ghost" data-open-case="${esc(c.case_id)}">Case summary →</button></div>${stepper(c.status)}
      <div class="kv"><div>Who does it</div><div>${esc(ownerName(c.owner) || "nobody yet")}</div><div>Crew on site</div><div>${c.crew_id ? esc(c.crew_name || c.crew_id) : "none"}</div><div>Next step</div><div>${esc(c.next_step || "-")}</div>
      <div>Deadline</div><div>${c.sla_due_at && hoursLeft !== null ? `${esc(local(c.sla_due_at))} · ${closed ? "case closed" : hoursLeft < 0 ? `<span class="overdue">${Math.abs(hoursLeft).toFixed(0)} h overdue</span>` : `${hoursLeft.toFixed(0)} h left`}` : "none"}</div></div>
      ${closed ? `<p class="muted">Closed. Use “Reopen” in the case summary if it needs more work.</p>` : caseFormHtml(c, "case")}
      <details class="sec" data-sec="hist-${esc(c.case_id)}" ${S.closed.has("hist-" + c.case_id) || closed ? "" : "open"}><summary>History</summary><ol class="timeline" id="tl-${esc(c.case_id)}"><li class="muted">Loading…</li></ol></details></div>`;
  }
  $("case").innerHTML = h;
  $("case").querySelectorAll("details.sec").forEach((el) => el.addEventListener("toggle", () => { el.open ? S.closed.delete(el.dataset.sec) : S.closed.add(el.dataset.sec); }));
  const oc = $("open-case");
  if (oc) oc.onclick = () => createCase(oc);
  document.querySelectorAll("#case .form[data-case]").forEach(wireCaseForm);
  const audits = await Promise.all(cs.map((c) => api(`/api/cases/${encodeURIComponent(c.case_id)}/audit`).catch(() => [])));
  if (tok !== S.caseToken) return;
  cs.forEach((c, n) => { const tl = $(`tl-${c.case_id}`); if (tl) tl.innerHTML = timeline(audits[n]); });
}
function timeline(evs) {
  return (evs || []).slice().reverse().map((e) => {
    const p = e.payload || {};
    const crew = p.crew_id ? ` · crew ${esc(p.crew_id)} sent` : p.crew_released?.length ? ` · ${esc(p.crew_released.join(", "))} freed` : "";
    const what = { "case.created": "Case opened", "case.created_from_work_order": "Created from a work order", "case.correction": "Corrected", "work_order.updated": "Work order updated", "case.proposed": "Reopened" }[e.type] || (ACT[e.to_status] || [hum(String(e.type).replace(/^case\./, ""))])[0];
    return `<li><div class="when">${esc(local(e.created_at) || e.as_of)}</div><b>${esc(what)}</b>${e.to_status ? ` → ${esc(STEP[e.to_status] || hum(e.to_status))}` : ""} · ${esc(e.actor)}${p.owner ? ` · to ${esc(ownerName(p.owner))}` : ""}${crew}${p.note ? ` · “${esc(p.note)}”` : ""}${p.corrected ? ` · corrected ${esc(Object.keys(p.corrected).join(", "))}` : ""}</li>`;
  }).join("") || `<li class="muted">No history yet.</li>`;
}

/* ---------- case summary panel ---------- */
function openCase(id) {
  if (!id) return;
  S.openCase = id; $("casepanel").classList.remove("hidden");
  $("cp-body").innerHTML = `<div class="empty">Loading case ${esc(id)}…</div>`;
  renderCasePanel().then(() => $("cp-close").focus());
}
function closeCase() { S.openCase = null; S.caseData = null; $("casepanel").classList.add("hidden"); document.querySelectorAll("#cases-table tr.sel").forEach((r) => r.classList.remove("sel")); }
async function renderCasePanel() {
  const id = S.openCase; if (!id) return;
  if (typingIn("casepanel")) { S.pendingPanel = true; return; }
  S.pendingPanel = false;
  const tok = (S.panelToken = (S.panelToken || 0) + 1);
  let d;
  try { d = await api(`/api/cases/${encodeURIComponent(id)}`); }
  catch (e) { if (tok === S.panelToken) $("cp-body").innerHTML = `<div class="empty">Could not load the case: ${esc(e.message)}</div>`; return; }
  if (tok !== S.panelToken || S.openCase !== id) return;
  saveDrafts("casepanel");
  S.caseData = d;
  const c = d.case, a = d.area || {}, k = d.crew, wo = d.work_order;
  const [say, col] = a.verdict ? plain(a.verdict) : ["Not in the current ranking", "grey"];
  const left = d.hours_left, closed = c.status === "closed";
  const dl = !c.sla_due_at ? "No deadline" : left === null || left === undefined ? esc(local(c.sla_due_at)) : closed ? `${local(c.sla_due_at)} (case closed)` : left < 0 ? `<span class="overdue">${Math.abs(left).toFixed(0)} h overdue</span>` : `${left.toFixed(0)} h left`;
  const last = d.history.length ? d.history[d.history.length - 1] : null;
  $("cp-title").textContent = `Case ${c.case_id}`;
  $("cp-body").innerHTML = `
    <div class="muted">${esc(c.title || "")}${wo ? ` · from work order ${esc(wo.wo_id)}` : " · opened from the desk"}</div>
    <div class="headline ${col}" style="margin-top:6px">${esc(c.dma_name || c.dma_id)} <span class="muted" style="font-weight:400">${esc(c.dma_id)}</span></div>
    ${stepper(c.status)}
    <div class="cp-facts">
      <div><small>Step</small><b><span class="st ${esc(c.status)}">${esc(STEP[c.status] || hum(c.status))}</span></b></div>
      <div><small>Deadline</small><b>${dl}</b>${c.sla_due_at && !closed ? `<div class="muted">${esc(local(c.sla_due_at))}</div>` : ""}</div>
      <div><small>Who does it</small><b>${esc(ownerName(c.owner) || "Nobody yet")}</b></div>
      <div><small>Crew on site</small><b>${k ? esc(k.crew_name) : "None"}</b>${k ? `<div class="muted"><span class="st ${esc(k.state)}">${esc(k.state_label)}</span> · ${k.staff_on_duty} on duty${k.lead ? ` · lead ${esc(k.lead)}` : ""}</div>` : ""}</div>
      <div><small>Area right now</small><b class="${col}">${esc(say)}</b>${a.rank ? `<div class="muted">Rank ${a.rank} · priority ${a.priority} / 100</div>` : ""}</div>
      <div><small>Next step</small><b>${esc(c.next_step || (a.verdict ? actionText(a) : "-"))}</b></div>
      ${wo ? `<div><small>Work order</small><b>${esc(wo.wo_id)}</b><div class="muted">${esc(hum(wo.type))} · ${esc(hum(wo.status))}${wo.priority_hint ? ` · ${esc(wo.priority_hint)} priority` : ""}</div></div>` : ""}
      <div><small>Changes recorded</small><b>${d.history.length}</b>${last ? `<div class="muted">last: ${esc(local(last.created_at))} by ${esc(last.actor)}</div>` : ""}</div>
    </div>
    <div class="btnrow"><button class="btn" data-goto-area="${esc(c.dma_id)}">Show the area</button><button class="btn" data-goto-map="${esc(c.dma_id)}">Show on the map</button></div>
    <h3>Update this case</h3>
    ${caseFormHtml(c, "casepanel")}
    <h3>Crews on this case</h3>
    ${d.crew_history.length ? `<div class="tablewrap"><table><tr><th>Crew</th><th>Sent</th><th>Freed</th><th>Why freed</th></tr>${d.crew_history.map((x) => `<tr><td>${esc(x.crew_name || x.crew_id)}</td><td>${esc(local(x.assigned_at))}<div class="muted">by ${esc(x.assigned_by)}</div></td><td>${x.released_at ? esc(local(x.released_at)) : "<b>still on it</b>"}</td><td>${esc(hum(x.release_reason || ""))}</td></tr>`).join("")}</table></div>` : `<div class="muted">No crew has been sent yet.</div>`}
    <h3>Full history</h3>
    <ol class="timeline">${timeline(d.history)}</ol>`;
  document.querySelectorAll("#casepanel .form[data-case]").forEach(wireCaseForm);
  document.querySelectorAll("#cases-table tr").forEach((r) => r.classList.toggle("sel", r.dataset.case === id));
}



/* ---------- charts: shared helpers ---------- */
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function dayLab(ts) { const d = new Date(String(ts).length <= 10 ? ts + "T00:00:00Z" : ts); return isNaN(d) ? String(ts) : `${d.getUTCDate()} ${MON[d.getUTCMonth()]}`; }
const reduceMotion = () => !!(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
function wOf(el) { return Math.max(220, Math.floor(el.clientWidth || el.getBoundingClientRect().width || 300)); }
/* Overview map: street map when Leaflet loads, the drawn SVG map otherwise. The map object is kept between refreshes. */
async function drawOverviewMap() {
  const m = S.mapData, box = $("ov-map");
  if (!m) { if (!S.omap) box.innerHTML = `<div class="chart-empty">Map loading…</div>`; return; }
  if (!(await initLeaflet())) {
    draw("ov-map", (w) => `<div class="mini-map">${svgMap(m, { W: w, H: 300, sel: S.sel, byPriority: true, reports: true })}</div>`);
    return;
  }
  if (!box.offsetParent) return;                 // hidden: drawn when its section is shown
  const at = (d) => [d.centroid_lat, d.centroid_lon];
  const fit = () => { S.omap.invalidateSize(); S.omap.fitBounds(m.dmas.map(at), { padding: [34, 34] }); };
  if (!S.omap) {
    box.innerHTML = '<div class="mini-map"><div id="ov-lmap" style="height:100%"></div></div>';
    // one finger scrolls the page on phones; two fingers zoom and move the map
    S.omap = L.map("ov-lmap", { scrollWheelZoom: false, dragging: !L.Browser.mobile, zoomSnap: 0.25 });
    S.omap.attributionControl.setPrefix(false);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 18, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>' }).addTo(S.omap);
    S.olayer = L.layerGroup().addTo(S.omap);
    fit();
    new ResizeObserver(() => { if (box.clientWidth && box.clientWidth !== S.omapW) { S.omapW = box.clientWidth; fit(); } }).observe(box);
  }
  S.olayer.clearLayers();
  for (const d of m.dmas) if (d.polygon) L.polygon(d.polygon.map((p) => [p[1], p[0]]), { color: COL[plain(d.verdict)[1]] || COL.grey, weight: 2, fillOpacity: 0.15, interactive: false }).addTo(S.olayer);
  for (const r of m.reports) L.circleMarker([r.lat, r.lon], { radius: 3, color: cssv("--c3"), weight: 1, fillOpacity: 0.7, interactive: false }).addTo(S.olayer);
  for (const d of [...m.dmas].sort((a, b) => (a.priority || 0) - (b.priority || 0))) {
    // label goes left when another area sits close by on the right, so names never overlap
    const crowded = m.dmas.some((o) => o !== d && o.centroid_lon > d.centroid_lon && o.centroid_lon - d.centroid_lon < 0.03 && Math.abs(o.centroid_lat - d.centroid_lat) < 0.02);
    const r = 6 + (d.priority || 0) / 8;
    L.circleMarker(at(d), { radius: r, color: S.sel === d.dma_id ? cssv("--ink") : "#fff", weight: S.sel === d.dma_id ? 3 : 2, fillColor: COL[plain(d.verdict)[1]] || COL.grey, fillOpacity: 0.95 })
      .bindTooltip(`#${d.rank ?? "-"} ${esc(d.dma_id.slice(4))}`, { permanent: true, direction: crowded ? "left" : "right", offset: [crowded ? -r : r, 0], className: "ltip" })
      .on("click", () => { setView("desk"); select(d.dma_id); }).addTo(S.olayer);
  }
}

function draw(id, fn) {                       // render a chart into #id at its current width; animate only the first time
  const el = typeof id === "string" ? $(id) : id;
  if (!el || !el.offsetParent) return;          // hidden: drawn when its section is shown
  const first = !el.dataset.drawn && !S.noAnim && !reduceMotion();
  try { el.innerHTML = fn(wOf(el), first); } catch (e) { el.innerHTML = `<div class="chart-empty">Chart unavailable: ${esc(e.message)}</div>`; }
  el.dataset.drawn = "1";
}
function countTo(el, val, f) {
  const prev = parseFloat(el.dataset.v); el.dataset.v = val;
  if (isNaN(prev) || prev === val || reduceMotion()) { el.textContent = f(val); return; }
  const t0 = performance.now(), dur = 650;
  const step = (t) => { const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3); el.textContent = f(prev + (val - prev) * e); if (k < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
}
const F0 = (x) => Charts.fmt(Math.round(x)), F1 = (x) => Charts.fmt(x, 1);
const SVGI = {
  alert: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/></svg>',
  drop: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2.5s6.5 7.2 6.5 11.8a6.5 6.5 0 0 1-13 0C5.5 9.7 12 2.5 12 2.5z"/></svg>',
  gauge: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 18a8 8 0 1 1 16 0"/><path d="M12 18l4-6"/></svg>',
  case: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 3v3h6V3M9 11h6M9 15h4"/></svg>',
  clock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
  crew: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="8" r="3.2"/><path d="M3 20c.6-3.4 3.1-5.5 6-5.5s5.4 2.1 6 5.5"/><circle cx="17.5" cy="9" r="2.4"/><path d="M16 14.7c2.4.1 4.3 1.9 4.9 4.8"/></svg>',
  chat: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a8 8 0 0 1-11.6 7.1L3 21l1.9-6.4A8 8 0 1 1 21 12z"/></svg>',
  pin: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/></svg>',
  db: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><ellipse cx="12" cy="5.5" rx="8" ry="3"/><path d="M4 5.5v13c0 1.7 3.6 3 8 3s8-1.3 8-3v-13M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/></svg>',
  cpu: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/></svg>',
};

/* ---------- analytics (one document from the database feeds every chart) ---------- */
async function loadAnalytics() {
  try { S.an = await api(`/api/analytics?days=${S.days}`); S.anErr = null; }
  catch (e) { S.anErr = e.message; }                      // keep the last good numbers; the banner already explains why
  try { S.mapData = await api("/api/map"); } catch { /* keep last */ }
}

/* ---------- overview (level 1) ---------- */
function lossRange(items) {
  let lo = 0, hi = 0, n = 0;
  for (const it of items) { const r = it.loss_proxy_kl_day?.range; if (r && plain(it.verdict)[1] === "red") { lo += r[0]; hi += r[1]; n++; } }
  return { lo, hi, n };
}
function renderOverview() {
  const q = S.q, an = S.an;
  if (!q) return;
  const items = q.items || [], cc = q.case_counts || {}, cs = q.crew_summary || {};
  const att = items.filter(needsAttention), red = items.filter((i) => plain(i.verdict)[1] === "red"), top = items[0];
  const net = an?.network, last = net?.latest, loss = lossRange(items);
  const comp = an?.complaints;
  // KPI strip
  const K = [
    { k: "att", ic: "alert", v: att.length, f: F0, lab: `areas need attention (of ${items.length})`, cls: att.length ? "warn" : "", act: "attention" },
    { k: "red", ic: "drop", v: red.length, f: F0, lab: "likely leaks", cls: red.length ? "alarm" : "", act: red[0] ? `desk:${red[0].dma_id}` : "desk" },
    { k: "gap", ic: "gauge", v: last?.gap_pct ?? NaN, f: (x) => `${F1(x)}%`, lab: `unbilled today (normal ${net?.typical_gap_pct ?? "–"}%)`, cls: last && net?.typical_gap_pct && last.gap_pct > 2 * net.typical_gap_pct ? "warn" : "", act: "balance" },
    { k: "open", ic: "case", v: cc.open ?? NaN, f: F0, lab: cc.needs_owner ? `open cases · ${cc.needs_owner} without owner` : "open cases", cls: "", act: "cases:open" },
    { k: "over", ic: "clock", v: cc.overdue ?? NaN, f: F0, lab: "overdue cases", cls: cc.overdue ? "alarm" : "", act: "cases:overdue" },
    { k: "crew", ic: "crew", v: cs.free ?? NaN, f: F0, lab: `crews free (of ${cs.total ?? "–"})`, cls: cs.total && !cs.free ? "warn" : "", act: "crews" },
    { k: "comp", ic: "chat", v: comp?.last_24h ?? NaN, f: F0, lab: "complaints, last 24 h", cls: "", act: "complaints" },
  ];
  const kc = ["--c1", "--c3", "--c2", "--c5", "--c7", "--c4", "--c6"];
  $("ov-kpis").innerHTML = K.map((x, i) => `<button class="kpi ${x.cls}" style="--k:var(${kc[i]})" data-act="${x.act}" title="${esc(x.lab)}"><span class="ic">${SVGI[x.ic]}</span><span class="kv2"><b data-k="${x.k}">${isNaN(x.v) ? "–" : x.f(x.v)}</b><span>${esc(x.lab)}</span></span></button>`).join("");
  K.forEach((x) => { const el = $("ov-kpis").querySelector(`[data-k="${x.k}"]`); if (el && !isNaN(x.v)) { el.dataset.v = S.kpiPrev?.[x.k] ?? ""; countTo(el, x.v, x.f); } });
  S.kpiPrev = Object.fromEntries(K.map((x) => [x.k, x.v]));
  // hero 1: most urgent area
  const ts = top && an?.areas?.[top.dma_id]?.night;
  $("ov-hero-top").dataset.act = top ? `desk:${top.dma_id}` : "desk";
  $("ov-hero-top").innerHTML = top ? `<div><small>Most urgent area · rank 1 of ${items.length}</small><div class="big">${F1(top.priority)}<em>/ 100</em></div><div class="meta"><b>${esc(top.dma_name || top.dma_id)}</b> · ${esc(plain(top.verdict)[0])}</div></div>
    <div class="hero-row"><div class="meta">${esc(actionText(top))}</div>${ts ? Charts.spark(ts, { w: 120, h: 40, color: "#fff" }) : ""}</div>` : `<small>Most urgent area</small><div class="big">–</div>`;
  // hero 2: estimated loss
  const gapSeries = (net?.days || []).map((d) => d.gap);
  $("ov-hero-loss").innerHTML = `<div><small>Extra water lost · estimate</small><div class="big">${loss.n ? `${F0(loss.lo)}–${F0(loss.hi)}` : "0"}<em>kL / day</em></div>
    <div class="meta">${loss.n ? `From ${loss.n} area${loss.n === 1 ? "" : "s"} with a likely leak · about ${F0(loss.lo * 30)}–${F0(loss.hi * 30)} kL a month if nothing is done` : "No area shows a likely leak right now"}</div></div>
    <div class="hero-row"><div class="meta">Network gap today: <b>${last ? F0(last.gap) : "–"} kL</b> (${last ? F1(last.gap_pct) : "–"}%)</div>${Charts.spark(gapSeries, { w: 120, h: 40, color: "#fff" })}</div>`;
  // gauge
  draw("ov-gauge", (w, anim) => last ? Charts.gauge({ size: Math.min(260, w), value: last.gap_pct, min: 0, max: Math.max(10, Math.ceil(Math.max(last.gap_pct, net.typical_gap_pct || 0) * 1.6 / 5) * 5), marker: net.typical_gap_pct, markerLabel: `Normal (28-day average): ${net.typical_gap_pct}%`, text: `${F1(last.gap_pct)}%`, sub: `normal ${net.typical_gap_pct}% · ${dayLab(last.day)}`, minLabel: "0%", maxLabel: "", anim, c1: last.gap_pct > 2 * (net.typical_gap_pct || 99) ? "--amber" : "--c2", c2: last.gap_pct > 2 * (net.typical_gap_pct || 99) ? "--red" : "--c1", label: "Unbilled water today" })
    + `<div class="gauge-note">${last.gap_pct > 2 * (net.typical_gap_pct || 99) ? `<b class="overdue">More than double the normal level.</b> ` : ""}${F0(last.inflow)} kL went in, ${F0(last.billed)} kL were billed.</div>` : `<div class="chart-empty">No readings yet.</div>`);
  // water balance (3 modes)
  const days = net?.days || [];
  const mode = S.balMode || "balance";
  $("ov-balance-tag").textContent = `${days.length} days`;
  draw("ov-balance", (w, anim) => {
    const seg = `<div class="seg small" role="group" aria-label="What to show" style="margin-bottom:6px">${[["balance", "Water in vs billed"], ["gap", "Unbilled %"], ["night", "Night use"]].map(([k, l]) => `<button data-bal="${k}" class="${mode === k ? "sel" : ""}" aria-pressed="${mode === k}">${l}</button>`).join("")}</div>`;
    const labels = days.map((d) => dayLab(d.day));
    const common = { w, h: 250, labels, anim, highlightLast: true, tipTitle: (i) => dayLab(days[i].day) + " 2025" };
    const ch = mode === "gap" ? Charts.area({ ...common, series: [{ name: "Unbilled", values: days.map((d) => d.gap_pct), color: "--c3", fmt: (x) => `${F1(x)}%` }], yfmt: (x) => `${F1(x)}%`, refLine: net.typical_gap_pct, refLabel: `normal ${net.typical_gap_pct}%`, zero: true, label: "Unbilled water percent per day" })
      : mode === "night" ? Charts.area({ ...common, series: [{ name: "Night use, all areas (kL/h)", values: days.map((d) => d.night), color: "--c1", fmt: F1 }], yfmt: F0, refLine: net.typical_night, refLabel: `normal ${net.typical_night}`, label: "Night-time use per day, all areas" })
      : Charts.area({ ...common, series: [{ name: "Water in (kL)", values: days.map((d) => d.inflow), color: "--c5", fmt: F0 }, { name: "Water billed (kL)", values: days.map((d) => d.billed), color: "--c4", fmt: F0, fillOpacity: 0.18 }], yfmt: F0, label: "Water into the network and water billed per day" });
    return seg + ch + Charts.legend(mode === "balance" ? [{ label: "Water in", value: last?.inflow, color: "--c5" }, { label: "Water billed", value: last?.billed, color: "--c4" }, { label: "Not billed", value: last?.gap, color: "--c3" }] : [], { cls: "row", pct: false });
  });
  $("ov-balance-src").textContent = "From: metric (daily readings, all 8 areas). Latest day shown last.";
  // risk map
  drawOverviewMap();
  $("ov-map-src").innerHTML = `<span class="dot red"></span>likely leak <span class="dot amber"></span>check first <span class="dot blue"></span>billing issue <span class="dot grey"></span>normal <span class="dot purple small"></span>complaint`;
  // priority bars
  draw("ov-prio", (w, anim) => Charts.bars({ w, h: 250, anim, data: items.map((it) => ({ label: it.dma_name || it.dma_id, short: it.dma_id.slice(4), value: it.priority, color: vcol(it.verdict), color2: vcol(it.verdict) === "--c8" ? "--c8" : vcol(it.verdict), act: `desk:${it.dma_id}`, sel: it.dma_id === S.sel, tip: `#${it.rank} ${it.dma_name || it.dma_id}\nPriority ${it.priority} / 100\n${plain(it.verdict)[0]}` })), vfmt: F0, minMax: 100, label: "Priority by area" }));
  $("ov-prio-src").textContent = `Run ${String(q.run_id).slice(4, 18)} · ${q.intelligence_status === "intel" ? "intelligence service" : "backup ranking"}`;
  // cases donut
  const bs = cc.by_status || {};
  const CS = [["proposed", "New", "--c7"], ["assigned", "Assigned", "--c5"], ["acknowledged", "Seen", "--c2"], ["in_progress", "Working", "--c3"], ["escalated", "Escalated", "--red"], ["resolved", "Fixed", "--c4"], ["closed", "Closed", "--c8"]];
  const cdata = CS.map(([k, l, c]) => ({ label: l, value: bs[k] || 0, color: c, act: `cases:${k}` })).filter((d) => d.value);
  draw("ov-cases", (w, anim) => `<div class="donut-wrap">${Charts.donut({ size: Math.min(190, w), data: cdata, center: { value: cc.all ?? 0, label: `cases · ${cc.open ?? 0} open` }, anim, label: "Cases by step" })}${Charts.legend(cdata)}</div>`);
  $("ov-cases-src").textContent = "From: case_projection (rebuilt from the case event log)";
  // insights
  $("ov-insights").innerHTML = `<div class="insights">${insights().map((x) => `<div class="insight ${x.c || ""}"><span class="ii">${x.i}</span><div><span class="lvl">${x.l}</span>${x.t}</div></div>`).join("")}</div>`;
  // factors
  const fitems = items.slice(0, Math.max(6, att.length));
  draw("ov-factors", (w, anim) => Charts.hbars({ w, anim, keys: Object.keys(FACTOR).map((k) => ({ key: k, name: FACTOR[k][0], color: `--${k}` })), max: 100,
    data: fitems.map((it) => ({ label: it.dma_name || it.dma_id, parts: it.contributions || {}, value: F1(it.priority), act: `desk:${it.dma_id}`, sel: it.dma_id === S.sel })), label: "Priority factors" })
    + Charts.legend(Object.keys(FACTOR).map((k) => ({ label: FACTOR[k][0], value: Math.round(fitems.reduce((a, it) => a + (it.contributions?.[k] || 0), 0)), color: `--${k}` })), { cls: "row", pct: false }));
  // runs
  const runs = an?.runs?.runs || [], topIds = items.slice(0, 5).map((i) => i.dma_id), rc = ["--c1", "--c2", "--c3", "--c4", "--c5"];
  draw("ov-runs", (w, anim) => runs.length ? Charts.area({ w, h: 230, anim, straight: true, labels: runs.map((r) => clock(r.created_at).slice(0, 5)), tipTitle: (i) => `${clock(runs[i].created_at)} · ${runs[i].trigger}${runs[i].intelligence_status !== "intel" ? " · backup ranking" : ""}`,
    series: topIds.map((id, k) => ({ name: id.slice(4), values: runs.map((r) => r.priority[id] ?? null), color: rc[k], fill: false, fmt: F1 })), yfmt: F0, label: "Priority over recent ranking runs" })
    + Charts.legend(topIds.map((id, k) => ({ label: items.find((i) => i.dma_id === id)?.dma_name || id, value: items.find((i) => i.dma_id === id)?.priority, color: rc[k], act: `desk:${id}` })), { cls: "row", pct: false }) : `<div class="chart-empty">No runs yet.</div>`);
  $("ov-runs-src").textContent = an?.runs ? `${an.runs.total} runs in total · last ${runs.length} shown · ${an.runs.intel_share ?? "–"}% by the intelligence service · avg ${an.runs.avg_latency_ms} ms` : "";
  // complaints
  const chs = comp?.channels || [], cch = ["--c1", "--c2", "--c3", "--c4", "--c5"];
  draw("ov-complaints", (w, anim) => comp ? Charts.bars({ w, h: 220, anim, keys: chs.map((c, k) => ({ key: c, name: hum(c), color: cch[k % 5] })), data: comp.days.map((d) => ({ label: dayLab(d.day), short: d.day.slice(8), parts: d.by, tip: `${dayLab(d.day)}: ${d.total} complaint${d.total === 1 ? "" : "s"}\n` + chs.map((c) => `${hum(c)}: ${d.by[c]}`).join("\n") })), vfmt: F0, minMax: 4, label: "Complaints per day" })
    + Charts.legend(chs.map((c, k) => ({ label: hum(c), value: comp.days.reduce((a, d) => a + d.by[c], 0), color: cch[k % 5] })), { cls: "row", pct: false }) : `<div class="chart-empty">Loading…</div>`);
  // crews donut
  const st = cs.states || {}, CR = [["free", "Free", "--green"], ["on_job", "On a job", "--c5"], ["full", "At job limit", "--c3"], ["busy", "Busy elsewhere", "--amber"], ["no_staff", "Nobody on duty", "--red"], ["off_shift", "Off shift", "--c8"]];
  const crd = CR.map(([k, l, c]) => ({ label: l, value: st[k] || 0, color: c, act: "crews" })).filter((d) => d.value);
  draw("ov-crews", (w, anim) => `<div class="donut-wrap">${Charts.donut({ size: Math.min(170, w), data: crd, center: { value: `${cs.free ?? 0}/${cs.total ?? 0}`, label: "crews free" }, anim, label: "Crews right now" })}${Charts.legend(crd)}</div>`);
  $("ov-crews-src").textContent = cs.total !== undefined ? `${cs.staff_on_duty} of ${cs.staff_total} staff on duty · ${cs.active_jobs} active job${cs.active_jobs === 1 ? "" : "s"}` : "";
  // operator activity
  drawActivity("ov-activity", ["click", "event", "write"]);
  $("ov-activity-src").textContent = an?.activity ? `All time: ${Object.entries(an.activity.totals).map(([k, n]) => `${n} ${KIND_LABEL[k]?.toLowerCase() || k}`).join(" · ")}` : "";
  // bottom stats
  const di = an?.data_in || {}, inc = items.reduce((a, it) => a + (it.report_summary?.distinct_incidents || 0), 0), raw = items.reduce((a, it) => a + (it.report_summary?.raw_submissions || 0), 0);
  const ST = [
    { ic: "chat", k: "--c1", lab: "Complaints → separate incidents", v: `${raw} → ${inc}`, em: raw ? `(${Math.round(100 * (1 - inc / raw))}% merged)` : "" },
    { ic: "db", k: "--c2", lab: "Rows received · rejected", v: F0(di.accepted || 0), em: `· ${F0(di.rejected || 0)} rejected in ${di.files || 0} files` },
    { ic: "cpu", k: "--c4", lab: "Ranking runs", v: F0(an?.runs?.total || 0), em: `· avg ${an?.runs?.avg_latency_ms ?? "–"} ms` },
    { ic: "crew", k: "--c7", lab: "Staff on duty", v: `${cs.staff_on_duty ?? "–"}`, em: `of ${cs.staff_total ?? "–"}` },
  ];
  $("ov-stats").innerHTML = ST.map((x) => `<div class="stat glass" style="--k:var(${x.k})"><span class="ic">${SVGI[x.ic]}</span><div><small>${esc(x.lab)}</small><b>${esc(x.v)}</b><em>${esc(x.em)}</em></div></div>`).join("");
}
function drawActivity(id, kinds) {
  const a = S.an?.activity; if (!a) return;
  const K = { click: ["Clicks", "--c3"], event: ["Changes", "--c4"], write: ["Saves", "--c7"], read: ["Reads", "--c5"] };
  draw(id, (w, anim) => Charts.bars({ w, h: 200, anim, maxBar: 14, valueLabels: false, keys: kinds.map((k) => ({ key: k, name: K[k][0], color: K[k][1] })),
    data: a.minutes.map((m, i) => ({ label: clock(m.minute).slice(0, 5), short: i % 5 === 0 || i === a.minutes.length - 1 ? clock(m.minute).slice(0, 5) : "", parts: m.by, tip: `${clock(m.minute).slice(0, 5)}\n` + kinds.map((k) => `${K[k][0]}: ${m.by[k]}`).join("\n") })), vfmt: F0, minMax: 4, label: "Activity per minute" })
    + Charts.legend(kinds.map((k) => ({ label: K[k][0], value: a.minutes.reduce((s2, m) => s2 + m.by[k], 0), color: K[k][1] })), { cls: "row", pct: false }));
}
function insights() {
  const q = S.q, an = S.an, items = q.items || [], out = [];
  const att = items.filter(needsAttention), top = items[0], cc = q.case_counts || {}, cs = q.crew_summary || {};
  const link = (id, t) => `<a data-act="desk:${esc(id)}">${esc(t)}</a>`;
  if (q.read_only) out.push({ c: "red", i: "!", l: "Data health", t: "The database is offline. Everything shown is the last good snapshot and nothing can be saved." });
  else if (q.fallback_used) out.push({ c: "red", i: "!", l: "Data health", t: "The intelligence service is offline, so a simple backup ranking is shown. Check every area by hand." });
  if (top && needsAttention(top)) out.push({ c: plain(top.verdict)[1] === "red" ? "red" : "amber", i: "1", l: "What is happening", t: `${att.length} of ${items.length} areas need attention. Most urgent: ${link(top.dma_id, top.dma_name || top.dma_id)} (priority ${top.priority}): ${esc(plain(top.verdict)[0].toLowerCase())}.` });
  else out.push({ c: "green", i: "✓", l: "What is happening", t: "Nothing unusual in any area right now." });
  // biggest night-use rise
  let best = null;
  for (const it of items) { const n = an?.areas?.[it.dma_id]?.night; if (!n || n.length < 5) continue; const prev = n.slice(0, -2), base = prev.slice().sort((a, b) => a - b)[Math.floor(prev.length / 2)], rise = base ? (n[n.length - 1] / base - 1) * 100 : 0; if (!best || rise > best.rise) best = { it, rise }; }
  if (best && best.rise > 15) out.push({ c: "amber", i: "↑", l: "What it means", t: `Night-time use in ${link(best.it.dma_id, best.it.dma_name || best.it.dma_id)} is ${Math.round(best.rise)}% above its usual level. Use at night should be low, so a rise like this is the classic sign of a hidden leak.` });
  const last = an?.network?.latest;
  if (last && an.network.typical_gap_pct) out.push({ c: last.gap_pct > 2 * an.network.typical_gap_pct ? "amber" : "", i: "%", l: "Whole network", t: `${F1(last.gap_pct)}% of the water put in on ${dayLab(last.day)} was not billed, against a normal ${an.network.typical_gap_pct}%.` });
  const waiting = items.filter((i) => i.crew?.status === "queued").length;
  out.push({ c: cs.free ? "" : "amber", i: "→", l: "What comes next", t: `${cs.free ?? 0} of ${cs.total ?? 0} crews are free${waiting ? `; ${waiting} area${waiting === 1 ? " is" : "s are"} waiting for a suitable crew` : ""}.${cc.needs_owner ? ` ${cc.needs_owner} open case${cc.needs_owner === 1 ? " has" : "s have"} no owner yet (<a data-act="cases:needs_owner">see them</a>).` : ""}${cc.overdue ? ` <b class="overdue">${cc.overdue} overdue.</b>` : ""}` });
  return out.slice(0, 5);
}

/* ---------- small charts inside the other sections ---------- */
function renderCaseCharts() {
  const cc = S.q?.case_counts || {}, bs = cc.by_status || {}, an = S.an?.cases;
  const CS = [["proposed", "New", "--c7"], ["assigned", "Assigned", "--c5"], ["acknowledged", "Seen", "--c2"], ["in_progress", "Working", "--c3"], ["escalated", "Escalated", "--red"], ["resolved", "Fixed", "--c4"]];
  const d = CS.map(([k, l, c]) => ({ label: l, value: bs[k] || 0, color: c, act: `cases:${k}` })).filter((x) => x.value);
  draw("cases-donut", (w, anim) => `<div class="donut-wrap">${Charts.donut({ size: Math.min(150, w), thick: 16, data: d, center: { value: cc.open ?? 0, label: "open" }, anim, label: "Open cases by step" })}${Charts.legend(d)}</div>`);
  if (an) {
    const b = an.deadlines;
    draw("cases-deadlines", (w, anim) => Charts.bars({ w, h: 170, anim, data: [["overdue", "Overdue", "--red"], ["under_24h", "< 24 h", "--amber"], ["h24_72", "1–3 days", "--c5"], ["over_72h", "> 3 days", "--c4"], ["no_deadline", "None", "--c8"]].map(([k, l, c]) => ({ label: l, value: b[k], color: c, act: k === "overdue" ? "cases:overdue" : undefined })), vfmt: F0, minMax: 2, label: "Open cases by deadline" }));
    draw("cases-who", (w, anim) => { const x = [{ label: "Field crew", value: an.who.crew, color: "--c5", act: "cases:with_crew" }, { label: "Team or person", value: an.who.team, color: "--c3" }, { label: "Nobody yet", value: an.who.nobody, color: "--amber", act: "cases:needs_owner" }].filter((y) => y.value);
      return `<div class="donut-wrap">${Charts.donut({ size: Math.min(150, w), thick: 16, data: x, center: { value: x.reduce((a, y) => a + y.value, 0), label: "open" }, anim, label: "Who is doing the cases" })}${Charts.legend(x)}</div>`; });
  }
}
function renderCrewCharts(d) {
  draw("crew-load", (w, anim) => Charts.hbars({ w, anim, keys: [{ key: "jobs", name: "Jobs", color: "--c5" }, { key: "free", name: "Free slots", color: "--soft" }],
    data: d.crews.map((k) => ({ label: k.crew_name, parts: { jobs: k.job_count, free: k.assignable ? k.capacity - k.job_count : 0 }, value: `${k.job_count}/${k.capacity} · ${k.state_label.toLowerCase()}`, act: k.jobs[0] ? `case:${k.jobs[0].case_id}` : undefined, tip: `${k.crew_name}\n${k.state_label}\n${k.job_count} of ${k.capacity} jobs\n${k.staff_on_duty} of ${k.staff_total} staff on duty` })), max: Math.max(...d.crews.map((k) => k.capacity)), labelW: w < 420 ? Math.min(172, w * .56) : Math.min(190, w * .38), label: "Crew load" }));
  const duty = {}; d.crews.forEach((k) => k.members.forEach((m) => { duty[m.duty_status] = (duty[m.duty_status] || 0) + 1; }));
  const dd = [["on_duty", "--green"], ["off_duty", "--c8"], ["on_leave", "--amber"], ["sick", "--c6"]].map(([k, c]) => ({ label: MEMBER_ST[k], value: duty[k] || 0, color: c })).filter((x) => x.value);
  draw("crew-duty", (w, anim) => `<div class="donut-wrap">${Charts.donut({ size: Math.min(150, w), thick: 16, data: dd, center: { value: duty.on_duty || 0, label: "on duty" }, anim, label: "Staff duty status" })}${Charts.legend(dd)}</div>`);
}


/* ---------- data history (every stored row, real and generated) ---------- */
const DCOLS = {
  metrics: [["observed_at", "Day", (v) => esc(String(v).slice(0, 10))], ["dma_id", "Area"], ["inflow_kl", "Water in (kL)", "n"], ["metered_consumption_kl", "Billed (kL)", "n"],
    ["_gap", "Not billed (kL)", "n"], ["night_flow_kl_h", "Night use (kL/h)", "n"], ["flags_json", "Flags", (v) => { try { return esc(JSON.parse(v || "[]").join(", ")); } catch { return esc(v); } }], ["ground_truth_tag", "Test label"]],
  reports: [["ts", "Time", (v) => esc(local(v))], ["report_id", "Report"], ["dma_id_hint", "Area"], ["channel", "Channel", (v) => esc(hum(v))], ["language", "Lang"], ["text", "Text", null, "txt"], ["landmark", "Landmark"], ["duplicate_of", "Duplicate of"]],
  pressure: [["ts_start", "Start", (v) => esc(local(v))], ["ts_end", "End", (v) => esc(local(v))], ["event_id", "Event"], ["dma_id", "Area"], ["severity", "Severity"], ["pressure_kpa", "kPa", "n"], ["sensor_id", "Sensor"], ["feed_status", "Feed"]],
};
async function renderDataView() {
  const sel = $("data-dma");
  if (sel.options.length <= 1 && S.q) sel.innerHTML = `<option value="">All areas</option>` + S.q.items.slice().sort((a, b) => a.dma_id.localeCompare(b.dma_id)).map((i) => `<option value="${esc(i.dma_id)}">${esc(i.dma_id)} · ${esc(i.dma_name || "")}</option>`).join("");
  sel.value = S.ddma;
  document.querySelectorAll("[data-dk]").forEach((b) => b.classList.toggle("sel", b.dataset.dk === S.dk));
  document.querySelectorAll("[data-ds]").forEach((b) => { const on = b.dataset.ds === S.dsrc; b.classList.toggle("sel", on); b.setAttribute("aria-pressed", on); });
  const qs = `dma=${encodeURIComponent(S.ddma)}&source=${S.dsrc}&q=${encodeURIComponent(S.dq.trim())}`;
  $("data-csv").href = `/api/data/${S.dk}?format=csv&${qs}`;
  const tok = (S.dataToken = (S.dataToken || 0) + 1);
  let d;
  try { d = await api(`/api/data/${S.dk}?${qs}`); } catch (e) { $("data-table").innerHTML = `<div class="empty">Could not load the data: ${esc(e.message)}</div>`; return; }
  if (tok !== S.dataToken) return;
  const isGen = (r) => String(r.record_source || "").startsWith("generated");
  const gen = d.rows.filter(isGen).length;
  const span = d.first && d.last ? Math.round((new Date(d.last) - new Date(d.first)) / 864e5) + 1 : 0;
  $("nb-data").textContent = "";
  $("data-kpis").innerHTML = [
    ["db", "--c1", d.total, `rows stored in total`], ["drop", "--green", d.real, "real rows (organisers' files)"], ["cpu", "--c3", d.generated, "generated rows (labelled)"],
    ["clock", "--c5", span, `days covered: ${local(d.first).slice(0, 10)} → ${local(d.last).slice(0, 10)}`], ["case", "--c2", d.shown, `rows shown (${gen} generated)`],
  ].map(([ic, k, v, l]) => `<div class="kpi" style="--k:var(${k})"><span class="ic">${SVGI[ic]}</span><span class="kv2"><b>${Charts.fmt(v)}</b><span>${esc(l)}</span></span></div>`).join("");
  const byDay = {};
  for (const r of d.rows) { const day = String(r.observed_at || r.ts || r.ts_start).slice(0, 10); (byDay[day] ||= { real: 0, generated: 0 })[isGen(r) ? "generated" : "real"]++; }
  const days = Object.keys(byDay).sort();
  draw("data-chart", (w, anim) => days.length ? Charts.bars({ w, h: 190, anim, maxBar: 16, valueLabels: false, keys: [{ key: "generated", name: "Generated", color: "--c3" }, { key: "real", name: "Real", color: "--green" }],
    data: days.map((x, i) => ({ label: dayLab(x), short: i % Math.max(1, Math.ceil(days.length / 10)) === 0 || i === days.length - 1 ? dayLab(x) : "", parts: byDay[x], tip: `${dayLab(x)} ${x.slice(0, 4)}\nGenerated: ${byDay[x].generated}\nReal: ${byDay[x].real}` })), vfmt: F0, label: "Rows per day" })
    + Charts.legend([{ label: "Generated history", value: gen, color: "--c3" }, { label: "Real (organisers)", value: d.rows.length - gen, color: "--green" }], { cls: "row", pct: false }) : `<div class="chart-empty">No rows match.</div>`);
  const cols = DCOLS[S.dk];
  const cell = (r, [k, , f, cls]) => { let v = k === "_gap" ? Math.round((r.inflow_kl - r.metered_consumption_kl) * 10) / 10 : r[k];
    const html = typeof f === "function" ? f(v) : f === "n" ? (v === null || v === undefined ? "–" : Charts.fmt(v, 1)) : esc(v ?? "");
    return `<td class="${f === "n" ? "num" : cls || ""}">${html}</td>`; };
  const MAX = 600;
  $("data-table").innerHTML = d.rows.length ? `<table><thead><tr>${cols.map((c) => `<th>${c[1]}</th>`).join("")}<th>Source</th><th>File / batch</th></tr></thead><tbody>${d.rows.slice(0, MAX).map((r) => `<tr>${cols.map((c) => cell(r, c)).join("")}<td><span class="src-tag ${isGen(r) ? "gen" : "real"}">${isGen(r) ? "Generated" : "Real"}</span></td><td class="muted">${esc(String(r.batch_id || "").slice(0, 18))}</td></tr>`).join("")}</tbody></table>${d.rows.length > MAX ? `<div class="empty">Showing the newest ${MAX} of ${d.rows.length}. Download the CSV for all of them.</div>` : ""}`
    : `<div class="empty">No rows match.</div>`;
}

/* ---------- theme ---------- */
function applyTheme(t, save) {
  document.documentElement.setAttribute("data-theme", t);
  $("btn-theme").setAttribute("aria-pressed", t === "dark");
  $("btn-theme").querySelector(".tl").textContent = t === "dark" ? "Dark mode on" : "Dark mode";
  if (save) store.set("nrw_theme", t);
  S.noAnim = true;                                   // recolour without replaying animations
  refreshView(true); if (S.view === "desk") { renderTab(); if (S.dtab === "map") renderMap(); }
  S.noAnim = false;
}

/* ---------- sections: overview, desk, cases, crews, activity log ---------- */
const VIEWS = ["overview", "desk", "data", "cases", "crews", "log"];
const VIEW_TITLE = {
  overview: ["Network overview", "The whole network at a glance: what is happening, what it means, what comes next."],
  data: ["Data history", "Every stored reading, complaint and pressure event, real and generated, with its label."],
  desk: ["Priority desk", "Pick an area, read the summary, decide. People decide; nothing is dispatched automatically."],
  cases: ["Cases", "Every follow-up case, who does it and how close it is to its deadline."],
  crews: ["Crews & staff", "Who is on shift, who is free, and which case each crew is on."],
  log: ["Activity log", "Every click, change, save and read, stored in the database."],
};
function setView(v) {
  if (!VIEWS.includes(v)) v = "overview";
  S.view = v; store.set("nrw_view", v);
  document.querySelectorAll("[data-view]").forEach((b) => { const on = b.dataset.view === v; b.classList.toggle("sel", on); on ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"); });
  for (const x of VIEWS) $(`v-${x}`).classList.toggle("hidden", x !== v);
  $("page-title").textContent = VIEW_TITLE[v][0]; $("page-sub").textContent = VIEW_TITLE[v][1];
  document.title = `${VIEW_TITLE[v][0]} · Leak Priority Desk`;
  if (v === "desk" && S.dtab === "map") renderMap();
  refreshView(true);
}
function renderNav() {
  const cc = S.q?.case_counts || {}, cs = S.q?.crew_summary || {};
  $("nb-cases").textContent = cc.open ?? ""; $("nb-cases").classList.toggle("red", !!cc.overdue);
  $("nb-crews").textContent = cs.total !== undefined ? `${cs.free} free` : "";
}
function refreshView(force) {
  if (S.view === "overview") renderOverview();
  else if (S.view === "data") renderDataView();
  else if (S.view === "cases") { renderCasesView(); renderCaseCharts(); }
  else if (S.view === "crews") renderCrewsView(force);
  else if (S.view === "log") { renderLogView(); drawActivity("log-chart", ["click", "event", "write", "read"]); }
}
const CASE_CHIPS = [["open", "Open"], ["needs_owner", "No owner yet"], ["with_crew", "Crew on site"], ["proposed", "New"], ["assigned", "Assigned"],
  ["in_progress", "Being worked on"], ["escalated", "Escalated"], ["resolved", "Fixed, not closed"], ["overdue", "Overdue"], ["closed", "Closed"], ["all", "All"]];
async function renderCasesView() {
  const cc = S.q?.case_counts || {};
  $("cases-chips").innerHTML = CASE_CHIPS.map(([k, l]) => `<button data-cf="${k}" class="${S.cf === k ? "sel" : ""} ${["overdue", "needs_owner", "escalated"].includes(k) && cc[k] ? "warn" : ""}" aria-pressed="${S.cf === k}">${l}<b>${cc[k] ?? 0}</b></button>`).join("");
  $("cases-sort").value = S.csort;
  const tok = (S.casesToken = (S.casesToken || 0) + 1);
  let rows;
  try { rows = await api(`/api/cases?filter=${S.cf}&sort=${S.csort}&q=${encodeURIComponent(S.csearch.trim())}`); }
  catch (e) { $("cases-table").innerHTML = `<div class="empty">Could not load the cases: ${esc(e.message)}</div>`; return; }
  if (tok !== S.casesToken) return;
  const label = (CASE_CHIPS.find((x) => x[0] === S.cf) || [, ""])[1].toLowerCase();
  $("cases-table").innerHTML = rows.length ? `<table><thead><tr><th>Case</th><th>Area</th><th>Step</th><th>Who does it</th><th>Crew on site</th><th>Next step</th><th>Deadline</th><th>Last change</th><th>Area priority</th></tr></thead><tbody>${rows.map((r) => {
    const hl = r.sla_due_at && S.q ? (new Date(r.sla_due_at) - new Date(S.q.as_of)) / 3.6e6 : null;
    return `<tr class="click ${S.openCase === r.case_id ? "sel" : ""}" data-case="${esc(r.case_id)}" data-dma="${esc(r.dma_id)}" tabindex="0" aria-label="Open case ${esc(r.case_id)}">
      <td><b>${esc(r.case_id)}</b>${r.wo_id ? `<div class="muted">${esc(r.wo_id)}</div>` : ""}</td>
      <td>${esc(r.dma_name || r.dma_id)}<div class="muted">${esc(r.dma_id)}</div></td>
      <td><span class="st ${esc(r.status)}">${esc(STEP[r.status] || hum(r.status))}</span></td>
      <td>${r.owner ? esc(ownerName(r.owner)) : `<span class="overdue">nobody yet</span>`}</td>
      <td>${r.crew_id ? esc(r.crew_name || r.crew_id) : `<span class="muted">none</span>`}</td>
      <td>${esc(r.next_step || "-")}</td>
      <td>${!r.sla_due_at ? `<span class="muted">none</span>` : hl === null ? esc(local(r.sla_due_at)) : ["closed", "resolved"].includes(r.status) ? `<span class="muted">${esc(local(r.sla_due_at))}</span>` : r.overdue ? `<span class="overdue">${Math.abs(hl).toFixed(0)} h overdue</span>` : `${hl.toFixed(0)} h left`}</td>
      <td>${esc(local(r.last_change_at))}<div class="muted">${r.events} change${r.events === 1 ? "" : "s"}</div></td>
      <td>${r.rank ? `#${r.rank} · ${r.priority}` : "-"}</td></tr>`;
  }).join("")}</tbody></table>` : `<div class="empty">No ${esc(label)} cases${S.csearch.trim() ? ` matching “${esc(S.csearch.trim())}”` : ""}.</div>`;
}
const CREW_TILES = [["free", "Free now", "green"], ["on_job", "On a job"], ["full", "At job limit"], ["busy", "Busy elsewhere"], ["off_shift", "Off shift"], ["no_staff", "Nobody on duty"]];
async function renderCrewsView(force) {
  if (!force && (typingIn("v-crews") || S.staffBusy)) { S.pendingCrews = true; return; }
  S.pendingCrews = false;
  const tok = (S.crewsToken = (S.crewsToken || 0) + 1);
  let d;
  try { d = await api("/api/crews"); } catch (e) { $("crew-list").innerHTML = `<div class="empty">Could not load the crews: ${esc(e.message)}</div>`; return; }
  if (tok !== S.crewsToken) return;
  S.crewsData = d;
  renderCrewCharts(d);
  const sm = d.summary;
  $("crew-tiles").innerHTML = CREW_TILES.filter(([k]) => k !== "no_staff" || sm.states.no_staff).map(([k, l]) => `<div class="gtile ${k === "free" && !sm.free ? "alert" : ""}"><small>${l}</small><b>${sm.states[k]}</b><span>crew${sm.states[k] === 1 ? "" : "s"}</span></div>`).join("")
    + `<div class="gtile"><small>Staff on duty</small><b>${sm.staff_on_duty}</b><span>of ${sm.staff_total} people</span></div><div class="gtile"><small>Active jobs</small><b>${sm.active_jobs}</b><span>cases with a crew</span></div>`;
  const f = $("staff-form");
  if (!f.dataset.filled) {
    f.crew_id.innerHTML = d.crews.map((k) => `<option value="${esc(k.crew_id)}">${esc(k.crew_name)}</option>`).join("");
    f.role.innerHTML = d.roles.map((r) => `<option value="${r}">${esc(hum(r))}</option>`).join("");
    f.duty_status.innerHTML = d.member_status.map((r) => `<option value="${r}" ${r === "off_duty" ? "selected" : ""}>${esc(MEMBER_ST[r] || hum(r))}</option>`).join("");
    f.dataset.filled = "1";
  }
  const shift = (k) => `${esc(local(k.shift_start).slice(11, 16))}–${esc(local(k.shift_end).slice(11, 16))} Dhaka`;
  $("crew-list").innerHTML = d.crews.map((k) => `<div class="crewcard s-${esc(k.state)}" data-crew="${esc(k.crew_id)}">
    <div class="top"><div><h3>${esc(k.crew_name)}</h3><div class="muted">${esc(k.crew_id)} · ${esc(CREW_TYPE[k.crew_type] || hum(k.crew_type))}</div></div><span class="st ${esc(k.state)}">${esc(k.state_label)}</span></div>
    <div class="muted" style="margin-top:4px">${esc(hum(k.shift))} shift ${shift(k)} · base ${esc(k.base_zone_code || "-")}${k.lead ? ` · lead ${esc(k.lead)}` : ""}</div>
    <div class="cap" title="${k.job_count} of ${k.capacity} jobs this shift"><i style="width:${Math.min(100, 100 * k.job_count / k.capacity)}%"></i></div>
    <div class="muted" style="font-size:12px">${k.job_count} of ${k.capacity} job${k.capacity === 1 ? "" : "s"} this shift · ${k.staff_on_duty} of ${k.staff_total} staff on duty</div>
    ${k.jobs.length ? `<ul class="jobs">${k.jobs.map((j) => `<li><a href="#" data-open-case="${esc(j.case_id)}"><b>${esc(j.case_id)}</b></a> · ${esc(j.dma_name || j.dma_id)} · <span class="st ${esc(j.case_status)}">${esc(STEP[j.case_status] || hum(j.case_status || ""))}</span><div class="muted">sent ${esc(local(j.assigned_at))} by ${esc(j.assigned_by)}</div></li>`).join("")}</ul>` : ""}
    ${!k.on_shift ? `<div class="muted" style="font-size:12px">Outside its shift hours right now.</div>` : ""}
    <div class="btnrow">${!k.on_shift ? `<button class="btn" data-crew-status="available" data-callin="1" data-crew="${esc(k.crew_id)}">Call in for an extra shift (8 h)</button>` : ""}${d.crew_status.filter((x) => x !== k.status && !(x === "available" && !k.on_shift)).map((x) => `<button class="btn" data-crew-status="${x}" data-crew="${esc(k.crew_id)}">${{ available: "Mark available", busy: "Mark busy elsewhere", off_shift: "Mark off shift" }[x]}</button>`).join("")}</div>
    <table>${k.members.map((m) => `<tr data-member="${esc(m.member_id)}" data-crew="${esc(k.crew_id)}"><td><b>${esc(m.full_name)}</b><div class="muted">${esc(m.member_id)} · ${esc(hum(m.role))}${m.phone_ext ? ` · ext ${esc(m.phone_ext)}` : ""}</div></td>
      <td style="text-align:right"><select class="member-st" data-member="${esc(m.member_id)}" aria-label="Duty status of ${esc(m.full_name)}">${d.member_status.map((x) => `<option value="${x}" ${x === m.duty_status ? "selected" : ""}>${esc(MEMBER_ST[x] || hum(x))}</option>`).join("")}</select></td></tr>`).join("") || `<tr><td class="muted">No staff recorded.</td></tr>`}</table>
    <details class="crew-hist" data-crew="${esc(k.crew_id)}"><summary>History</summary><ol class="timeline"><li class="muted">Loading…</li></ol></details>
  </div>`).join("");
  $("crew-list").querySelectorAll("details.crew-hist").forEach((el) => el.addEventListener("toggle", async () => {
    if (!el.open) return;
    try {
      const h = await api(`/api/crews/${encodeURIComponent(el.dataset.crew)}/history`);
      el.querySelector("ol").innerHTML = h.events.map((e) => `<li><div class="when">${esc(local(e.created_at))}</div><b>${esc(hum(e.type.replace(/^(crew|member)\./, "")))}</b>${e.member_id ? ` · ${esc(e.member_id)}` : ""}${e.payload.case_id ? ` · <a href="#" data-open-case="${esc(e.payload.case_id)}">${esc(e.payload.case_id)}</a>` : ""}${e.payload.to ? ` → ${esc(hum(e.payload.to))}` : ""}${e.payload.changed ? ` · ${esc(Object.entries(e.payload.changed).map(([a, b]) => `${hum(a)}: ${hum(b)}`).join(", "))}` : ""}${e.payload.reason ? ` (${esc(hum(e.payload.reason))})` : ""} · ${esc(e.actor)}${e.payload.note ? ` · “${esc(e.payload.note)}”` : ""}</li>`).join("") || `<li class="muted">Nothing recorded yet.</li>`;
    } catch (err) { el.querySelector("ol").innerHTML = `<li class="muted">Could not load: ${esc(err.message)}</li>`; }
  }));
  $("crew-list").querySelectorAll("[data-crew-status]").forEach((b) => b.onclick = async () => {
    const k = d.crews.find((x) => x.crew_id === b.dataset.crew);
    const callIn = !!b.dataset.callin;
    const note = await promptBox(`${callIn ? "Call in" : b.textContent}: ${k.crew_name}?`, callIn ? "The crew starts an extra 8-hour shift now (data time) and can be sent to cases. Remember to set its staff to On duty." : b.dataset.crewStatus === "available" ? "The crew can be sent to cases again." : "The crew will not be offered for new cases until it is marked available.", "Save");
    if (note) act(() => api(`/api/crews/${encodeURIComponent(k.crew_id)}/status`, { method: "POST", body: JSON.stringify({ status: b.dataset.crewStatus, note, actor: ACTOR, call_in: callIn || undefined }) }), callIn ? `${k.crew_name} called in for an extra shift` : `${k.crew_name}: ${b.textContent.replace(/^Mark /, "").toLowerCase()}`, b).then(() => renderCrewsView(true));
  });
  $("crew-list").querySelectorAll("select.member-st").forEach((sel) => sel.onchange = () => {
    S.staffBusy = true;
    act(() => api(`/api/staff/${encodeURIComponent(sel.dataset.member)}`, { method: "POST", body: JSON.stringify({ duty_status: sel.value, actor: ACTOR }) }), `${sel.dataset.member} is now ${(MEMBER_ST[sel.value] || sel.value).toLowerCase()}`, sel)
      .finally(() => { S.staffBusy = false; sel.blur(); renderCrewsView(true); });
  });
}
const LOG_CHIPS = [["", "Everything"], ["click", "Screen clicks"], ["event", "Changes"], ["write", "Data saved"], ["read", "Data read"]];
const KIND_LABEL = { click: "Click", event: "Change", write: "Saved", read: "Read" };
async function renderLogView(more) {
  const tok = (S.logToken = (S.logToken || 0) + 1);
  let r;
  try { r = await api(`/api/activity-log?limit=100&kind=${S.logKind}&q=${encodeURIComponent(S.logQ.trim())}${more && S.logNext ? `&before=${S.logNext}` : ""}`); }
  catch (e) { $("log-table").innerHTML = `<div class="empty">Could not load the log: ${esc(e.message)}</div>`; return; }
  if (tok !== S.logToken) return;
  S.logRows = more ? S.logRows.concat(r.rows) : r.rows; S.logNext = r.next_before;
  $("nb-log").textContent = r.total > 999 ? `${(r.total / 1000).toFixed(1)}k` : r.total;
  $("log-chips").innerHTML = LOG_CHIPS.map(([k, l]) => `<button data-lk="${k}" class="${S.logKind === k ? "sel" : ""}">${l}<b>${k ? r.counts[k] || 0 : r.total}</b></button>`).join("")
    + (r.pending ? `<span class="muted" style="align-self:center">${r.pending} waiting to be saved (database offline)</span>` : "");
  $("log-export").href = `/api/activity-log/export.csv${S.logKind ? `?kind=${S.logKind}` : ""}`;
  const t = (ts) => { const d = new Date(ts); if (isNaN(d)) return ""; d.setUTCHours(d.getUTCHours() + 6); return d.toISOString().slice(5, 19).replace("T", " "); };
  $("log-table").innerHTML = S.logRows.length ? `<table><thead><tr><th>Time (Dhaka)</th><th>Kind</th><th>What</th><th>Case / area / crew</th><th>Who</th><th>Result</th></tr></thead><tbody>${S.logRows.map((x) => `<tr>
    <td style="white-space:nowrap">${esc(t(x.ts))}</td><td class="k-${esc(x.kind)}"><b>${esc(KIND_LABEL[x.kind] || x.kind)}</b></td>
    <td>${x.kind === "click" ? `${esc(hum(x.type))}: <b>${esc(x.message || "")}</b>${x.data?.view ? ` <span class="muted">(${esc(x.data.view)})</span>` : ""}` : x.kind === "event" ? esc(x.message || x.type) : `<code>${esc(x.method)} ${esc(x.path)}</code>`}</td>
    <td>${[x.case_id && `<a href="#" data-open-case="${esc(x.case_id)}">${esc(x.case_id)}</a>`, x.dma_id && esc(x.dma_id), x.crew_id && esc(x.crew_id)].filter(Boolean).join(" · ")}</td>
    <td>${esc(x.actor || "")}${x.session_id ? `<div class="muted">${esc(x.session_id)}</div>` : ""}</td>
    <td>${x.status ? `<span class="${x.status >= 400 ? "overdue" : ""}">${x.status}</span> · ${x.ms} ms` : x.level && x.level !== "info" ? esc(x.level) : ""}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">Nothing recorded${S.logQ.trim() ? " for that search" : ""} yet.</div>`;
  $("log-more").hidden = !S.logNext;
}

/* ---------- live activity + data log ---------- */
const ICON = { success: "✓", warning: "!", error: "✗", info: "•" };
function activityItem(ev, fresh) {
  return `<li class="lv-${esc(ev.level || "info")} ${fresh ? "new" : ""}"><span class="t">${esc(clock(ev.ts))}</span><span class="i">${ICON[ev.level] || "•"}</span><span>${esc(ev.message)}</span></li>`;
}
async function loadActivity() {
  try {
    const r = await api("/api/activity?n=30");
    S.lastSeq = Math.max(S.lastSeq, r.seq || 0);
    $("activity").innerHTML = r.events.map((e) => activityItem(e, false)).join("") || `<li class="muted">Nothing has happened yet. Changes appear here the moment they happen.</li>`;
  } catch { /* the stream will fill it */ }
}
function addActivity(ev) {
  const ol = $("activity");
  if (ol.querySelector(".muted")) ol.innerHTML = "";
  ol.insertAdjacentHTML("afterbegin", activityItem(ev, true));
  while (ol.children.length > 40) ol.lastElementChild.remove();
}
async function renderOplog() {
  const wrap = (t) => `<div class="tablewrap">${t}</div>`;
  let h;
  try {
    if (S.tab === "rejections") {
      const r = await api("/api/ingest/rejections");
      h = r.length ? wrap(`<table><tr><th>file</th><th>row</th><th>why it was rejected</th></tr>${r.slice(0, 25).map((x) => `<tr><td>${esc(x.file_name || x.batch_id)}</td><td>${x.row_no}</td><td>${esc((x.reasons || []).join("; "))}</td></tr>`).join("")}</table>`)
        : `<div class="muted">No rejected rows. Load <b>Bad data file</b> in Demo controls to see one.</div>`;
    } else if (S.tab === "batches") {
      const r = await api("/api/ingest/batches");
      h = r.length ? wrap(`<table><tr><th>file</th><th>type</th><th>ok</th><th>rejected</th><th>status</th></tr>${r.slice(0, 25).map((x) => `<tr><td>${esc(x.file_name)}</td><td>${esc(hum(x.entity))}</td><td>${x.accepted}</td><td>${x.rejected}</td><td>${esc(hum(x.status))}</td></tr>`).join("")}</table>`) : `<div class="muted">No files received yet.</div>`;
    } else {
      const r = await api("/api/runs");
      h = r.length ? wrap(`<table><tr><th>time</th><th>why</th><th>source</th><th>ms</th></tr>${r.slice(0, 25).map((x) => `<tr><td>${esc(clock(x.created_at))}</td><td>${esc(x.trigger)}</td><td>${x.intelligence_status === "intel" ? "intelligence" : "backup"}</td><td>${x.latency_ms}</td></tr>`).join("")}</table>`) : `<div class="muted">No ranking runs yet.</div>`;
    }
  } catch (e) { h = `<div class="muted">Could not load: ${esc(e.message)}</div>`; }
  $("oplog").innerHTML = h;
}

/* ---------- actions ---------- */
async function act(fn, msg, el) {
  if (el) { if (el.dataset.busy) return; el.dataset.busy = "1"; el.disabled = true; }   // one click = one request
  document.body.classList.add("busy");
  try {
    const r = await fn();
    if (msg) toast(typeof msg === "function" ? msg(r) : msg, "success");
    return r;
  } catch (e) {
    toast(`That did not work: ${e.message}`, "error");
  } finally {
    document.body.classList.remove("busy");
    if (el) { delete el.dataset.busy; el.disabled = false; }
    scheduleLoad(0);
  }
}
function syncDemo() {
  const f = S.faults || {}, roles = f.disabled_roles || [];
  document.querySelectorAll("[data-fault]").forEach((cb) => { if (!cb.dataset.busy) cb.checked = !!f[cb.dataset.fault]; });
  document.querySelectorAll("[data-role]").forEach((cb) => { if (!cb.dataset.busy) cb.checked = roles.includes(cb.dataset.role); });
  const n = (f.intel_down ? 1 : 0) + (f.db_down ? 1 : 0) + roles.length;
  $("btn-demo").textContent = n ? `🧪 Demo controls (${n} problem${n > 1 ? "s" : ""} on)` : "🧪 Demo controls";
  $("btn-clear-faults").disabled = n === 0;
}
function clearFault(which, el) {
  const body = which === "roles" ? { disabled_roles: [] } : { [which]: false };
  act(() => api("/api/admin/faults", { method: "POST", body: JSON.stringify(body) }), "Simulation stopped", el);
}
function openDrawer(open) {
  $("demo").classList.toggle("hidden", !open); $("btn-demo").setAttribute("aria-expanded", open);
  if (open) $("demo-close").focus();
}

/* ---------- live updates ---------- */
function setLive(on) { S.live = on; tick(); }
function tick() {
  const el = $("live");
  if (S.live) {
    const age = S.loadedAt ? Math.max(0, Math.round((Date.now() - S.loadedAt) / 1000)) : 0;
    el.className = "live on"; el.textContent = `● Live · updated ${age < 2 ? "just now" : age + " s ago"}`;
  } else { el.className = "live off"; el.textContent = S.apiDown ? "● Offline · retrying" : "● Reconnecting…"; }
  const left = breakerLeft(); const bl = $("br-left"); if (bl && left !== null) bl.textContent = left;
}
function startPolling() {
  if (S.pollTimer) return;
  S.pollTimer = setInterval(async () => {
    try {
      const st = await api("/api/status", { timeout: 4000 });
      if (S.apiDown || st.fingerprint !== S.fp) scheduleLoad(0);
    } catch (e) { showUnreachable(e.message); }
  }, 2500);
}
function stopPolling() { clearInterval(S.pollTimer); S.pollTimer = null; }
function onEvent(ev) {
  if (ev.seq) S.lastSeq = Math.max(ev.type === "hello" ? 0 : S.lastSeq, ev.seq);
  if (!S.live) setLive(true);
  stopPolling();
  if (ev.type === "hello") { if (S.apiDown || ev.fingerprint !== S.fp) scheduleLoad(0); return; }
  if (ev.type !== "state" && ev.message) {
    addActivity(ev);
    if (["run", "health", "breaker"].includes(ev.type) && ["error", "warning", "success"].includes(ev.level)) toast(ev.message, ev.level, 6000);
  }
  scheduleLoad();
}
function connectLive() {
  if (!window.EventSource) { startPolling(); return; }
  const es = new EventSource("/api/events");
  S.es = es;
  es.onopen = () => setLive(true);
  es.onerror = () => { setLive(false); startPolling(); };                 // EventSource reconnects by itself
  for (const t of ["hello", "run", "faults", "reset", "replay", "ingest", "case", "crew", "staff", "health", "breaker", "state"]) {
    es.addEventListener(t, (e) => { try { onEvent(JSON.parse(e.data)); } catch { /* ignore a malformed event */ } });
  }
}

/* ---------- wiring (once) ---------- */
$("queue").addEventListener("click", (e) => { const c = e.target.closest(".card"); if (c) select(c.dataset.dma); });
$("queue").addEventListener("keydown", (e) => { const c = e.target.closest(".card"); if (c && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); select(c.dataset.dma); } });
$("search").addEventListener("input", () => { S.search = $("search").value; renderQueue(); });
document.querySelectorAll("[data-filter]").forEach((b) => b.onclick = () => setFilter(b.dataset.filter));
$("g-attention").onclick = () => setFilter("attention");
$("g-top").onclick = () => S.q?.items[0] && select(S.q.items[0].dma_id);
document.querySelectorAll("[data-dtab]").forEach((b) => b.onclick = () => { S.dtab = b.dataset.dtab; renderTab(); if (S.dtab === "map") renderMap(); });
$("detail").addEventListener("click", (e) => { const j = e.target.closest("[data-jump]"); if (j) { S.dtab = j.dataset.jump; renderTab(); $("center-pane").scrollTop = 0; } });
$("detail").addEventListener("toggle", (e) => { const el = e.target; if (el.matches && el.matches("details[data-sec^='role-'], details[data-sec='tech-msg']")) { el.open ? S.closed.add("open-" + el.dataset.sec) : S.closed.delete("open-" + el.dataset.sec); } }, true);
document.querySelectorAll("[data-lang]").forEach((b) => b.onclick = () => {
  S.lang = b.dataset.lang; store.set("nrw_lang", S.lang);
  document.querySelectorAll("[data-lang]").forEach((x) => { x.classList.toggle("sel", x === b); x.setAttribute("aria-pressed", x === b); });
  I18N.set(S.lang);                                   // the whole interface, not only the alert text
  renderDetail();
});
document.querySelectorAll("[data-tab]").forEach((b) => b.onclick = () => { S.tab = b.dataset.tab; document.querySelectorAll("[data-tab]").forEach((x) => x.classList.toggle("sel", x === b)); renderOplog(); });
$("datalog").addEventListener("toggle", () => { if ($("datalog").open) renderOplog(); });
$("case").addEventListener("focusout", () => setTimeout(() => { if (S.pendingCase && !typingInCase()) renderCase(); }, 0));
$("casepanel").addEventListener("focusout", () => setTimeout(() => { if (S.pendingPanel && !typingIn("casepanel")) renderCasePanel(); }, 0));
$("cp-close").onclick = closeCase;
document.addEventListener("click", (e) => {
  const o = e.target.closest("[data-open-case]"); if (o) { e.preventDefault(); openCase(o.dataset.openCase); return; }
  const g = e.target.closest("[data-goto-area],[data-goto-map]");
  if (g) { closeCase(); setView("desk"); if (g.dataset.gotoMap) { S.dtab = "map"; S.mapAll = false; S.mapFor = null; } select(g.dataset.gotoArea || g.dataset.gotoMap); if (g.dataset.gotoMap) renderTab(); return; }
  const v = e.target.closest("[data-view-go]"); if (v) { e.preventDefault(); setView(v.dataset.viewGo); }
});
$("status-pill").onclick = () => { const s = $("status-details"); const open = s.classList.toggle("hidden") === false; $("status-pill").setAttribute("aria-expanded", open); };
$("btn-demo").onclick = () => openDrawer($("demo").classList.contains("hidden"));
$("demo-close").onclick = () => openDrawer(false);
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || !$("modal").classList.contains("hidden")) return;
  if (!$("casepanel").classList.contains("hidden")) closeCase(); else if (!$("demo").classList.contains("hidden")) openDrawer(false);
});
document.querySelectorAll("[data-replay]").forEach((b) => b.onclick = () => act(() => api(`/api/scenarios/${b.dataset.replay}/replay`, { method: "POST", timeout: 30000 }),
  (r) => `Scenario ${r.scenario} loaded${r.results?.every((x) => x.status === "duplicate_batch") ? " (already loaded: nothing new)" : ""}`, b));
$("btn-reset").onclick = async () => {
  const yes = await confirmBox("Reset the demo?", "This reloads the starting data and switches off every simulated problem. Scenarios and cases you added will be cleared.", "Reset");
  if (yes) act(() => api("/api/scenarios/reset", { method: "POST", timeout: 30000 }), "Demo reset: starting data reloaded", $("btn-reset"));
};
$("btn-rerank").onclick = () => act(() => api("/api/rerank", { method: "POST" }), (r) => `Ranking refreshed (${r.intelligence_status === "intel" ? "intelligence service" : "backup ranking"})`, $("btn-rerank"));
$("btn-clear-faults").onclick = () => act(() => api("/api/admin/faults", { method: "POST", body: JSON.stringify({ intel_down: false, db_down: false, disabled_roles: [] }) }), "All simulated problems cleared", $("btn-clear-faults"));
document.querySelectorAll("[data-fault]").forEach((cb) => cb.onchange = () => {
  cb.dataset.busy = "1"; cb.disabled = true; const want = cb.checked;
  act(() => api("/api/admin/faults", { method: "POST", body: JSON.stringify({ [cb.dataset.fault]: want }) }),
    want ? "Simulated problem switched on" : "Simulated problem switched off").finally(() => { delete cb.dataset.busy; cb.disabled = false; });
});
document.querySelectorAll("[data-role]").forEach((cb) => cb.onchange = () => {
  document.querySelectorAll("[data-role]").forEach((x) => { x.dataset.busy = "1"; x.disabled = true; });
  const roles = [...document.querySelectorAll("[data-role]")].filter((x) => x.checked).map((x) => x.dataset.role);
  act(() => api("/api/admin/faults", { method: "POST", body: JSON.stringify({ disabled_roles: roles }) }), roles.length ? "Analysis switched off" : "All analysis switched on")
    .finally(() => document.querySelectorAll("[data-role]").forEach((x) => { delete x.dataset.busy; x.disabled = false; }));
});
const howto = $("howto");
const showHelp = (on) => { howto.classList.toggle("hidden", !on); $("btn-help").setAttribute("aria-expanded", on); store.set("nrw_help_hidden", on ? "0" : "1"); };
if (store.get("nrw_help_hidden") !== "1" && !matchMedia("(max-width: 760px)").matches) showHelp(true);   // on phones the guide opens from the Help button
$("howto-close").onclick = () => showHelp(false);
$("btn-help").onclick = () => showHelp(howto.classList.contains("hidden"));
if (store.get("nrw_lang") === "bn") { S.lang = "bn"; I18N.set("bn"); document.querySelectorAll("[data-lang]").forEach((x) => { const on = x.dataset.lang === "bn"; x.classList.toggle("sel", on); x.setAttribute("aria-pressed", on); }); }

document.querySelectorAll("[data-view]").forEach((b) => b.onclick = () => setView(b.dataset.view));
$("g-cases").onclick = () => { S.cf = "open"; setView("cases"); };
$("g-crews").onclick = () => setView("crews");
$("cases-chips").addEventListener("click", (e) => { const b = e.target.closest("[data-cf]"); if (b) { S.cf = b.dataset.cf; renderCasesView(); } });
$("cases-sort").onchange = () => { S.csort = $("cases-sort").value; renderCasesView(); };
let csT; $("cases-search").addEventListener("input", () => { S.csearch = $("cases-search").value; clearTimeout(csT); csT = setTimeout(() => { renderCasesView(); if (S.csearch.trim()) track("search", "cases: " + S.csearch.trim().slice(0, 40)); }, 250); });
$("cases-table").addEventListener("click", (e) => { const r = e.target.closest("tr[data-case]"); if (r) openCase(r.dataset.case); });
$("cases-table").addEventListener("keydown", (e) => { const r = e.target.closest("tr[data-case]"); if (r && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); openCase(r.dataset.case); } });
$("log-chips").addEventListener("click", (e) => { const b = e.target.closest("[data-lk]"); if (b) { S.logKind = b.dataset.lk; renderLogView(); } });
let lgT; $("log-search").addEventListener("input", () => { S.logQ = $("log-search").value; clearTimeout(lgT); lgT = setTimeout(() => renderLogView(), 250); });
$("log-more").onclick = () => renderLogView(true);
$("btn-add-staff").onclick = () => { const f = $("staff-form"); f.classList.toggle("hidden"); if (!f.classList.contains("hidden")) f.full_name.focus(); };
$("staff-cancel").onclick = () => { $("staff-form").reset(); $("staff-form").classList.add("hidden"); if (S.pendingCrews) renderCrewsView(true); };
$("staff-form").onsubmit = (e) => {
  e.preventDefault();
  const f = e.target, btn = f.querySelector("button[type=submit]");
  const body = { full_name: f.full_name.value, crew_id: f.crew_id.value, role: f.role.value, duty_status: f.duty_status.value, phone_ext: f.phone_ext.value || undefined, actor: ACTOR };
  act(() => api("/api/staff", { method: "POST", body: JSON.stringify(body) }), (m) => m ? `${m.member_id} added to ${m.crew_id}` : null, btn)
    .then((m) => { if (m) { f.reset(); f.classList.add("hidden"); renderCrewsView(true); } });
};
$("map-all").onclick = () => { S.mapAll = true; S.mapFor = null; renderMap(); };
$("map-sel").onclick = () => { S.mapAll = false; S.mapFor = null; renderMap(); };

/* tooltips for every chart part (mouse and keyboard) */
const TIP = $("tip");
function showTip(el, x, y) {
  const t = el.getAttribute("data-tip"); if (!t) return;
  const [first, ...rest] = t.split("\n");
  TIP.innerHTML = `<b>${esc(first)}</b>${esc(rest.join("\n"))}`; TIP.classList.add("on");
  const r = TIP.getBoundingClientRect(), W = window.innerWidth, H = window.innerHeight;
  TIP.style.left = Math.max(8, Math.min(W - r.width - 8, x + 14)) + "px"; TIP.style.top = Math.max(8, Math.min(H - r.height - 8, y + 14)) + "px";
}
document.addEventListener("mousemove", (e) => { const el = e.target.closest?.("[data-tip]"); if (el) showTip(el, e.clientX, e.clientY); else TIP.classList.remove("on"); }, { passive: true });
document.addEventListener("focusin", (e) => { const el = e.target.closest?.("[data-tip]"); if (el) { const r = el.getBoundingClientRect(); showTip(el, r.left + r.width / 2, r.top); } });
document.addEventListener("focusout", () => TIP.classList.remove("on"));
window.addEventListener("scroll", () => TIP.classList.remove("on"), { passive: true, capture: true });
/* clickable chart parts: data-act="desk:DMA" | "cases:filter" | "case:ID" | "crews" | ... */
const CASE_FILTER = { acknowledged: "in_progress" };
function runAct(a) {
  const [k, arg] = a.split(/:(.*)/s);
  if (k === "desk") { setView("desk"); if (arg) select(arg); }
  else if (k === "attention") { setView("desk"); setFilter("attention"); }
  else if (k === "cases") { S.cf = CASE_FILTER[arg] || arg || "open"; setView("cases"); }
  else if (k === "case") openCase(arg);
  else if (k === "crews") setView("crews");
  else if (k === "balance") { S.balMode = "gap"; renderOverview(); $("ov-balance").scrollIntoView({ behavior: reduceMotion() ? "auto" : "smooth", block: "center" }); }
  else if (k === "complaints") $("ov-complaints").scrollIntoView({ behavior: reduceMotion() ? "auto" : "smooth", block: "center" });
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-bal]"); if (b) { S.balMode = b.dataset.bal; renderOverview(); return; }
  const el = e.target.closest("[data-act]"); if (!el || el.closest(".modal")) return;
  e.preventDefault(); TIP.classList.remove("on"); runAct(el.dataset.act);
});
document.addEventListener("keydown", (e) => { const el = e.target.closest?.("[data-act]"); if (el && el.tagName !== "BUTTON" && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); runAct(el.dataset.act); } });
$("data-kind").addEventListener("click", (e) => { const b = e.target.closest("[data-dk]"); if (b) { S.dk = b.dataset.dk; renderDataView(); } });
$("data-src").addEventListener("click", (e) => { const b = e.target.closest("[data-ds]"); if (b) { S.dsrc = b.dataset.ds; renderDataView(); } });
$("data-dma").onchange = () => { S.ddma = $("data-dma").value; renderDataView(); };
let dsT; $("data-search").addEventListener("input", () => { S.dq = $("data-search").value; clearTimeout(dsT); dsT = setTimeout(renderDataView, 250); });
$("ov-range").addEventListener("click", (e) => { const b = e.target.closest("[data-days]"); if (!b) return; S.days = +b.dataset.days;
  $("ov-range").querySelectorAll("button").forEach((x) => { const on = x === b; x.classList.toggle("sel", on); x.setAttribute("aria-pressed", on); });
  loadAnalytics().then(() => renderOverview()); });
$("btn-theme").onclick = () => applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark", true);
if (window.matchMedia) matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", (e) => { if (!store.get("nrw_theme")) applyTheme(e.matches ? "dark" : "light", false); });
let rzT; window.addEventListener("resize", () => { clearTimeout(rzT); rzT = setTimeout(() => { S.noAnim = true; refreshView(true); if (S.view === "desk" && S.dtab === "readings") renderTab(); S.noAnim = false; }, 200); });

/* ---------- start ---------- */
applyTheme(document.documentElement.getAttribute("data-theme") || "light", false);
setView(store.get("nrw_view") || "overview");
load();
loadActivity();
connectLive();
setInterval(tick, 1000);
setInterval(() => { if (S.live && !S.loading) scheduleLoad(0); }, 30000);       // slow safety net, even when live
document.addEventListener("visibilitychange", () => { if (!document.hidden) scheduleLoad(0); });
