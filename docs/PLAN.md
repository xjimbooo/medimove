# MediMove: Hospital Inventory Management System (plan)

## 1. Goal

A hospital inventory management system (IMS) for ward consumables that behaves like a real one (proper records, flows and rules) and is demo-ready for AI NXT 2026 within one week.

- **For:** hackathon demo. All data is simulated; no connection to real hospital systems.
- **Items:** all ward consumables (IV sets, syringes, gloves, dressings, cannulas, catheters, masks, etc.), each tracked by batch/lot and expiry.
- **Locations:** central store, wards (A–D), theatre, ICU, emergency.
- **No login in v1:** a role switcher in the top bar (Storekeeper, Nurse, Runner, Supervisor, Admin). Every action still records who did it (role + name).
- **Story to keep:** Ward B runs short overnight while Ward C has stock that will expire; MediMove spots both and moves stock before it runs out or is wasted.

### Out of scope for v1
Login/passwords, medicines and controlled drugs, reusable equipment (pumps, wheelchairs), real SMS, integration with HIS/ERP or supplier systems, PDPA hardening and backups.

## 2. Users and what they do

| Role | Main screens | Key actions |
|---|---|---|
| **Storekeeper** | Store stock, receiving, purchase orders, picking | Receive deliveries (lot + expiry), print QR labels, pick ward top-ups, raise POs |
| **Nurse** (phone) | My ward shelf, record use, count, request | Scan/record use, count the shelf (or snap a photo), request items |
| **Runner** (phone) | My tasks | Accept task, scan out at source, scan in at destination (works offline) |
| **Supervisor** | Dashboard, approvals, alerts, reports | Approve/reject transfers and count adjustments, watch shortages, expiry and delays |
| **Admin** | Catalogue, locations, par levels, suppliers | Set up items, locations, min/par/max levels, suppliers |

## 3. Core rules (how a real IMS works)

1. **Every change is a movement.** Stock is never edited directly. Receive, issue, use, transfer out/in, adjust, count, dispose and return are rows in one movement ledger. Current stock is the sum of movements, kept in a balance table for speed.
2. **Batch and expiry on everything.** Stock is held per item + location + batch. Picking and use go earliest-expiry-first (FEFO).
3. **Nothing goes missing silently.** An item in transit has a last confirmed place and time. One missed scan shows "last seen", never "lost".
4. **A person approves the risky things.** Transfers MediMove proposes, count differences above a threshold, and disposals need a supervisor.
5. **Every action is audited:** what, from where to where, when, by whom, and why.

## 4. Data model (PostgreSQL)

| Table | Holds |
|---|---|
| `items` | SKU, name, category, unit (each/box), pack size, unit cost, barcode, active |
| `locations` | code, name, type (store / ward / theatre / icu / ed), map position |
| `suppliers` | name, contact, lead time (days) |
| `batches` | item, lot number, expiry date, supplier, received date |
| `stock_balances` | location + batch → quantity (kept in step with the ledger) |
| `movements` | type, item, batch, qty, from location, to location, reason, reference (PO / transfer / count), actor, time, device time (for offline scans) |
| `par_levels` | location + item → min, par, max, usage per day (typical) |
| `purchase_orders` + `po_lines` | supplier, status (draft → sent → partly received → closed), lines with qty ordered/received |
| `receipts` | goods received against a PO: batch, qty, expiry, received by |
| `transfers` | from, to, item, batch, qty, kind (top-up / rescue / request / planned), status (proposed → approved → picked/in transit → received; or rejected / withdrawn), reason, recommended by, approved by |
| `transfer_events` | scans and location updates for a transfer (scan out, heartbeat, scan in) |
| `stock_counts` + `count_lines` | location, counted by, expected vs counted, variance, status (open → submitted → approved) |
| `alerts` | kind (low stock, shortage forecast, expiry risk, delay, count variance), location, item, status, created/resolved |
| `notifications` | simulated SMS / in-app messages: to, body, sent at |
| `forecasts` | location + item → forecast run time, hourly/daily expected use, model used |
| `audit_log` | actor, role, action, entity, before/after, time |

## 5. Modules

### A. Core stock
- **Catalogue:** list, search, filter by category; item page shows stock everywhere, batches and expiry.
- **Stock by location:** like the reference dashboard table (quantity, status pills: Good / Low / Out / Expiring / Expired).
- **Receiving:** receive a delivery against a PO (or without one), enter lot + expiry, generate QR labels.
- **Issue and use:** store → ward issue; ward records use (scan or quick buttons).
- **Transfers:** ward ↔ ward, store → ward; full lifecycle with scans.
- **Stock count:** cycle count per location; variances above a threshold need supervisor approval.
- **Expiry management:** FEFO picking, "expiring in 30/60/90 days" list, quarantine expired stock, dispose with reason and cost.

### B. Replenishment
- **Par levels** per ward and item (min / par / max).
- **Low-stock alerts** when a ward drops below min.
- **Ward top-up:** each night, suggest store → ward top-ups to par; storekeeper picks, runner delivers.
- **Purchase orders:** suggest a PO when the central store will drop below min before the supplier's lead time; draft → send → receive.

