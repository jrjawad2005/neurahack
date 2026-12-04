# Live demo script (about 8 minutes)

Start: `docker compose up --build` (or double-click `start.bat`), open http://localhost:8000. Open **🧪 Demo controls**
→ **Reset demo…** → **Reset**. The top shows **● All systems normal** and **● Live**. Everything below updates on its
own; you never press refresh.

## 0. Orientation (45 s)
* **At a glance:** 3 areas need attention; most urgent **Mirpur-10 Block A** (DMA-MDP-007); **What to do now** says
  where to start, in one sentence.
* **Areas by risk:** each card has a plain verdict ("Likely leak, plus unusually high demand"), the next step, and
  separate badges for evidence strength and crew, so risk, evidence and feasibility are never mixed up.
* Click **Mohammadpur Beribadh** (DMA-GUL-014) → **Summary**: *Likely leak: several sources agree*, what you need to
  decide, the suggested next step, and the control-room message. **Why this rank** shows what supports, what goes
  against and what is unknown, the "how sure" bar, and the four priority factors.

## 0a. Overview and data history (1 min)
* The app opens on **Overview**: KPI tiles, most urgent area, estimated water lost, unbilled-water gauge, water balance
  (7/14/30 days), risk map, priority bars, cases and crews donuts, insights, complaints per day, operator activity. Click
  any bar, dot or slice to jump there. Switch **Dark mode** at the bottom of the sidebar.
* **Data history**: every stored reading, complaint and pressure event, marked *Real* (organisers) or *Generated*
  (our labelled history from 15 Oct 2025, needed for the 28-day baseline). Filter by source and area; download CSV.

## 0b. Cases, crews and the activity log (1.5 min)
* On Mohammadpur Beribadh press **Go to the case**: the **case summary** opens (step, deadline, who does it, crew on
  site, the area right now, full history). Under *Update this case* choose **Night Acoustic Crew 1 · free**, write a
  note, press **Assign**. **Crews free** drops from 1 to 0 at once and the card says *Crew on site*.
* **Map** tab: it is already zoomed to the chosen area; **Show all areas** zooms out.
* **📋 Cases**: filter chips (Open, No owner yet, Crew on site, Overdue, Closed…) with counts from the database; sort
  by priority or deadline; click a row for its summary.
* **👷 Crews & staff**: who is free, on a job or off shift; each person's duty status; *Call in for an extra shift*.
* Back in the case: **Mark as seen → Start work → Mark fixed**. The crew is free again (Crews free back to 1).
* **🧾 Activity log**: every click, change, save and read is in the database, with a CSV download.

## 1. Scenario B: flood of complaints, meters normal (2 min)
1. Demo controls → **B · Flood of complaints**. Live activity: *Scenario B loaded*, *Ranking updated*.
2. Click **Dhanmondi Rd 27 West** (DMA-DHN-003): *Many complaints, but meters look normal: check on site first*,
   **Needs a human check**, evidence **Weak**.
3. Card badge and **Why this rank → Citizen complaints**: **10 complaints → 2 separate incidents** (8 about no water,
   2 about low pressure): Bangla, Banglish and English copies grouped; p = 0.0013 is *how unusual the count is*,
   not the chance of a leak.
4. Meter data and pressure go against a leak; the "how sure" bar is mostly striped (unknown), so the policy says
   check on site first.
5. Switch **বাংলা**: the message explains 10 complaints → 2 incidents, not yet a confirmed leak, human review.
6. **Follow-up:** case CASE-WO-9100 (meter audit). Choose owner `nrw_analyst`, write a note, **Assign** → history.
7. Load **B** again: toast *already loaded: nothing new* (idempotent ingest).

## 2. Scenario C: sensors go stale (2 min)
1. **Reset demo**, then **C · Sensor goes stale**. Amber banner: *Some sensor data is out of date*.
2. **Mohammadpur Beribadh** (GUL-014): *Possible leak, but some sensor data is out of date*, badge *Pressure sensor
   stale*, evidence capped at **Moderate**, needs a human check.
3. **Mirpur-10 Block A** (MDP-007): *Pressure sensor offline*, evidence **Weak**. Dhanmondi stays live: degraded mode
   is per area.
4. **Readings** tab: data-quality warning *stale, estimated … (still active)*; the reading itself is kept unchanged
   with its original observation time. Sensor SNS-GUL-14A, last live 14:32 UTC.
5. Optional recovery: `POST /api/ingest/pressure_feed_status` with the sensor `live` at 19:00 closes the warning
   ("until …") and the area returns to live evidence, live on screen.

## 3. Failure demo: intelligence service down (1.5 min)
1. In a terminal: `docker compose stop intel` (or Demo controls → **Intelligence service offline**). Do not click
   anything: within about 1–2 s the top turns red, **Backup ranking in use**, banner *Intelligence service offline*,
   every card **Needs a human check**, Live activity *switched to the backup ranking*.
2. `docker compose start intel` (or **Stop the simulation** in the banner): within about a second the screen returns
   to normal by itself and Live activity says *Intelligence service is back*.
3. Optional: **Turn off complaint analysis** → amber banner, the gap is listed, everything needs a check;
   **Database offline** → *Database offline: read-only*, last good ranking kept. **Clear all problems** undoes all.

## 4. Close (30 s)
* **Bad data file** → Data log → *Rejected rows*: the 6 bad rows with reasons.
* Click the status pill for the technical details (circuit breaker, versions, run id). `/metrics`, `/ready`,
  `docs/LOADTEST.md` (0 errors at 50 users), `docs/VALIDATION.md` (17/17 synthetic leaks, 2 false-alarm days,
  32/32 rank-stability checks), `docs/TEST_REPORT.md`.
