# MediMove

Hospital inventory prototype for AI NXT 2026.

Reference: `team project.docx`, `Demo a hospital ward scenario.docx`, `architecture.png`.

## Structure

- `web/` — Next.js (App Router, TypeScript) front end, port 3000
- `api/` — FastAPI back end, port 8000

## First-time setup

```powershell
cd api
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
cd ..\web
npm install
```

`npm install` also copies Next.js's WebAssembly compiler into place (`web/scripts/link-swc-wasm.mjs`), because this PC blocks the native one. That's also why the scripts use `--webpack`.

## Run

Two terminals, from the repo root:

```powershell
api\.venv\Scripts\python -m uvicorn app.main:app --app-dir api --reload --port 8000
```

```powershell
npm --prefix web run dev
```

Open http://localhost:3000. The home page shows whether it can reach the API (`GET /health`). API docs: http://localhost:8000/docs.

## Supervisor dashboard

http://localhost:3000/dashboard — live over WebSocket (`/ws`). The API seeds `api/medimove.db` (SQLite) with the 11 PM demo story on first start.

Demo flow, using the demo controls at the bottom (they stand in for the nurse and runner phones):

1. **Reset**: all wards covered; Ward C has 32 sets that will expire unused.
2. **Spike Ward B**: 40 sets left at 8 an hour → runs out at 4 AM, 24 short before the 7 AM delivery. MediMove proposes moving 32 sets from Ward C.
3. **Approve** in the recommendation card.
4. **Scan out at Ward C** → in transit. **Enter the lift**, then **+10 min** → "Last seen: Level 3 lift", never "missing".
5. **Scan in at Ward B** → Ward B lasts until 8 AM, 32 sets rescued.

**Demo Controls** (below the story) add what-if scenarios: Restart story, Skip 5 minutes, Delay more than 15 minutes (delay alert + SMS), Make Ward C busy (refused as a donor, another ward is picked), Make Ward A busy (surge), Planned bulk transfer (20 sets to Theatre, not counted as demand), and Use simple rule / Use AI forecast. SMS are simulated and shown on the dashboard; nothing is sent.

**Forecast:** by default MediMove uses a gradient-boosting model (`api/app/forecast.py`, scikit-learn) trained when the API starts on 6 weeks of **simulated** ward usage (night/day pattern, surges that hold then ease). It predicts each ward's use hour by hour until the next delivery. The simple rule assumes the current rate continues; the story's 4:00 AM / 24 short numbers come from the simple rule. The dashboard shows both models' error on held-out simulated days.

The rules live in `api/app/engine.py`; `api/tests` pins the story numbers:

```powershell
api\.venv\Scripts\python -m pip install -r api\requirements-dev.txt
api\.venv\Scripts\python -m pytest api\tests
```

`web/public/sw.js` removes the service worker an older version of this app installed on localhost:3000. If a browser still shows stale pages, open the site once so it can clean itself up.

The web app reads the API URL from `NEXT_PUBLIC_API_URL` (see `web/.env.example`). The API reads allowed origins from `CORS_ORIGINS` (comma-separated).
