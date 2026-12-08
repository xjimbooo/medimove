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

The web app reads the API URL from `NEXT_PUBLIC_API_URL` (see `web/.env.example`). The API reads allowed origins from `CORS_ORIGINS` (comma-separated).
