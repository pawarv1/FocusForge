# Focus Forge

A full-stack productivity and task-management application that unifies **Google Tasks**, **Google Calendar OAuth 2.0 time-blocking**, a **Pomodoro focus timer**, and **post-session reflection journaling**.

Focus Forge enriches your existing Google Tasks locally in SQLite with priority tiers, Top 3 Today pinning, micro-step breakdowns, and estimated durations—while keeping scheduled Focus Blocks synchronized two-way with a dedicated Google Calendar.

---

## Features

* **Google Tasks Sync & Local Enrichment:** Pulls active tasks via OAuth 2.0 and layers on Focus Forge metadata (`priority`, `estimated_minutes`, `is_top3` with a 3-task cap and automatic priority elevation/reversion, and ordered `micro_steps`).
* **OAuth 2.0 Calendar Capacity & Time-Blocking:** Computes today's open work windows (rounded to 15-minute increments until 10:00 PM local time) across both your `primary` calendar and a dedicated Focus Forge calendar (`GOOGLE_CALENDAR_FOCUS_ID`), ignoring all-day and transparent ("Free") events.
* **Two-Way Calendar Drift Detection & Self-Healing:** Reconciles Focus Blocks on every `GET /api/tasks` sync:
  * **Moved** event in Google Calendar updates `assigned_block_start` in SQLite.
  * **Resized** event updates `estimated_minutes`.
  * **Deleted** event clears `assigned_block_start` and `google_calendar_event_id`.
  * **Externally completed task** in Google Tasks deletes its orphaned Focus Block and unpins Top 3 state.
* **Pomodoro Focus Timer:** Built-in work/break timer wired to Focus Blocks, featuring live `document.title` countdowns and Web Notifications.
* **Analytics & Reflection Journal:** Logs completed sessions with task snapshots, computes daily and 7-day rolling focus analytics, and stores reflection notes searchable in the Journal view.
* **UTC-Safe Serialization:** Normalizes stored datetimes to naive UTC in SQLite and explicitly serializes `+00:00` offsets via Pydantic `@field_serializer` so frontend timestamps never drift.

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React, TypeScript, Vite, Tailwind CSS, `pnpm` |
| **Backend** | Python 3.14, FastAPI, SQLAlchemy, Pydantic, SQLite |
| **Integrations** | Google Tasks API, Google Calendar API v3 (OAuth 2.0) |
| **Testing** | `pytest` (in-memory SQLite + `StaticPool`) |

---

## Repository Structure

~~~~text
.
├── start.sh                    # Start backend & frontend together with automatic cleanup on Ctrl+C
├── stop.sh                     # Terminate running servers & release ports 8000/5173
├── backend/
│   ├── app/
│   │   ├── main.py             # FastAPI routes, drift sync, self-healing logic
│   │   ├── config.py           # Environment configuration (settings)
│   │   ├── database.py         # SQLAlchemy engine & get_db dependency
│   │   ├── models.py           # TaskEnrichmentModel, MicroStepModel, FocusSessionModel
│   │   ├── schemas.py          # Pydantic request/response schemas & UTC serializers
│   │   ├── security.py         # CORS / security middleware
│   │   ├── google_tasks.py     # OAuth 2.0 credentials & Google Tasks API helpers
│   │   └── google_calendar.py  # Capacity slots, Focus Block CRUD & drift fetchers
│   ├── tests/
│   │   ├── conftest.py                 # In-memory SQLite + TestClient fixtures
│   │   ├── test_calendar_capacity.py   # Slot merging, filtering & min_slot_minutes
│   │   ├── test_tasks_and_drift_sync.py# Drift detection, self-heal & schedule routes
│   │   └── test_sessions_and_schemas.py# Micro-steps, sessions & UTC serialization
│   ├── pytest.ini
│   └── requirements.txt
└── frontend/
    ├── src/
    │   ├── components/         # PomodoroTimer, TaskListView, CalendarView, JournalView, JournalModal, etc.
    │   └── types/              # TypeScript Task, CalendarEvent & session models
    ├── package.json
    └── pnpm-lock.yaml
