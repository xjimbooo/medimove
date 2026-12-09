# MediMove

Hospital inventory management system (IMS) for ward consumables, built for AI NXT 2026. All data is made up for the demo. The plan is in [docs/PLAN.md](docs/PLAN.md).

## Structure

- `api/`: FastAPI, SQLAlchemy 2, Alembic migrations, PostgreSQL. Stock only changes through the ledger (`api/app/ledger.py`).
- `web/`: Next.js (App Router, TypeScript), plain CSS, lucide icons.
- `.env` (repo root, not committed): `DATABASE_URL`, `TEST_DATABASE_URL`.

## First-time setup (Windows)

PostgreSQL 17 runs locally as the `postgresql-17` service with databases `medimove` and `medimove_test`. Create `.env` in the repo root:

```
DATABASE_URL=postgresql+pg8000://postgres:<password>@localhost:5432/medimove
TEST_DATABASE_URL=postgresql+pg8000://postgres:<password>@localhost:5432/medimove_test
```

API (this PC's Application Control blocks compiled Python add-ons, so SQLAlchemy is installed as pure Python and the driver is pure-Python pg8000; run tools with `python -m`, not their `.exe` launchers):

```powershell
cd api
py -3.12 -m venv .venv
$env:DISABLE_SQLALCHEMY_CEXT = "1"
.venv\Scripts\python -m pip install --no-binary sqlalchemy -r requirements-dev.txt
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m app.seed
```

Web (`npm install` also copies Next.js's WebAssembly compiler into place, because the native one is blocked here):

```powershell
cd web
npm install
```

## Run

```powershell
api\.venv\Scripts\python -m uvicorn app.main:app --app-dir api --port 8000
```

(No `--reload`: on this PC the reloader crashes the API. Restart it after changing API code.)

```powershell
npm --prefix web run dev
```

Open http://localhost:3000. API docs: http://localhost:8000/docs. Phone screens (runner, nurse): http://localhost:3000/m. Screens update live over a WebSocket.

The phone camera needs HTTPS (or localhost), so on a phone over plain http the scanner offers typed codes and demo labels instead. Lift mode on the phone screens simulates no signal: scans wait on the phone and send, with their original time, when it is switched off.

## The 3-minute demo

Open the Dashboard as Supervisor. The **Demo controls** panel at the bottom has one button per situation:
**Restart story at 11 PM**, **+10 min**, **Ward B gets busy**, **Make Ward C busy**, **Make Ward A busy**,
**Planned bulk transfer**, **Runner: next scan** (stands in for the runner's phone) and **Make the run late**.
Approve suggestions from the **MediMove forecast** card. The full script is in [docs/DEMO.md](docs/DEMO.md).

Every button goes through the real API and ledger. The demo clock only moves forward and is saved, so it survives an API restart. Reports (with CSV) are on the Reports page.

## Reset demo data

```powershell
cd api
.venv\Scripts\python -m app.seed
```

Wipes the database and loads the demo catalogue (30 items, 8 locations, 3 suppliers), opening stock through the ledger, and 90 days of simulated usage.

## Tests

```powershell
cd api
.venv\Scripts\python -m pytest
```

Tests use `TEST_DATABASE_URL` only: they run the migrations, seed, and check the ledger rules and stock statuses.