### C. Scanning and mobile (PWA)
- **QR labels** for batches/boxes and for shelves/locations (printable sheet).
- **Phone screens:** Nurse (my ward, record use, count, request), Runner (tasks, scan out/in), Storekeeper (receive, pick).
- **Camera scanning** in the browser, with manual code entry as a fallback.
- **Offline queue:** scans saved on the phone and sent later with their original time ("the lift").
- **Live updates** over WebSocket to every screen.

### D. AI and reports
- **Demand forecast** per ward and item: a model trained on simulated usage history (night/day pattern, surges), with the simple rule (stock ÷ current use) as a fallback and comparison. Shown as "trained on simulated data". (Approach from commit `515c022`, `api/app/forecast.py`.)
- **Shortage prediction:** will this ward run out before its next top-up/delivery?
- **Expiry risk:** which batches will expire before they can be used.
- **Redistribution:** suggest moving stock from a ward that can safely spare it (and whose stock would otherwise expire) to one that will run short; checks donor safety and that the receiver can use it in time; falls back to the store.
- **Plain-language reason** for each suggestion (template first; Claude Haiku later if time allows).
- **Supervisor dashboard:** stat cards, alerts, approvals, live map, transfers, ESG scoreboard.
- **Reports:** stock value by location, usage by ward/item, expired/wasted (units and RM), stockouts, transfer times, forecast accuracy. CSV export.
- **ESG numbers:** sets rescued from expiry, waste avoided (kg, RM, placeholder rates), shortages avoided, every movement approved and logged.

### Demo tools
- **Simulator:** generates 90 days of usage history and runs the clock forward.
- **Demo controls:** restart, skip time, demand spike, busy ward, delay, planned bulk transfer, forecast switch (from the previous version).

## 6. Architecture

```
Phone (PWA)  ─┐                         ┌─ PostgreSQL
Browser      ─┼─ Next.js (web/) ── HTTP/WebSocket ── FastAPI (api/) ─┼─ forecast model (scikit-learn)
              │                         └─ scheduler: alerts, top-ups, forecasts
```

- **web/:** Next.js (App Router, TypeScript), plain CSS (no Tailwind: native binaries are blocked on this PC), lucide icons, PWA with an offline queue (IndexedDB).
- **api/:** FastAPI, SQLAlchemy 2, Alembic migrations, Pydantic schemas, WebSocket hub, APScheduler for nightly jobs, pytest.
- **Database:** PostgreSQL. Neither Docker nor PostgreSQL is installed on this PC; see decision 1 below.
- **Deploy:** Vercel (web) + Render or Railway (API) + Neon (Postgres), or Tencent Cloud if the event requires it.

## 7. One-week schedule

All four modules in one week is tight. Each day ends with something that works end to end; items marked *(stretch)* are dropped first if a day runs over.

| Day | Build | Done when |
|---|---|---|
| **1** | Repo setup, Postgres, schema + migrations, seed data (30 items, 8 locations, 3 suppliers, par levels), 90-day usage simulator, app shell with sidebar and role switcher | App opens; catalogue and stock tables show seeded data |
| **2** | Movement ledger and balances; stock by location; item page; receiving (with lot + expiry) and QR label sheet; issue and record use; adjustments | Receive a delivery, issue it to a ward, use some; ledger and balances agree |
| **3** | Transfers with full lifecycle; runner and nurse phone screens; camera QR scan + manual entry; offline queue; WebSocket live updates | A phone scan out/in updates the dashboard live, including after going offline |
| **4** | Par levels, low-stock alerts, nightly ward top-ups, store POs (draft → receive), stock counts with variance approval, expiry list + dispose | Ward drops below min → top-up suggested → picked → delivered; count variance approved |
| **5** | Forecast model + simple-rule fallback, shortage and expiry prediction, redistribution suggestions with approve/reject, simulated SMS | The Ward B / Ward C story runs on real ledger data |
| **6** | Supervisor dashboard, reports + CSV, ESG scoreboard, demo controls; *(stretch)* Claude Haiku explanations, shelf-photo count | Full 3-minute demo works start to finish |
| **7** | Tests on key rules, bug fixes, phone layout, deploy, demo script, backup video | Public links work; demo rehearsed |

## 8. Demo story (3 minutes)

1. Dashboard at 11 PM: all wards covered; Ward C has a batch expiring in 14 days.
2. Nurse Aina counts Ward B's IV sets on her phone: 40 left, use has jumped.
3. MediMove forecasts Ward B runs out before the 7 AM top-up, and that 32 of Ward C's sets will expire unused. It suggests moving them, with the reason and a donor safety check.
4. The supervisor approves; Runner Ravi gets the task, scans out at Ward C, goes into the lift (last seen, not lost), scans in at Ward B.
5. Both forecasts update; the ESG scoreboard shows sets rescued and the shortage avoided.
6. What-ifs for judges: busy Ward C (refused as donor), delay alert + SMS, planned bulk transfer not counted as demand, AI vs simple rule.

## 9. Decisions needed before Day 1

1. **Database for development:** (a) free cloud Postgres on Neon (you create the account, I set up the rest; also used for deployment), or (b) install PostgreSQL on this PC.
2. **Deploy target:** Vercel + Render + Neon, or Tencent Cloud (does the event require it?).
3. **Item list:** use a realistic made-up catalogue (default), or a list from the team.
4. **Team split:** who builds what (the old plan had Hazim on phone screens/scanning, Ahmad and Aiman on slides, testing and QR labels).
