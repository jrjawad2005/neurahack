# Getting started (for complete beginners)

Everything runs on an ordinary laptop CPU. No GPU, no API keys and no internet are needed after the first install.

## What is running?
Two small Python programs ("services") start on your own computer:

| Program | Port | Job |
|---|---|---|
| `intel` | 8001 | the "brain": the three intelligence roles, fusion and ranking |
| `api` | 8000 | the database, the rules, and the web page you click on |

"Port 8000" just means the address **http://localhost:8000** in your browser. `localhost` = this computer.
If `intel` stops, `api` notices, switches to a simpler backup ranker and keeps working. That is part of the demo.

## Path A: no Docker (recommended for practice)

### Windows
1. Install **Python 3.12** from https://www.python.org/downloads/. On the first installer screen **tick "Add python.exe to PATH"**.
2. Right-click the downloaded zip → **Properties** → tick **Unblock** if you see it → OK. Then right-click → **Extract All**.
   Put it somewhere simple, e.g. `C:\nrw`.
3. Open the folder and **double-click `start.bat`**. A black window appears.
   * First time: it creates `.venv` and installs packages (1-3 minutes, needs internet).
   * Then your browser opens http://localhost:8000.
4. **Leave the black window open** while you use the platform. To stop: click the window, press **Ctrl+C**, answer `Y`.
5. To check everything works: double-click **`run_tests.bat`**. It must end with `ALL CHECKS PASSED`.

### macOS / Linux
1. Install Python 3.11+ (macOS: python.org installer or `brew install python@3.12`; Ubuntu: `sudo apt install python3 python3-venv`).
2. Unzip, open Terminal in the folder (`cd ~/Downloads/nrw`), then run `./start.sh`.
3. Tests: `./start.sh test`. Stop: Ctrl+C.

## Path B: Docker (the "official" reproducible deploy judges ask about)
1. Install **Docker Desktop** (https://www.docker.com/products/docker-desktop/), start it, and wait until it says *running*.
   On Windows it may ask to enable WSL 2 and restart: say yes.
2. Open PowerShell in the project folder (in File Explorer: click the address bar, type `powershell`, press Enter).
3. Run `docker compose up --build`. The first build takes several minutes. Then open http://localhost:8000.
4. Stop with Ctrl+C, then `docker compose down`. Fresh start (wipes the database): `docker compose down -v`.
5. Extras: `docker compose --profile monitoring up --build` adds Grafana at http://localhost:3000.
   Simulate a crash for the demo: `docker compose stop intel`, later `docker compose start intel`.

Don't run Path A and Path B at the same time: they use the same ports.

## Using the platform
The screen updates by itself (look for **● Live** at the top). You never need to press refresh.
1. **At a glance** (top strip) tells you how many areas need attention, the most urgent one, and **what to do now**.
2. **Areas by risk** (left): click an area. Each card says in plain words what is going on and what to do next.
3. **Summary** tab (middle): what you need to decide, the suggested next step and the message for the control room
   (switch **EN / বাংলা** at the top). **Why this rank** shows the evidence; **Readings** the meter data; **Map** the area.
4. **Follow-up** (right): choose an owner, write a short note (required), then **Assign** → **Mark as seen** →
   **Start work** → **Mark fixed** → **Close case**. Every step goes into the history.
5. **🧪 Demo controls** (top right): load a scenario (**B** = flood of complaints, **C** = sensor goes stale…), simulate a
   problem (intelligence offline, database offline, analysis switched off), **Clear all problems**, or **Reset demo**.
   Reset reloads the starting data *and* switches off every simulated problem.
6. **Live activity** (right) lists everything that happens; **Data log** under it shows rejected rows (try **Bad data
   file**), files received and ranking runs.
7. Full 8-minute demo script: `docs/DEMO.md`.

## Load test
Start the platform in one window, then in a second window run `.\start.ps1 -Mode load` (Windows PowerShell) or
`./start.sh load`. The results are written to `docs/LOADTEST.md`.

## Troubleshooting
| Message | Fix |
|---|---|
| `Python 3.11+ was not found` | Install Python 3.12 with "Add to PATH" ticked, then open a **new** window |
| Microsoft Store opens when you type `python` | Settings → Apps → Advanced app settings → App execution aliases → turn off `python.exe` / `python3.exe` |
| `running scripts is disabled on this system` | Use `start.bat`, or run `powershell -ExecutionPolicy Bypass -File .\start.ps1` |
| `Port 8000 is already in use` | Another copy is running: close its window, or `docker compose down` |
| Package install failed | Internet needed the first time. Retry; on a campus network try a phone hotspot |
| Page is blank or old | Press Ctrl+F5. Check http://localhost:8000/ready |
| Something odd after many replays | `.\start.ps1 -Mode reset` (or `./start.sh reset`), then start again |
| Need details | Read `var\api.err.log` / `var\intel.err.log` (Windows) or `var/api.log` (macOS/Linux) |
