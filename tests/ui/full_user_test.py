"""Drive the operator UI like a real (and impatient) user: 80+ checks, PASS/FAIL each, and every JS error collected.

Needs: pip install playwright && python -m playwright install chromium. Linux/macOS (uses pkill to crash and restart
the services on purpose). Start both services first (./start.sh), then:  python tests/ui/full_user_test.py
Not part of the normal pytest run because it needs a browser and kills processes.
"""
import json, os, subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright

BASE = os.environ.get("BASE", "http://127.0.0.1:8000")
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SHOT = os.environ.get("SHOT_DIR", os.path.join(REPO, "var", "ui_screens"))
os.makedirs(SHOT, exist_ok=True)
results, errors, neterr = [], [], []
PHASE = {"outage": False}


def check(name, cond, info=""):
    results.append((name, bool(cond), info))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def api(path, body=None):
    r = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                               headers={"Content-Type": "application/json"}, method="POST" if body is not None else "GET")
    with urllib.request.urlopen(r, timeout=20) as resp:
        return json.loads(resp.read())


def wait_for(fn, timeout=8.0, step=0.1):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if fn():
                return time.time() - t0
        except Exception:
            pass
        time.sleep(step)
    return None


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 1600, "height": 1000})
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    def on_console(m):
        if m.type != "error" or "unpkg.com" in m.text or "ERR_TUNNEL" in m.text or "ERR_NAME_NOT_RESOLVED" in m.text:
            return
        (neterr if PHASE["outage"] and "Failed to load resource" in m.text else errors).append(f"console: {m.text}")
    pg.on("console", on_console)
    pill = lambda: pg.locator("#status-pill").inner_text()
    banner_txt = lambda: pg.locator("#banner-text").inner_text() if pg.locator("#banner").is_visible() else ""

    # ---------------- 1. first load
    pg.goto(BASE, wait_until="domcontentloaded")
    check("opens on the network overview with its charts", wait_for(lambda: pg.locator("#v-overview svg.chart").count() >= 8, 10) is not None,
          f"{pg.locator('#v-overview svg.chart').count()} charts")
    check("overview KPI strip filled from the database", pg.locator("#ov-kpis .kpi").count() == 7)
    pg.click('[data-view="desk"]')
    check("page loads and queue renders", wait_for(lambda: pg.locator("#queue .card").count() == 8, 10) is not None,
          f"{pg.locator('#queue .card').count()} cards")
    check("live indicator connects", wait_for(lambda: "Live" in pg.locator("#live").inner_text(), 6) is not None, pg.locator("#live").inner_text())
    check("status pill says all normal", "All systems normal" in pill(), pill())
    check("help guide shown on first visit", pg.locator("#howto").is_visible())
    pg.screenshot(path=f"{SHOT}/01_first_load.png", full_page=True)
    pg.click("#howto-close")
    check("help guide closes", not pg.locator("#howto").is_visible())
    check("glance: most urgent filled", pg.locator("#g-top-n").inner_text() not in ("", "–"), pg.locator("#g-top-n").inner_text())
    check("glance: what to do now filled", len(pg.locator("#g-now").inner_text()) > 20, pg.locator("#g-now").inner_text()[:80])

    # ---------------- 2. browse every area and every tab
    n = pg.locator("#queue .card").count()
    ok_all = True
    for i in range(n):
        card = pg.locator("#queue .card").nth(i)
        dma = card.get_attribute("data-dma")
        card.click()
        got = wait_for(lambda: dma in pg.locator("#detail-title").inner_text(), 4)
        ok_all &= got is not None
        for tab in ("summary", "evidence", "readings"):
            pg.click(f'[data-dtab="{tab}"]')
            ok_all &= len(pg.locator("#detail").inner_text()) > 30
    check("every area opens and every tab has content", ok_all)
    pg.click('[data-dtab="map"]'); pg.wait_for_timeout(4500)
    check("map tab shows a map (Leaflet or offline)", pg.locator("#map svg, #map .leaflet-container").count() > 0, pg.locator("#map-mode").inner_text())
    pg.click("#map-all"); pg.wait_for_timeout(300)                # the map starts zoomed to the chosen area
    pg.locator("#map .mdma").first.click() if pg.locator("#map .mdma").count() else None
    pg.wait_for_timeout(600)
    pg.screenshot(path=f"{SHOT}/02_map.png")
    pg.click('[data-dtab="summary"]')
    pg.locator("#queue .card").first.click(); pg.wait_for_timeout(500)
    pg.click('[data-jump="evidence"]')
    check("'Why this rank?' button jumps to the evidence tab", "sel" in (pg.locator('[data-dtab="evidence"]').get_attribute("class") or ""))
    rd = pg.locator("#detail details.sec").first
    rd.locator("summary").click(); pg.wait_for_timeout(200)
    check("source details expand", rd.get_attribute("open") is not None)
    pg.click('[data-dtab="summary"]')

    # ---------------- 3. search and filters
    pg.fill("#search", "gul"); pg.wait_for_timeout(200)
    check("search filters the list", pg.locator("#queue .card").count() == 1, f"{pg.locator('#queue .card').count()} cards")
    pg.fill("#search", "zzzz"); pg.wait_for_timeout(200)
    check("search with no match shows a friendly empty state", "No area matches" in pg.locator("#queue").inner_text())
    pg.click("#q-showall"); pg.wait_for_timeout(200)
    check("'Show all areas' restores the list", pg.locator("#queue .card").count() == 8)
    pg.click("#g-attention"); pg.wait_for_timeout(200)
    att = pg.locator("#queue .card").count()
    check("'Need attention' tile filters", 0 < att <= 8, f"{att} cards")
    pg.click('[data-filter="all"]'); pg.wait_for_timeout(200)
    pg.click("#g-top"); pg.wait_for_timeout(600)
    check("'Most urgent' tile opens the top area", pg.locator("#queue .card.sel .rank").inner_text() == "1")

    # ---------------- 4. Bangla + copy
    pg.click('[data-lang="bn"]'); pg.wait_for_timeout(1200)
    bn = pg.locator("#detail .msg:not(.tech-msg)").inner_text()
    check("Bangla toggle shows Bangla text", any("ঀ" <= ch <= "৿" for ch in bn), bn[:40])
    pg.screenshot(path=f"{SHOT}/03_bangla.png")
    check("বাংলা translates the whole screen, not only the alert",
          pg.locator("#page-title").inner_text() == "অগ্রাধিকার ডেস্ক" and "সারাংশ" in pg.locator('[data-dtab="summary"]').inner_text()
          and "মনোযোগ" in pg.locator("#g-attention").inner_text() and any(c in pg.locator("#g-attention-n").inner_text() for c in "০১২৩৪৫৬৭৮৯"),
          pg.locator("#page-title").inner_text() + " | " + pg.locator("#g-attention").inner_text().replace("\n", " "))
    pg.click('[data-view="overview"]'); pg.wait_for_timeout(1200)
    check("বাংলা: overview charts and KPIs in Bangla too", "সবচেয়ে জরুরি এলাকা" in pg.locator("#ov-hero-top").inner_text() and "ধাপ অনুযায়ী কেস" in pg.locator("#v-overview").inner_text())
    pg.click('[data-view="desk"]'); pg.wait_for_timeout(600)
    pg.click('[data-lang="en"]'); pg.wait_for_timeout(800)
    check("switching back to English restores every label", pg.locator("#page-title").inner_text() == "Priority desk" and "Summary" in pg.locator('[data-dtab="summary"]').inner_text()
          and pg.locator("#g-attention-n").inner_text().isdigit(), pg.locator("#page-title").inner_text())
    pg.click("#copy-msg"); pg.wait_for_timeout(300)
    check("copy button gives feedback", pg.locator("#toasts .toast").count() > 0)

    # ---------------- 5. demo drawer, every scenario, spam
    pg.click("#btn-demo")
    check("demo drawer opens", pg.locator("#demo").is_visible())
    for sid in ["A", "B", "C", "D", "E", "H", "INVALID"]:
        pg.click(f'[data-replay="{sid}"]')
        wait_for(lambda: not pg.locator(f'[data-replay="{sid}"]').is_disabled(), 15)
    pg.wait_for_timeout(1200)
    acts = pg.locator("#activity li").all_inner_texts()
    check("activity feed shows every scenario live", all(any(f"Scenario {s} loaded" in a for a in acts) for s in "ABCDE"), f"{len(acts)} entries")
    runs_before = len(api("/api/runs"))
    for _ in range(8):                                     # spam the same scenario button
        pg.locator('[data-replay="B"]').click(force=True, no_wait_after=True)
    pg.wait_for_timeout(3000)
    runs_after = len(api("/api/runs"))
    check("spamming a scenario button does not break anything", pg.locator("#queue .card").count() == 8 and runs_after - runs_before <= 8,
          f"{runs_after - runs_before} extra runs")
    pg.keyboard.press("Escape")
    check("Escape closes the drawer", not pg.locator("#demo").is_visible())

    # ---------------- 6. simulated intel failure: live, no clicks
    pg.click("#btn-demo")
    t0 = time.time()
    pg.locator('label:has([data-fault="intel_down"])').click()
    dt = wait_for(lambda: "Backup ranking" in pill(), 6)
    check("intel-down simulation shows on screen by itself", dt is not None, f"{dt:.2f}s" if dt else "timeout")
    check("banner explains it in plain words", "Intelligence service offline" in banner_txt(), banner_txt()[:80])
    pg.screenshot(path=f"{SHOT}/04_intel_down.png")
    pg.keyboard.press("Escape")
    pg.click('#banner [data-fix="intel_down"]')
    dt = wait_for(lambda: "All systems normal" in pill() or "out of date" in pill(), 6)
    check("'Stop the simulation' in the banner recovers", dt is not None, pill())
    check("switch in drawer follows the server", not pg.locator('[data-fault="intel_down"]').is_checked())

    # ---------------- 7. spam the intel switch
    pg.click("#btn-demo")
    for _ in range(7):
        pg.locator('label:has([data-fault="intel_down"])').click(force=True)
        pg.wait_for_timeout(60)
    pg.wait_for_timeout(2500)
    server = api("/api/status")["faults"]["intel_down"]
    ui = pg.locator('[data-fault="intel_down"]').is_checked()
    check("after spamming the switch, screen and server agree", ui == server, f"ui={ui} server={server}")
    if server:
        pg.click("#btn-clear-faults"); pg.wait_for_timeout(1500)
    check("'Clear all problems' leaves nothing on", api("/api/status")["faults"]["intel_down"] is False)

    # ---------------- 8. breaker open, then Reset via the in-page dialog (the reported bug)
    pg.locator('label:has([data-fault="intel_down"])').click(); pg.wait_for_timeout(800)
    for _ in range(3):
        pg.click("#btn-rerank"); pg.wait_for_timeout(400)
    check("breaker opens after repeated failures", api("/api/queue")["breaker"]["state"] == "open")
    pg.click("#btn-reset")
    check("Reset asks in an in-page dialog (no browser pop-up)", pg.locator("#modal").is_visible())
    pg.click("#modal-cancel"); pg.wait_for_timeout(300)
    check("Cancel keeps everything as it was", api("/api/status")["faults"]["intel_down"] is True)
    pg.click("#btn-reset"); pg.click("#modal-ok")
    dt = wait_for(lambda: "All systems normal" in pill(), 10)
    check("Reset clears the failure and the screen shows normal by itself", dt is not None, pill())
    check("switches are all off after Reset", not any(pg.locator(s).is_checked() for s in ['[data-fault="intel_down"]', '[data-fault="db_down"]']))
    pg.screenshot(path=f"{SHOT}/05_after_reset.png")

    # ---------------- 9. database down + roles off
    pg.locator('label:has([data-fault="db_down"])').click()
    dt = wait_for(lambda: "Database offline" in pill(), 6)
    check("database-down shows read-only state", dt is not None, pill())
    pg.keyboard.press("Escape")
    pg.click('#banner [data-fix="db_down"]')
    check("database recovers from the banner button", wait_for(lambda: "Database offline" not in pill(), 6) is not None, pill())
    pg.click("#btn-demo")
    pg.locator('label:has([data-role="citizen_nlp"])').click()
    check("turning off an analysis shows a warning", wait_for(lambda: "switched off" in pill(), 6) is not None, pill())
    pg.keyboard.press("Escape")
    pg.click('#banner [data-fix="roles"]')
    check("'Turn it back on' restores it", wait_for(lambda: "All systems normal" in pill(), 6) is not None, pill())

    # ---------------- 10. cases: open, assign, spam, typing protection
    target = None
    for i in range(pg.locator("#queue .card").count()):
        c = pg.locator("#queue .card").nth(i)
        if "Case:" not in c.inner_text():
            target = c.get_attribute("data-dma"); c.click(); break
    pg.wait_for_timeout(800)
    check("area without a case offers 'Open a case'", pg.locator("#open-case").count() == 1, target)
    pg.click("#open-case")
    check("case opens", wait_for(lambda: pg.locator("#case .form[data-case]").count() > 0, 5) is not None)
    check("opening a case shows its summary panel", wait_for(lambda: pg.locator("#casepanel .cp-facts").is_visible(), 5) is not None)
    pg.keyboard.press("Escape")
    check("Escape closes the case summary", wait_for(lambda: not pg.locator("#casepanel").is_visible(), 3) is not None)
    form = pg.locator("#case .form[data-case]").first
    check("buttons are disabled until a note is written", form.locator('button[data-to="assigned"]').is_disabled())
    form.locator(".owner").select_option("nrw_analyst")
    form.locator(".note").fill("Checked by phone, sending analyst")
    form.locator('button[data-to="assigned"]').click()
    check("assign works", wait_for(lambda: "Assigned" in pg.locator("#case .steps .now").first.inner_text(), 6) is not None)
    form = pg.locator("#case .form[data-case]").first
    form.locator(".note").fill("seen")
    btn = form.locator('button[data-to="acknowledged"]')
    btn.evaluate("el => { for (let i = 0; i < 5; i++) el.click(); }")     # five clicks in the same instant
    pg.wait_for_timeout(2000)
    cid = pg.locator("#case .form[data-case]").first.get_attribute("data-case")
    audit = api(f"/api/cases/{cid}/audit")
    check("spamming a case button records the step once", sum(1 for e in audit if e["to_status"] == "acknowledged") == 1,
          f"{[e['to_status'] for e in audit]}")
    # typing protection: a live update arrives while typing
    form = pg.locator("#case .form[data-case]").first
    note = form.locator(".note")
    note.click(); note.type("Half-typed note during a live upd")
    api("/api/rerank", {})                                   # someone else triggers a change
    pg.wait_for_timeout(1500)
    note.type("ate")
    check("typing is not wiped by a live update", pg.locator("#case .note").first.input_value() == "Half-typed note during a live update",
          pg.locator("#case .note").first.input_value())
    check("focus stays in the note while typing", pg.evaluate("document.activeElement && document.activeElement.classList.contains('note')"))
    pg.screenshot(path=f"{SHOT}/06_case.png", full_page=True)
    pg.locator("#case .form[data-case] .note").first.fill("")

    # ---------------- 10b. v1.3: case summary, crews, case board, map zoom, activity log
    api("/api/scenarios/reset", {})                        # known starting point: one free crew (Night Acoustic Crew 1)
    wait_for(lambda: pg.locator("#g-crews-n").inner_text() == "1", 6)
    free0 = pg.locator("#g-crews-n").inner_text()
    check("crews-free counter comes from the database", free0 == str(api("/api/cases/summary")["crews"]["free"]), free0)
    check("open-cases counter matches the database", wait_for(lambda: pg.locator("#g-cases-n").inner_text() == str(api("/api/cases/summary")["cases"]["open"])
          and "2 without an owner" in pg.locator("#g-cases-sub").inner_text(), 6) is not None,
          pg.locator("#g-cases-n").inner_text() + " / " + pg.locator("#g-cases-sub").inner_text())
    pg.click('#queue .card[data-dma="DMA-GUL-014"]'); pg.wait_for_selector("#go-case")
    pg.click("#go-case")
    check("'Go to the case' opens the case summary (not the note box)",
          wait_for(lambda: pg.locator("#casepanel").is_visible() and "CASE-WO-8831" in pg.locator("#cp-title").inner_text(), 5) is not None
          and pg.evaluate("!(document.activeElement && document.activeElement.classList.contains('note'))"))
    check("summary shows step, deadline, owner, crew, area and history",
          all(t in pg.locator("#cp-body").inner_text() for t in ("STEP", "DEADLINE", "WHO DOES IT", "CREW ON SITE", "AREA RIGHT NOW", "Full history")),
          pg.locator("#cp-body").inner_text()[:120])
    pf = pg.locator("#casepanel .form[data-case]")
    opts = pf.locator("select.owner option").all_inner_texts()
    check("crew list shows who is free and greys out the rest", any("free" in o for o in opts) and pf.locator("select.owner option[disabled]").count() >= 3, str(opts[:6]))
    pf.locator("select.owner").select_option("CREW-N1"); pf.locator(".note").fill("Sending the night acoustic crew")
    pf.locator('button[data-to="assigned"]').click()
    check("assigning a crew lowers 'Crews free' at once", wait_for(lambda: pg.locator("#g-crews-n").inner_text() == str(int(free0) - 1), 5) is not None,
          pg.locator("#g-crews-n").inner_text())
    check("summary panel shows the crew on site", wait_for(lambda: "Night Acoustic Crew 1" in pg.locator("#cp-body .cp-facts").inner_text(), 5) is not None)
    check("area card shows the crew on site", wait_for(lambda: "Crew on site" in pg.locator('#queue .card[data-dma="DMA-GUL-014"]').inner_text(), 5) is not None)
    for to in ("acknowledged", "in_progress", "resolved"):
        pf = pg.locator("#casepanel .form[data-case]")
        pf.locator(".note").fill(f"step {to}"); pf.locator(f'button[data-to="{to}"]').click()
        wait_for(lambda: to in [e["to_status"] for e in api("/api/cases/CASE-WO-8831/audit")], 5); pg.wait_for_timeout(400)
    check("fixing the case frees the crew again", wait_for(lambda: pg.locator("#g-crews-n").inner_text() == free0, 5) is not None,
          pg.locator("#g-crews-n").inner_text())
    check("crew assignment history is in the summary", "resolved" in pg.locator("#cp-body").inner_text().lower())
    pg.screenshot(path=f"{SHOT}/06b_case_summary.png")
    pg.keyboard.press("Escape")
    # map zoom
    pg.click('[data-dtab="map"]')
    check("map zooms to the selected area", wait_for(lambda: "Zoomed to Mohammadpur" in pg.locator("#map-focus").inner_text(), 5) is not None,
          pg.locator("#map-focus").inner_text())
    pg.click('#queue .card[data-dma="DMA-MDP-007"]')
    check("choosing another area re-zooms the map to it", wait_for(lambda: "Zoomed to Mirpur" in pg.locator("#map-focus").inner_text(), 5) is not None)
    pg.click("#map-all")
    check("'Show all areas' zooms out", wait_for(lambda: "all areas" in pg.locator("#map-focus").inner_text(), 3) is not None)
    pg.screenshot(path=f"{SHOT}/06c_map.png")
    pg.click('[data-dtab="summary"]')
    # case board
    pg.click('[data-view="cases"]')
    check("Cases section lists every case from the database", wait_for(lambda: pg.locator("#cases-table tr[data-case]").count() == api("/api/cases/summary")["cases"]["open"], 5) is not None)
    pg.click('[data-cf="resolved"]')
    check("filter: fixed but not closed", wait_for(lambda: pg.locator("#cases-table tr[data-case]").all_inner_texts() and all("CASE-WO-8831" in t for t in pg.locator("#cases-table tr[data-case]").all_inner_texts()), 4) is not None)
    pg.click('[data-cf="all"]'); pg.select_option("#cases-sort", "deadline"); pg.wait_for_timeout(600)
    ids = [r.get_attribute("data-case") for r in pg.locator("#cases-table tr[data-case]").all()]
    check("sort by deadline", ids == [r["case_id"] for r in api("/api/cases?filter=all&sort=deadline")], str(ids))
    pg.fill("#cases-search", "Jatrabari"); pg.wait_for_timeout(700)
    check("search cases", pg.locator("#cases-table tr[data-case]").count() == 1)
    pg.click("#cases-table tr[data-case]")
    check("clicking a row opens its summary", wait_for(lambda: "CASE-WO-9155" in pg.locator("#cp-title").inner_text(), 4) is not None)
    pg.keyboard.press("Escape"); pg.fill("#cases-search", "")
    pg.screenshot(path=f"{SHOT}/06d_cases.png")
    # crews and staff
    pg.click('[data-view="crews"]')
    check("Crews section shows every crew", wait_for(lambda: pg.locator(".crewcard").count() == 5, 5) is not None)
    sel = pg.locator('.crewcard[data-crew="CREW-D3"] select.member-st').first
    mid = sel.get_attribute("data-member"); sel.select_option("on_leave")
    check("changing a person's duty status is saved", wait_for(lambda: next(m for m in api("/api/staff") if m["member_id"] == mid)["duty_status"] == "on_leave", 5) is not None)
    n_staff = len(api("/api/staff"))
    pg.click("#btn-add-staff"); f = pg.locator("#staff-form")
    f.locator("[name=full_name]").fill("Test Technician"); f.locator("[name=crew_id]").select_option("CREW-N2"); f.locator("[name=role]").select_option("pipe_fitter")
    f.locator("button[type=submit]").click()
    check("adding a staff member is saved", wait_for(lambda: len(api("/api/staff")) == n_staff + 1, 5) is not None)
    pg.click('.crewcard[data-crew="CREW-D1"] [data-callin]')
    pg.fill("#modal-input", "Called in for overtime"); pg.click("#modal-ok")
    check("calling in an off-shift crew is saved", wait_for(lambda: next(c for c in api("/api/crews")["crews"] if c["crew_id"] == "CREW-D1")["shift"] == "extra", 5) is not None)
    pg.screenshot(path=f"{SHOT}/06e_crews.png", full_page=True)
    # activity log
    flushwait = wait_for(lambda: any(r["message"] and "Sending" not in r["message"] and r["kind"] == "click" and r["type"] == "change"
                                      for r in api("/api/activity-log?kind=click&limit=200")["rows"]), 8)
    pg.click('[data-view="log"]')
    check("Activity log shows rows from the database", wait_for(lambda: pg.locator("#log-table tbody tr").count() > 10, 5) is not None)
    log = api("/api/activity-log?limit=500")
    check("every kind is recorded: clicks, changes, saves, reads", all(log["counts"].get(k) for k in ("click", "event", "write", "read")), str(log["counts"]))
    check("the Assign click itself is in the database", any(r["kind"] == "click" and r["message"] == "Assign" for r in api("/api/activity-log?kind=click&limit=500")["rows"]))
    check("typed notes are not copied into the log", "Sending the night acoustic crew" not in json.dumps(api("/api/activity-log?limit=500")))
    pg.click('[data-lk="click"]'); pg.wait_for_timeout(600)
    check("log filter: clicks only", all(t.strip() == "Click" for t in pg.locator("#log-table tbody td:nth-child(2)").all_inner_texts()))
    pg.screenshot(path=f"{SHOT}/06f_log.png")
    pg.click('[data-view="desk"]')
    check("back to the desk", wait_for(lambda: pg.locator("#v-desk").is_visible(), 3) is not None)

    # ---------------- 11. real crash of the intelligence service (no clicks)
    subprocess.run(["pkill", "-f", "intel.service"])
    dt = wait_for(lambda: "Backup ranking" in pill(), 15)
    check("real intel crash appears on screen without any click", dt is not None, f"{dt:.1f}s" if dt else "timeout")
    pg.screenshot(path=f"{SHOT}/07_real_crash.png")
    subprocess.Popen([sys.executable, "-m", "intel.service"], cwd=REPO, env={**os.environ, "PORT": "8001"},
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    dt = wait_for(lambda: "All systems normal" in pill() or "out of date" in pill(), 20)
    check("real intel recovery appears on screen without any click", dt is not None, f"{dt:.1f}s" if dt else "timeout")
    story = lambda: " ".join(pg.locator("#activity li").all_inner_texts()[:10])
    check("activity feed tells the story (lost / back)", wait_for(lambda: "backup ranking" in story() and "is back" in story(), 5) is not None, story()[:200])

    # ---------------- 12. API restart while the page stays open
    PHASE["outage"] = True                                 # network errors are expected while the API is down
    subprocess.run(["pkill", "-f", "app.main"])
    dt = wait_for(lambda: "Live" not in pg.locator("#live").inner_text(), 10)
    check("screen notices the API went away", dt is not None, pg.locator("#live").inner_text())
    subprocess.Popen([sys.executable, "-m", "app.main"], cwd=REPO, env={**os.environ, "INTEL_URL": "http://127.0.0.1:8001"},
                     stdout=open("/tmp/api2.log", "w"), stderr=subprocess.STDOUT)
    dt = wait_for(lambda: "Live" in pg.locator("#live").inner_text() and pg.locator("#queue .card").count() == 8, 25)
    check("screen reconnects by itself after the API restarts", dt is not None, f"{dt:.1f}s" if dt else pg.locator("#live").inner_text())
    pg.click("#btn-demo"); pg.click('[data-replay="A"]')
    PHASE["outage"] = False
    check("live updates work again after reconnect", wait_for(lambda: any("Scenario A loaded" in a for a in pg.locator("#activity li").all_inner_texts()), 8) is not None)
    pg.keyboard.press("Escape")

    # ---------------- 13. data log, keyboard, status details
    pg.click("#datalog summary")
    for t in ("rejections", "batches", "runs"):
        pg.click(f'[data-tab="{t}"]'); pg.wait_for_timeout(500)
        check(f"data log '{t}' shows rows", pg.locator("#oplog table tr").count() > 1 or t == "rejections", f"{pg.locator('#oplog table tr').count()} rows")
    pg.click("#status-pill")
    check("status pill reveals technical details", pg.locator("#status-details").is_visible() and "Circuit breaker" in pg.locator("#status-details").inner_text())
    pg.click("#status-pill")
    pg.locator("#queue .card").nth(2).focus(); pg.keyboard.press("Enter"); pg.wait_for_timeout(600)
    check("keyboard: Enter on a card opens it", pg.locator("#queue .card").nth(2).get_attribute("aria-pressed") == "true")

    # ---------------- 14. random clicking spree
    import random
    random.seed(7)
    clickables = ["#queue .card", "[data-dtab]", "[data-filter]", "#g-top", "#g-attention", "[data-lang]", "#status-pill", "#btn-help"]
    for _ in range(60):
        sel = random.choice(clickables)
        loc = pg.locator(sel)
        if loc.count():
            try:
                loc.nth(random.randrange(loc.count())).click(timeout=1500, force=True)
            except Exception:
                pass
        pg.wait_for_timeout(random.choice([0, 20, 80]))
    pg.wait_for_timeout(1500)
    pg.click('[data-lang="en"]'); pg.wait_for_timeout(500)          # the spree may have switched the language
    check("random clicking spree leaves a working screen", pg.locator("#queue .card").count() > 0 and len(pg.locator("#detail").inner_text() or pg.locator("#map").inner_text()) > 10)

    # ---------------- 14a. data history: every stored row, real and generated
    pg.click('[data-view="data"]')
    tot = api("/api/data/metrics")
    check("Data history shows every meter reading from the database", wait_for(lambda: pg.locator("#data-table tbody tr").count() == tot["shown"], 6) is not None,
          f"{pg.locator('#data-table tbody tr').count()} rows vs {tot['shown']}")
    check("history goes back weeks before the real data", tot["first"][:10] <= "2025-10-15" and tot["generated"] > 300, f"{tot['first']} · {tot['generated']} generated")
    pg.click('[data-ds="generated"]'); pg.wait_for_timeout(800)
    tags = set(pg.locator("#data-table .src-tag").all_inner_texts())
    check("filter: generated rows only, each labelled", tags == {"Generated"}, str(tags))
    pg.click('[data-ds="real"]'); pg.wait_for_timeout(800)
    check("filter: real rows only", set(pg.locator("#data-table .src-tag").all_inner_texts()) == {"Real"})
    pg.click('[data-ds="all"]'); pg.click('[data-dk="reports"]'); pg.wait_for_timeout(800)
    check("complaints history listed", pg.locator("#data-table tbody tr").count() == api("/api/data/reports")["shown"])
    pg.click('[data-dk="pressure"]'); pg.wait_for_timeout(800)
    check("pressure-event history listed", pg.locator("#data-table tbody tr").count() == api("/api/data/pressure")["shown"])
    pg.click('[data-dk="metrics"]'); pg.select_option("#data-dma", "DMA-MDP-007"); pg.wait_for_timeout(800)
    check("filter by area", pg.locator("#data-table tbody tr").count() == api("/api/data/metrics?dma=DMA-MDP-007")["shown"] and pg.locator("#data-chart svg.chart").count() == 1)
    pg.select_option("#data-dma", "")

    # ---------------- 14b. overview charts are live, clickable; dark mode everywhere
    pg.click('[data-view="overview"]'); pg.wait_for_timeout(800)
    before = pg.locator("#ov-prio").inner_text()
    api("/api/scenarios/C/replay", {})
    check("overview charts change by themselves when data changes", wait_for(lambda: pg.locator("#ov-prio").inner_text() != before, 8) is not None)
    clicks0 = sum(m["by"]["click"] for m in api("/api/analytics")["activity"]["minutes"])
    pg.locator("#ov-prio .bar-g[data-act]").nth(1).click()
    check("clicking a bar opens that area on the desk", wait_for(lambda: pg.locator("#v-desk").is_visible() and pg.locator("#queue .card.sel").count() == 1, 4) is not None)
    check("operator-activity chart counts the clicks", wait_for(lambda: sum(m["by"]["click"] for m in api("/api/analytics")["activity"]["minutes"]) > clicks0, 6) is not None)
    pg.click('[data-view="overview"]'); pg.locator("#ov-cases .legend li[data-act]").first.click()
    check("clicking a donut legend entry filters the cases", wait_for(lambda: pg.locator("#v-cases").is_visible() and pg.locator("#cases-chips button.sel").count() == 1, 4) is not None)
    pg.mouse.move(10, 10)
    pg.locator("#cases-deadlines .bar-g").first.hover()
    check("chart tooltips appear on hover", wait_for(lambda: pg.locator("#tip.on").count() == 1, 3) is not None)
    pg.click("#btn-theme")
    check("dark mode switches on", pg.evaluate("document.documentElement.dataset.theme") == "dark")
    pg.reload(); pg.wait_for_timeout(1500)
    check("dark mode is remembered after reload", pg.evaluate("document.documentElement.dataset.theme") == "dark")
    AUDIT = """() => {
      const hex = (s) => { const m = s.match(/rgba?\\(([^)]+)\\)/); if (!m) return null; const p = m[1].split(/[ ,\\/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; };
      const lum = (c) => { const f = (v) => { v /= 255; return v <= .03928 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4); }; return .2126 * f(c[0]) + .7152 * f(c[1]) + .0722 * f(c[2]); };
      const base = hex(getComputedStyle(document.body).backgroundColor);
      const bgOf = (el) => { const layers = []; for (let e = el; e; e = e.parentElement) { const cs = getComputedStyle(e); if (cs.backgroundImage !== "none" && !e.classList.contains("bg-orbs")) return null; const c = hex(cs.backgroundColor); if (c && c[3] > 0) { layers.push(c); if (c[3] >= .999) break; } }
        let out = base.slice(0, 3); for (let i = layers.length - 1; i >= 0; i--) { const c = layers[i]; out = out.map((v, k) => c[k] * c[3] + v * (1 - c[3])); } return out; };
      const bad = []; let n = 0;
      for (const el of document.querySelectorAll("body *")) {
        if (!el.offsetParent || el.closest("svg,#tip,.toasts,.leaflet-container,option")) continue;
        if (![...el.childNodes].some((t) => t.nodeType === 3 && t.textContent.trim())) continue;
        const cs = getComputedStyle(el); if (cs.visibility === "hidden" || +cs.opacity < .6) continue;
        let dis = false; for (let e = el; e; e = e.parentElement) { if (e.disabled || +getComputedStyle(e).opacity < .6) { dis = true; break; } } if (dis) continue;
        const bg = bgOf(el); if (!bg) continue;
        const fg = hex(cs.color); const f = fg.slice(0, 3).map((v, k) => fg[3] * v + (1 - fg[3]) * bg[k]);
        const a = lum(f), b = lum(bg), r = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
        const large = parseFloat(cs.fontSize) >= 24 || (parseFloat(cs.fontSize) >= 18.6 && +cs.fontWeight >= 700);
        n++; if (r < (large ? 3 : 4.5)) bad.push(`${r.toFixed(2)} ${el.tagName.toLowerCase()}.${String(el.className).split(" ")[0]} "${el.textContent.trim().slice(0, 30)}"`);
      }
      return { n, bad: [...new Set(bad)] };
    }"""
    for theme in ("dark", "light"):
        if pg.evaluate("document.documentElement.dataset.theme") != theme:
            pg.click("#btn-theme"); pg.wait_for_timeout(500)
        for v in ("overview", "desk", "data", "cases", "crews", "log"):
            pg.click(f'[data-view="{v}"]'); pg.wait_for_timeout(1300)
            res = pg.evaluate(AUDIT)
            check(f"text contrast meets WCAG AA ({theme}, {v}: {res['n']} texts)", not res["bad"], "; ".join(res["bad"][:6]))
            pg.screenshot(path=f"{SHOT}/09_{theme}_{v}.png", full_page=True)
    pg.click('[data-view="desk"]')

    # ---------------- 15. smaller screens
    for w, h in ((1280, 800), (900, 900), (390, 844)):
        pg.set_viewport_size({"width": w, "height": h}); pg.wait_for_timeout(500)
        overflow = pg.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
        check(f"no sideways scrolling at {w}px wide", not overflow)
        pg.screenshot(path=f"{SHOT}/08_width_{w}.png", full_page=False)

    check("no JavaScript errors and no unexpected network errors", not errors, "; ".join(errors[:3]))
    print(f"(expected network errors while the API was deliberately killed: {len(neterr)})")
    b.close()

print(f"\nSUMMARY: {sum(r[1] for r in results)}/{len(results)} checks passed")
for n_, okk, info in results:
    if not okk:
        print("  FAILED:", n_, info)
