from datetime import datetime, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

from app.models import TaskEnrichmentModel

LOCAL_TZ = ZoneInfo("America/New_York")


def _seed_enriched_task(
    db_session,
    *,
    task_id: str = "task-123",
    list_id: str = "list-123",
    event_id: str | None = "evt-abc",
    start: datetime | None = datetime(2026, 12, 18, 14, 0, tzinfo=timezone.utc),
    estimated_minutes: int = 45,
):
    enrichment = TaskEnrichmentModel(
        google_task_id=task_id,
        google_list_id=list_id,
        google_calendar_event_id=event_id,
        assigned_block_start=start,
        estimated_minutes=estimated_minutes,
        priority="HIGH",
    )
    db_session.add(enrichment)
    db_session.commit()
    db_session.refresh(enrichment)
    return enrichment


def _raw_task(
    task_id: str = "task-123",
    list_id: str = "list-123",
    title: str = "Finish tests",
    status: str = "needsAction",
):
    """Matches the dict shape returned by app.google_tasks.fetch_all_active_tasks()."""
    return {
        "google_task_id": task_id,
        "google_list_id": list_id,
        "title": title,
        "notes": None,
        "category": "GENERAL",
        "due_date": None,
        "status": status,
    }


def _focus_event_map(
    event_id: str,
    start_dt: datetime,
    end_dt: datetime,
    duration_minutes: int,
) -> dict[str, dict]:
    """Matches the dict[event_id, {start, end, duration_minutes}] shape of fetch_focus_block_events."""
    return {
        event_id: {
            "start": start_dt,
            "end": end_dt,
            "duration_minutes": duration_minutes,
        }
    }


def test_drift_moved_event_updates_assigned_block_start(client, db_session):
    """Moving a Focus Block in Google Calendar updates assigned_block_start in SQLite."""
    _seed_enriched_task(db_session, task_id="task-123", event_id="evt-abc")

    moved_start = datetime(2026, 12, 18, 16, 30, tzinfo=timezone.utc)
    moved_end = datetime(2026, 12, 18, 17, 15, tzinfo=timezone.utc)
    events_map = _focus_event_map("evt-abc", moved_start.astimezone(LOCAL_TZ), moved_end.astimezone(LOCAL_TZ), 45)

    with (
        patch("app.main.is_connected", return_value=True),
        patch("app.main.fetch_all_active_tasks", return_value=[_raw_task("task-123")]),
        patch("app.main.fetch_focus_block_events", return_value=events_map),
    ):
        resp = client.get("/api/tasks")

    assert resp.status_code == 200
    db_session.expire_all()
    updated = db_session.query(TaskEnrichmentModel).filter_by(google_task_id="task-123").one()
    assert updated.assigned_block_start.replace(tzinfo=timezone.utc) == moved_start


def test_drift_resized_event_updates_estimated_minutes(client, db_session):
    """Resizing a Focus Block in Google Calendar updates estimated_minutes in SQLite."""
    _seed_enriched_task(db_session, task_id="task-123", event_id="evt-abc", estimated_minutes=45)

    start_dt = datetime(2026, 12, 18, 14, 0, tzinfo=timezone.utc).astimezone(LOCAL_TZ)
    end_dt = datetime(2026, 12, 18, 15, 30, tzinfo=timezone.utc).astimezone(LOCAL_TZ)
    events_map = _focus_event_map("evt-abc", start_dt, end_dt, 90)

    with (
        patch("app.main.is_connected", return_value=True),
        patch("app.main.fetch_all_active_tasks", return_value=[_raw_task("task-123")]),
        patch("app.main.fetch_focus_block_events", return_value=events_map),
    ):
        resp = client.get("/api/tasks")

    assert resp.status_code == 200
    db_session.expire_all()
    updated = db_session.query(TaskEnrichmentModel).filter_by(google_task_id="task-123").one()
    assert updated.estimated_minutes == 90


def test_drift_deleted_event_clears_block_and_event_id(client, db_session):
    """Deleting a Focus Block in Google Calendar clears both assigned_block_start and google_calendar_event_id."""
    _seed_enriched_task(db_session, task_id="task-123", event_id="evt-abc")

    with (
        patch("app.main.is_connected", return_value=True),
        patch("app.main.fetch_all_active_tasks", return_value=[_raw_task("task-123")]),
        patch("app.main.fetch_focus_block_events", return_value={}),
    ):
        resp = client.get("/api/tasks")

    assert resp.status_code == 200
    db_session.expire_all()
    updated = db_session.query(TaskEnrichmentModel).filter_by(google_task_id="task-123").one()
    assert updated.assigned_block_start is None
    assert updated.google_calendar_event_id is None


def test_external_completion_self_heal_deletes_orphaned_block(client, db_session):
    """A task completed outside FocusForge (absent from fetch_all_active_tasks) deletes its orphaned Focus Block."""
    _seed_enriched_task(db_session, task_id="task-123", event_id="evt-orphan")

    with (
        patch("app.main.is_connected", return_value=True),
        patch("app.main.fetch_all_active_tasks", return_value=[]),
        patch("app.main.delete_focus_block_event") as mock_delete,
    ):
        resp = client.get("/api/tasks")

    assert resp.status_code == 200
    mock_delete.assert_called_once_with("evt-orphan")

    db_session.expire_all()
    updated = db_session.query(TaskEnrichmentModel).filter_by(google_task_id="task-123").one()
    assert updated.assigned_block_start is None
    assert updated.google_calendar_event_id is None


def test_schedule_deletes_prior_block_and_creates_new_one(client, db_session):
    """POST /api/tasks/{id}/schedule deletes any existing block before creating the new one."""
    _seed_enriched_task(db_session, task_id="task-123", event_id="evt-old")

    new_start = "2026-12-18T18:00:00+00:00"
    created_payload = {
        "event_id": "evt-new",
        "start": new_start,
        "end": "2026-12-18T19:00:00+00:00",
    }

    with (
        patch("app.main.delete_focus_block_event") as mock_delete,
        patch("app.main.create_focus_block_event", return_value=created_payload) as mock_create,
    ):
        resp = client.post(
            "/api/tasks/task-123/schedule",
            json={
                "start_time": new_start,
                "duration_minutes": 60,
                "google_list_id": "list-123",
                "title": "Finish tests",
            },
        )

    assert resp.status_code == 200
    mock_delete.assert_called_once_with("evt-old")
    mock_create.assert_called_once()

    db_session.expire_all()
    updated = db_session.query(TaskEnrichmentModel).filter_by(google_task_id="task-123").one()
    assert updated.google_calendar_event_id == "evt-new"


def test_unschedule_deletes_block_and_clears_sqlite(client, db_session):
    """DELETE /api/tasks/{id}/schedule deletes the calendar event and clears SQLite fields."""
    _seed_enriched_task(db_session, task_id="task-123", event_id="evt-to-delete")

    with patch("app.main.delete_focus_block_event") as mock_delete:
        resp = client.delete("/api/tasks/task-123/schedule")

    assert resp.status_code == 200
    mock_delete.assert_called_once_with("evt-to-delete")

    db_session.expire_all()
    updated = db_session.query(TaskEnrichmentModel).filter_by(google_task_id="task-123").one()
    assert updated.assigned_block_start is None
    assert updated.google_calendar_event_id is None