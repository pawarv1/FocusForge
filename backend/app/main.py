from datetime import datetime, time, timedelta, timezone
from fastapi import FastAPI, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import Optional
from pydantic import BaseModel

from app.config import settings
from app.security import setup_security_middleware
from app.database import Base, engine, get_db
from app.models import (
    TaskEnrichmentModel,
    MicroStepModel,
    PriorityEnum,
    FocusSessionModel,
    SessionModeEnum,
)
from app.schemas import (
    TaskEnrichmentUpdate,
    UnifiedTaskResponse,
    MicroStepCreate,
    MicroStepUpdate,
    MicroStepResponse,
    FocusSessionCreate,
    FocusSessionUpdate,
    FocusSessionResponse,
    DailyAnalyticsResponse,
    WeeklyAnalyticsResponse,
    DailyFocusItem,
)
from app.google_tasks import (
    complete_google_task,
    exchange_code_for_token,
    fetch_all_active_tasks,
    get_authorization_url,
    is_connected,
)

from app.google_calendar import (
    get_todays_capacity_and_slots,
    create_focus_block_event,
    delete_focus_block_event,
    fetch_focus_block_events,
)

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title=settings.APP_NAME,
    debug=settings.DEBUG,
)

setup_security_middleware(app)


# -------------------------------------------------------------------
# Helpers (UTC Normalization & Lazy Enrichment)
# -------------------------------------------------------------------

def _to_naive_utc(dt: datetime) -> datetime:
    """Normalize aware or naive local datetimes into naive UTC for SQLite storage."""
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    local_tz = datetime.now().astimezone().tzinfo
    return dt.replace(tzinfo=local_tz).astimezone(timezone.utc).replace(tzinfo=None)


def _utc_to_local_date_str(dt: datetime) -> str:
    """Convert a stored naive UTC datetime into a local 'YYYY-MM-DD' string."""
    aware_utc = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
    return aware_utc.astimezone().strftime("%Y-%m-%d")


def _get_or_create_enrichment(
    db: Session,
    google_task_id: str,
    google_list_id: str = "default",
) -> TaskEnrichmentModel:
    """Fetch existing enrichment row or lazily create one on first mutation."""
    enrichment = (
        db.query(TaskEnrichmentModel)
        .filter(TaskEnrichmentModel.google_task_id == google_task_id)
        .first()
    )
    if not enrichment:
        enrichment = TaskEnrichmentModel(
            google_task_id=google_task_id,
            google_list_id=google_list_id,
        )
        db.add(enrichment)
        db.flush()
    elif google_list_id != "default" and enrichment.google_list_id != google_list_id:
        enrichment.google_list_id = google_list_id
    return enrichment

# -------------------------------------------------------------------
# Auth Endpoints
# -------------------------------------------------------------------

@app.get("/api/auth/google/status")
def google_auth_status():
    return {"connected": is_connected()}


@app.get("/api/auth/google/login")
def google_auth_login():
    auth_url = get_authorization_url()
    return RedirectResponse(url=auth_url)


@app.get("/api/auth/google/callback")
def google_auth_callback(code: str, state: Optional[str] = None):
    exchange_code_for_token(code, state=state)
    return RedirectResponse(url="http://localhost:5173")

# -------------------------------------------------------------------
# Google Calendar Endpoints (OAuth 2.0 Capacity & Time-Blocking)
# -------------------------------------------------------------------

class ScheduleTaskRequest(BaseModel):
    start_time: datetime
    duration_minutes: Optional[int] = None
    google_list_id: str = "default"
    title: str
    notes: Optional[str] = None


@app.get("/api/calendar/capacity")
def get_calendar_capacity():
    if not is_connected():
        return {"next_event": None, "free_slots": [], "total_free_minutes": 0}
    return get_todays_capacity_and_slots()


