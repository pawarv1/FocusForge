from datetime import datetime, timezone
from app.schemas import FocusSessionResponse, UnifiedTaskResponse
from app.models import PriorityEnum, SessionModeEnum


def test_completed_at_serializes_naive_sqlite_as_utc():
    naive_dt = datetime(2026, 12, 18, 16, 30, 0)
    session = FocusSessionResponse(
        id=1,
        google_task_id="task_123",
        task_title="Write pytest suite",
        category_name="Focus",
        duration_minutes=25,
        mode=SessionModeEnum.WORK,
        notes="Clean run",
        completed_at=naive_dt,
    )
    dumped = session.model_dump(mode="json")
    assert dumped["completed_at"].endswith("+00:00")


def test_assigned_block_start_serializes_naive_sqlite_as_utc():
    naive_dt = datetime(2026, 12, 18, 19, 0, 0)
    task = UnifiedTaskResponse(
        google_task_id="task_456",
        google_list_id="list_1",
        category="Dev",
        title="Ship tests",
        priority=PriorityEnum.HIGH,
        assigned_block_start=naive_dt,
    )
    dumped = task.model_dump(mode="json")
    assert dumped["assigned_block_start"].endswith("+00:00")


def test_create_session_and_reject_invalid_duration(client):
    bad = client.post("/api/sessions", json={"duration_minutes": 0})
    assert bad.status_code == 422

    res = client.post(
        "/api/sessions",
        json={
            "duration_minutes": 25,
            "google_task_id": "t1",
            "task_title": "Test Session",
            "category_name": "Dev",
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert body["duration_minutes"] == 25
    assert body["completed_at"].endswith("+00:00")