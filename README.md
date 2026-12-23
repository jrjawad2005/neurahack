# Water Loss & Leak Prioritization Command Platform: Team Beyonders (NeuraHack 2026 Final)

A decision-support platform for a city water utility control room. It ingests DMA metrics, pressure events, work
orders and Bangla/English/Banglish citizen reports. **Three intelligence roles** (temporal NRW statistics,
hydraulic/operational rules, citizen NLP) feed one **evidence-fusion and policy layer**. It produces a ranked queue
that shows **risk, evidence strength and crew feasibility separately**, supports **human-owned, audited cases**, and
stays honest when feeds are stale or a model service fails. All data is synthetic.

![architecture](docs/architecture.png)

**Live:** [Leak Priority Desk (final round)](https://neurahack-seven.vercel.app) · [ScamShield BD (Round 1)](https://scamshield-bd-six.vercel.app), code in [`scamshield/`](scamshield/)

## 0. Easiest way (no Docker, no typing)
* **Windows:** install Python 3.12 from python.org (tick *Add python.exe to PATH*), then double-click **`start.bat`**.
  Tests: double-click **`run_tests.bat`**.
* **macOS / Linux:** `./start.sh` (tests: `./start.sh test`, load test: `./start.sh load`, fresh database: `./start.sh reset`).

The first run makes a private `.venv` and installs packages (needs internet once); later runs start in seconds and open
http://localhost:8000. Step-by-step beginner guide: [`docs/GETTING_STARTED.md`](docs/GETTING_STARTED.md).

## Deploy on Vercel
Import this repository at https://vercel.com/new, keep every default setting and press **Deploy**. No environment variables
are needed. `vercel.json` and `.python-version` hold the settings.

This is a demo deployment: the database sits in temporary storage, so cases and scenario changes can reset at any time, and
visitors served by different instances may see different data. For lasting data, use Docker on a normal server.

## 1. Run it (one command)
Prerequisites: Docker with Compose v2 (Docker Desktop on Windows/macOS, or docker-ce on Linux). No secrets needed.
```bash
docker compose up --build
```
* Operator UI: **http://localhost:8000**
* Health: http://localhost:8000/ready (database, intel service, breaker state, replay clock, last run)
* Metrics: http://localhost:8000/metrics (api) and http://localhost:8001/metrics (intel)
* With Prometheus and Grafana: `docker compose --profile monitoring up --build` → Grafana http://localhost:3000
  (anonymous viewer, dashboard "NRW Command Platform"), Prometheus http://localhost:9090

On first start the api loads the baseline automatically: `data/Data_Pack/samples/*` plus the labelled generated history in
`data/generated/`. Confirm with `/ready` → `"status": "ok"` and the UI header showing replay clock `2025-12-01T16:14:00Z`.

### Without Docker (fallback)
Python 3.11+:
```bash
pip install -r requirements.txt
python -m intel.service &                                   # intel on :8001
INTEL_URL=http://localhost:8001 python -m app.main          # api + UI on :8000
```
(Windows PowerShell: `$env:INTEL_URL="http://localhost:8001"; python -m app.main`). If `INTEL_URL` is empty, the api
runs the intelligence in-process.

## 2. Loading data and replaying scenarios
* **UI:** buttons A–E, Holdout, Invalid file and Reset in the top bar.
* **API:** `POST /api/scenarios/{A|B|C|D|E|H|INVALID}/replay`, `POST /api/scenarios/reset`.
* **Upload any file:** `curl -F file=@data/Data_Pack/samples/invalid_ingest.csv http://localhost:8000/api/ingest/dma_metrics`.
  Entities: `dma_metrics, citizen_reports, work_orders, pressure_events, dma_master, critical_sites, crews, landmark_gazetteer`.
  JSON is also accepted (`{"rows": [...]}`).
* Every replay bundle is applied in one transaction and produces exactly one new ranking run. Re-sending the same file
  is a no-op (`duplicate_batch`).
* **Use Reset before each demo scenario.** The replay clock only moves forward.

## 3. What to look at (pre-demo checklist mapping)
| Requirement | Where |
|---|---|
| ≥2 ingest source types | metrics, reports, work orders, pressure events, crews, sites, gazetteer, feed status JSON, WO update JSON |
| Invalid rows rejected + logged | "Invalid file" → 6/6 rejected with reasons (Operations log → Rejected rows; `GET /api/ingest/rejections`) |
| ≥3 intelligence roles | DMA detail: Role 1 Temporal NRW, Role 2 Hydraulic & operational, Role 3 Citizen NLP, each with evidence and limitations |
| Fusion on conflicting signals | Belief bar (Bel → Pl, hatched = unknown), conflict K, policy verdict; Scenario B |
| Ranked queue with visible factors | Factor bars (likelihood, magnitude, consequence, urgency) + exact contributions |
| ≥2 risk patterns with evidence | suspected physical loss, billing artifact, demand surge, persistent drift, gradual trend, report spike, pressure stress |
| Case owner, status, transitions | Case panel: assign → acknowledge → in progress → resolve/close or escalate; audit timeline; Audit CSV |
| Stale/missing data handled safely | Scenario C: per-DMA degraded mode, original timestamps kept, evidence capped, review required |
| Report flood without over-certainty | Scenario B: 10 reports → 2 distinct incidents (union-find) → verify first, review required, no leak verdict |
| Resilience | Fault injection (intel down, role off, DB down) or `docker compose stop intel`; breaker → fallback → recovery |
| Observability | `/ready`, `/metrics`, JSON logs (`docker compose logs -f api`), Grafana profile |
| Load test | `python loadtest/loadtest.py --base http://localhost:8000` → `docs/LOADTEST.md`; Locust: `docker compose --profile loadtest up` |
| Bangla alert | DMA detail → বাংলা |

## 4. Tests and validation
```bash
pip install -r requirements.txt
pytest -q                          # 55 tests: rule-level (every published formula), storage, intelligence, live API
python scripts/validate.py         # regenerates docs/VALIDATION.md
python scripts/generate_data.py    # regenerates the labelled history and validation sets (deterministic, seed 42)
python -m intel.ranker             # AHP matrix, weights, consistency ratio
```

Optional, for an offline demo laptop with a real map: `python scripts/vendor_leaflet.py` once while online (stores
Leaflet locally; tiles still need internet, otherwise markers show on a plain background).

**Framework note:** both services run on FastAPI when it is installed (it is in `requirements.txt`), otherwise on
plain Starlette with identical routes. `/api/version` says which one is running.

## 5. Documents
* `docs/ARCHITECTURE.md`: architecture, data flow, role contract, fusion maths, ranking, resilience
* `docs/DATA_NOTE.md`: how the history was extended, assumptions, limitations (required)
* `docs/RESPONSIBLE_DESIGN.md`: human-review boundaries, guardrails, false positives (required)
* `docs/VALIDATION.md`: evidence for the three roles and the end-to-end pipeline
* `docs/LOADTEST.md`: load-test method and results
* `docs/DEMO.md`: live demo script for scenarios B and C and the failure demo
* `docs/TEST_REPORT.md`: what was run, with which commands, and the observed results
* `docs/architecture.png`, `docs/screenshots/`

## 6. Layout
```
app/        api service: ingest.py, db.py, service.py (snapshot, breaker, fallback, runs), cases.py, explain.py,
            metrics.py, logs.py, main.py (routes), static/ (UI)
intel/      intelligence: temporal.py, hydraulic.py, citizen.py, fusion.py, ranker.py, pipeline.py, service.py (HTTP)
data/       Data_Pack (organisers, unchanged), generated/ (labelled history), validation/ (labelled test sets)
scripts/    generate_data.py, validate.py, vendor_leaflet.py      loadtest/  loadtest.py, locustfile.py      tests/  pytest suites
deploy/     prometheus + grafana provisioning  docker-compose.yml, Dockerfile, requirements.txt
```