@app.post("/api/tasks/{google_task_id}/schedule")
def schedule_task_block(
    google_task_id: str,
    payload: ScheduleTaskRequest,
    db: Session = Depends(get_db),
):
    enrichment = _get_or_create_enrichment(db, google_task_id, payload.google_list_id)
    duration = payload.duration_minutes or enrichment.estimated_minutes or 25

    if enrichment.google_calendar_event_id:
        delete_focus_block_event(enrichment.google_calendar_event_id)

    created = create_focus_block_event(
        title=payload.title,
        start_dt=payload.start_time,
        duration_minutes=duration,
        google_task_id=google_task_id,
        notes=payload.notes,
    )

    enrichment.assigned_block_start = _to_naive_utc(datetime.fromisoformat(created["start"]))
    enrichment.google_calendar_event_id = created["event_id"]
    db.commit()

    return {
        "google_task_id": google_task_id,
        "google_calendar_event_id": created["event_id"],
        "assigned_block_start": created["start"],
        "end": created["end"],
    }


@app.delete("/api/tasks/{google_task_id}/schedule")
def unschedule_task_block(
    google_task_id: str,
    db: Session = Depends(get_db),
):
    enrichment = (
        db.query(TaskEnrichmentModel)
        .filter(TaskEnrichmentModel.google_task_id == google_task_id)
        .first()
    )
    if enrichment:
        if enrichment.google_calendar_event_id:
            delete_focus_block_event(enrichment.google_calendar_event_id)
        enrichment.assigned_block_start = None
        enrichment.google_calendar_event_id = None
        db.commit()
    return {"google_task_id": google_task_id, "unscheduled": True}

# -------------------------------------------------------------------
# Focus Session, Analytics & Journal Endpoints
# -------------------------------------------------------------------