~~~~

---

## Getting Started

### Prerequisites

* **Python 3.14+**
* **Node.js 22+** and **`pnpm` 9+**
* A **Google Cloud project** with the **Google Tasks API** and **Google Calendar API** enabled, plus OAuth 2.0 Desktop/Web credentials.

### Initial Setup

#### 1. Backend
~~~~bash
cd backend
python -m venv venv
source venv/bin/activate      # On Windows: venv\Scripts\activate
pip install -r requirements.txt
~~~~

Create a `.env` file inside `backend/`:
~~~~env
APP_NAME=Focus Forge
DEBUG=true
GOOGLE_CALENDAR_FOCUS_ID=primary   # Replace with your dedicated FocusForge calendar ID
~~~~

#### 2. Frontend
~~~~bash
cd frontend
pnpm install
~~~~

### Quick Start & Stop (Recommended)

From the repository root, use the helper scripts to launch and shut down both servers:

~~~~bash
# Make executable (first time only)
chmod +x start.sh stop.sh

# Start FastAPI (port 8000) and Vite (port 5173) in the foreground
./start.sh

# Or from another terminal, cleanly stop both processes and free ports 8000 & 5173
./stop.sh
~~~~

Pressing **`Ctrl+C`** in the terminal running `./start.sh` also triggers its cleanup trap and releases ports `8000` and `5173` automatically.

* **Frontend:** `http://localhost:5173`
* **Backend API:** `http://localhost:8000`
* **Interactive API Docs:** `http://localhost:8000/docs`

Connect your Google account from the app (or visit `http://localhost:8000/api/auth/google/login`).

### Manual Start (Alternative)

~~~~bash
# Terminal 1 — Backend
cd backend && source venv/bin/activate && uvicorn app.main:app --reload --port 8000

# Terminal 2 — Frontend
cd frontend && pnpm run dev
~~~~

---

## API Overview

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/auth/google/status` | Check OAuth 2.0 connection status |
| `GET` | `/api/auth/google/login` | Start Google OAuth 2.0 flow |
| `GET` | `/api/auth/google/callback` | Exchange auth code for token |
| `GET` | `/api/calendar/capacity` | Today's next event, open free slots & total free minutes |
| `GET` | `/api/tasks` | Sync active Google Tasks, run self-heal & two-way drift detection |
| `PATCH` | `/api/tasks/{google_task_id}` | Update priority, estimated minutes, or assigned block start |
| `PATCH` | `/api/tasks/{google_task_id}/top3` | Toggle Top 3 Today pin (max 3, auto-elevates priority to `HIGH`) |
| `PATCH` | `/api/tasks/{google_task_id}/complete` | Complete task in Google Tasks and delete any Focus Block |
| `POST` | `/api/tasks/{google_task_id}/schedule` | Create/replace a Focus Block on Google Calendar |
| `DELETE` | `/api/tasks/{google_task_id}/schedule` | Unschedule and delete the Focus Block event |
| `POST` | `/api/tasks/{google_task_id}/steps` | Add a micro-step to a task (`201 Created`) |
| `PATCH` / `DELETE` | `/api/steps/{step_id}` | Update, toggle, reorder, or delete a micro-step |
| `POST` | `/api/sessions` | Log a completed work/break focus session (`201 Created`) |
| `PATCH` | `/api/sessions/{session_id}` | Update reflection notes on a session |
| `GET` | `/api/sessions/journal` | Fetch journal entries sorted newest to oldest |
| `GET` | `/api/sessions/analytics/today` | Daily focus minutes and session counts |
| `GET` | `/api/sessions/analytics/weekly` | Past 7 local days focus history |

---

## Running Tests & Checks

Run the backend test suite locally from `backend/`:

~~~~bash
pytest -v
~~~~

Run the frontend typecheck and production build from `frontend/`:

~~~~bash
pnpm exec tsc --noEmit
pnpm run build
~~~~