@app.post("/api/sessions", response_model=FocusSessionResponse, status_code=status.HTTP_201_CREATED)
def log_focus_session(session_in: FocusSessionCreate, db: Session = Depends(get_db)):
    """Log a completed work or break focus session with task metadata snapshot."""
    linked_task_id = None
    if session_in.google_task_id:
        enrichment = (
            db.query(TaskEnrichmentModel)
            .filter(TaskEnrichmentModel.google_task_id == session_in.google_task_id)
            .first()
        )
        if enrichment:
            linked_task_id = enrichment.google_task_id

    new_session = FocusSessionModel(
        google_task_id=linked_task_id,
        task_title=session_in.task_title.strip() if session_in.task_title else None,
        category_name=session_in.category_name.strip() if session_in.category_name else None,
        duration_minutes=session_in.duration_minutes,
        mode=session_in.mode,
        notes=session_in.notes.strip() if session_in.notes else None,
        completed_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(new_session)
    db.commit()
    db.refresh(new_session)
    return new_session


@app.get("/api/sessions/analytics/today", response_model=DailyAnalyticsResponse)
def get_today_analytics(db: Session = Depends(get_db)):
    """Fetch aggregated focus stats for the current local day."""
    local_now = datetime.now().astimezone()
    utc_start = _to_naive_utc(datetime.combine(local_now.date(), time.min, tzinfo=local_now.tzinfo))
    utc_end = _to_naive_utc(datetime.combine(local_now.date(), time.max, tzinfo=local_now.tzinfo))

    total_minutes = (
        db.query(func.coalesce(func.sum(FocusSessionModel.duration_minutes), 0))
        .filter(
            FocusSessionModel.mode == SessionModeEnum.WORK,
            FocusSessionModel.completed_at >= utc_start,
            FocusSessionModel.completed_at <= utc_end,
        )
        .scalar()
    )

    work_count = (
        db.query(FocusSessionModel)
        .filter(
            FocusSessionModel.mode == SessionModeEnum.WORK,
            FocusSessionModel.completed_at >= utc_start,
            FocusSessionModel.completed_at <= utc_end,
        )
        .count()
    )

    break_count = (
        db.query(FocusSessionModel)
        .filter(
            FocusSessionModel.mode == SessionModeEnum.BREAK,
            FocusSessionModel.completed_at >= utc_start,
            FocusSessionModel.completed_at <= utc_end,
        )
        .count()
    )

    return DailyAnalyticsResponse(
        total_focus_minutes=total_minutes,
        completed_work_sessions=work_count,
        completed_break_sessions=break_count,
    )


@app.get("/api/sessions/analytics/weekly", response_model=WeeklyAnalyticsResponse)
def get_weekly_analytics(db: Session = Depends(get_db)):
    """Fetch focus minutes and session counts for each of the past 7 local days."""
    local_now = datetime.now().astimezone()
    today = local_now.date()
    seven_days_ago = today - timedelta(days=6)

    utc_start = _to_naive_utc(datetime.combine(seven_days_ago, time.min, tzinfo=local_now.tzinfo))
    utc_end = _to_naive_utc(datetime.combine(today, time.max, tzinfo=local_now.tzinfo))

    sessions = (
        db.query(FocusSessionModel)
        .filter(
            FocusSessionModel.mode == SessionModeEnum.WORK,
            FocusSessionModel.completed_at >= utc_start,
            FocusSessionModel.completed_at <= utc_end,
        )
        .all()
    )

    stats_by_date: dict[str, dict[str, int]] = {}
    for s in sessions:
        date_key = _utc_to_local_date_str(s.completed_at)
        bucket = stats_by_date.setdefault(date_key, {"minutes": 0, "count": 0})
        bucket["minutes"] += s.duration_minutes
        bucket["count"] += 1

    daily_history = []
    grand_total_minutes = 0

    for i in range(7):
        current_date = seven_days_ago + timedelta(days=i)
        date_str = current_date.strftime("%Y-%m-%d")
        day_label = current_date.strftime("%a")

        day_stats = stats_by_date.get(date_str, {"minutes": 0, "count": 0})
        grand_total_minutes += day_stats["minutes"]

        daily_history.append(
            DailyFocusItem(
                date=date_str,
                day_label=day_label,
                focus_minutes=day_stats["minutes"],
                session_count=day_stats["count"],
            )
        )

    return WeeklyAnalyticsResponse(
        daily_history=daily_history,
        total_weekly_minutes=grand_total_minutes,
    )


@app.get("/api/sessions/journal")
def get_journal_entries(db: Session = Depends(get_db)):
    """Fetch all focus session reflections sorted from newest to oldest."""
    sessions = (
        db.query(FocusSessionModel)
        .filter(FocusSessionModel.notes.isnot(None))
        .order_by(FocusSessionModel.completed_at.desc())
        .all()
    )

    return [
        {
            "id": s.id,
            "task_title": s.task_title,
            "task_category": s.category_name,
            "duration_minutes": s.duration_minutes,
            "completed_at": s.completed_at.replace(tzinfo=timezone.utc).isoformat()
            if s.completed_at
            else None,
            "notes": s.notes,
        }
        for s in sessions
    ]


@app.patch("/api/sessions/{session_id}", response_model=FocusSessionResponse)
def update_focus_session(
    session_id: int,
    session_in: FocusSessionUpdate,
    db: Session = Depends(get_db),
):
    """Update reflection notes on an existing focus session."""
    db_session = (
        db.query(FocusSessionModel)
        .filter(FocusSessionModel.id == session_id)
        .first()
    )
    if not db_session:
        raise HTTPException(status_code=404, detail="Focus session not found")

    db_session.notes = session_in.notes.strip() if session_in.notes else None
    db.commit()
    db.refresh(db_session)
    return db_session


# -------------------------------------------------------------------
# Task Sync & Enrichment Endpoints
# -------------------------------------------------------------------

@app.get("/api/tasks", response_model=list[UnifiedTaskResponse])
def get_tasks(db: Session = Depends(get_db)):
    if not is_connected():
        return []

    raw_tasks = fetch_all_active_tasks()
    enrichments = {
        e.google_task_id: e for e in db.query(TaskEnrichmentModel).all()
    }

    # Self-heal: unpin Top 3 slots if a task was completed or deleted externally in Google Tasks
    active_ids = {t["google_task_id"] for t in raw_tasks}
    stale_enrichments = [
        e for e in enrichments.values()
        if (e.is_top3 or e.assigned_block_start or e.google_calendar_event_id)
        and e.google_task_id not in active_ids
    ]
    if stale_enrichments:
        for e in stale_enrichments:
            if e.google_calendar_event_id:
                delete_focus_block_event(e.google_calendar_event_id)
            e.is_top3 = False
            e.previous_priority = None
            e.assigned_block_start = None
            e.google_calendar_event_id = None
        db.commit()

    # Two-way drift detection: reconcile moved or deleted Focus Blocks from Google Calendar
    scheduled_enrichments = [
        e for e in enrichments.values()
        if e.google_calendar_event_id and e.google_task_id in active_ids
    ]
    if scheduled_enrichments:
        live_events = fetch_focus_block_events()
        drift_changed = False

        for e in scheduled_enrichments:
            live = live_events.get(e.google_calendar_event_id)

            if live is None:
                # Event was deleted directly in Google Calendar
                e.assigned_block_start = None
                e.google_calendar_event_id = None
                drift_changed = True
            else:
                live_start_utc = _to_naive_utc(live["start"])
                if e.assigned_block_start != live_start_utc:
                    # Event was dragged/rescheduled in Google Calendar
                    e.assigned_block_start = live_start_utc
                    drift_changed = True

                # Optional: also sync if the user resized the block's duration in Calendar
                if e.estimated_minutes != live["duration_minutes"]:
                    e.estimated_minutes = live["duration_minutes"]
                    drift_changed = True

        if drift_changed:
            db.commit()

    unified: list[UnifiedTaskResponse] = []
    for t in raw_tasks:
        gid = t["google_task_id"]
        enr = enrichments.get(gid)

        unified.append(
            UnifiedTaskResponse(
                google_task_id=gid,
                google_list_id=t["google_list_id"],
                title=t["title"],
                notes=t["notes"],
                category=t["category"],
                due_date=t["due_date"],
                is_completed=t["status"] == "completed",
                priority=enr.priority if enr else PriorityEnum.UNASSIGNED,
                previous_priority=enr.previous_priority if enr else None,
                estimated_minutes=enr.estimated_minutes if enr else 25,
                is_top3=enr.is_top3 if enr else False,
                assigned_block_start=enr.assigned_block_start if enr else None,
                google_calendar_event_id=enr.google_calendar_event_id if enr else None,
                steps=enr.steps if enr else [],
            )
        )

    return unified


@app.patch("/api/tasks/{google_task_id}", response_model=TaskEnrichmentUpdate)
def update_task_enrichment(
    google_task_id: str,
    task_in: TaskEnrichmentUpdate,
    db: Session = Depends(get_db),
):
    """Update FocusForge-owned metadata (priority, estimated_minutes, assigned_block_start)."""
    enrichment = _get_or_create_enrichment(
        db,
        google_task_id=google_task_id,
        google_list_id=task_in.google_list_id or "default",
    )

    if task_in.priority is not None and task_in.priority != enrichment.priority:
        if enrichment.is_top3:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot change priority while task is pinned in Top 3 Today. Unpin it first.",
            )
        enrichment.priority = task_in.priority

    if "estimated_minutes" in task_in.model_fields_set:
        enrichment.estimated_minutes = task_in.estimated_minutes

    if "assigned_block_start" in task_in.model_fields_set:
        if task_in.assigned_block_start is not None:
            enrichment.assigned_block_start = _to_naive_utc(task_in.assigned_block_start)
        else:
            if enrichment.google_calendar_event_id:
                delete_focus_block_event(enrichment.google_calendar_event_id)
            enrichment.assigned_block_start = None
            enrichment.google_calendar_event_id = None

    db.commit()
    db.refresh(enrichment)
    return enrichment


@app.patch("/api/tasks/{google_task_id}/top3")
def toggle_top3_task(
    google_task_id: str,
    google_list_id: str = Query(default="default"),
    db: Session = Depends(get_db),
):
    """Toggle is_top3 status with max 3-item limit and priority elevation/reversion."""
    enrichment = _get_or_create_enrichment(db, google_task_id, google_list_id)

    if not enrichment.is_top3:
        top3_count = (
            db.query(TaskEnrichmentModel)
            .filter(TaskEnrichmentModel.is_top3 == True)
            .count()
        )
        if top3_count >= 3:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot pin more than 3 tasks to Top 3 Today.",
            )

        enrichment.previous_priority = enrichment.priority
        enrichment.priority = PriorityEnum.HIGH
        enrichment.is_top3 = True
    else:
        enrichment.priority = (
            enrichment.previous_priority
            if enrichment.previous_priority
            else PriorityEnum.UNASSIGNED
        )
        enrichment.previous_priority = None
        enrichment.is_top3 = False

    db.commit()
    db.refresh(enrichment)
    return {
        "google_task_id": enrichment.google_task_id,
        "priority": enrichment.priority,
        "previous_priority": enrichment.previous_priority,
        "is_top3": enrichment.is_top3,
    }

@app.patch("/api/tasks/{google_task_id}/complete")
def complete_task(
    google_task_id: str,
    google_list_id: str = Query(default="@default"),
    db: Session = Depends(get_db),
):
    """Mark task completed in Google Tasks and clean up local Top 3 / assigned block state."""
    complete_google_task(google_list_id=google_list_id, google_task_id=google_task_id)

    enrichment = (
        db.query(TaskEnrichmentModel)
        .filter(TaskEnrichmentModel.google_task_id == google_task_id)
        .first()
    )
    if enrichment:
        if enrichment.google_calendar_event_id:
            delete_focus_block_event(enrichment.google_calendar_event_id)
        enrichment.is_top3 = False
        enrichment.previous_priority = None
        enrichment.assigned_block_start = None
        enrichment.google_calendar_event_id = None
        db.commit()

    return {"google_task_id": google_task_id, "is_completed": True}

# -------------------------------------------------------------------
# Micro-Step Breakdown Endpoints
# -------------------------------------------------------------------

@app.post(
    "/api/tasks/{google_task_id}/steps",
    response_model=MicroStepResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_micro_step(
    google_task_id: str,
    step_in: MicroStepCreate,
    google_list_id: str = Query(default="default"),
    db: Session = Depends(get_db),
):
    """Add a broken-down micro-step to a Google Task."""
    _get_or_create_enrichment(db, google_task_id, google_list_id)
    db.commit()

    new_step = MicroStepModel(
        google_task_id=google_task_id,
        title=step_in.title.strip(),
        position=step_in.position,
    )
    db.add(new_step)
    db.commit()
    db.refresh(new_step)
    return new_step


@app.patch("/api/steps/{step_id}", response_model=MicroStepResponse)
def update_micro_step(
    step_id: int,
    step_in: MicroStepUpdate,
    db: Session = Depends(get_db),
):
    """Toggle completion, rename, or reorder a micro-step."""
    step = db.query(MicroStepModel).filter(MicroStepModel.id == step_id).first()
    if not step:
        raise HTTPException(status_code=404, detail="Micro-step not found")

    if step_in.title is not None:
        if not step_in.title.strip():
            raise HTTPException(status_code=400, detail="Step title cannot be empty")
        step.title = step_in.title.strip()

    if step_in.is_done is not None:
        step.is_done = step_in.is_done

    if step_in.position is not None:
        step.position = step_in.position

    db.commit()
    db.refresh(step)
    return step


@app.delete("/api/steps/{step_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_micro_step(step_id: int, db: Session = Depends(get_db)):
    """Remove a micro-step from a task breakdown."""
    step = db.query(MicroStepModel).filter(MicroStepModel.id == step_id).first()
    if not step:
        raise HTTPException(status_code=404, detail="Micro-step not found")

    db.delete(step)
    db.commit()
    return None