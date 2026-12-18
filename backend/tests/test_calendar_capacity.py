from datetime import datetime
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import app.google_calendar as gc

LOCAL_TZ = ZoneInfo("America/New_York")
FIXED_NOW = datetime(2026, 12, 18, 10, 0, 0, tzinfo=LOCAL_TZ)


def _make_event(
    start_iso: str | None = None,
    end_iso: str | None = None,
    *,
    date_only: str | None = None,
    transparency: str = "opaque",
    event_id: str = "evt-1",
    summary: str = "Busy Block",
):
    if date_only:
        return {
            "id": f"allday-{date_only}",
            "summary": "All Day Event",
            "start": {"date": date_only},
            "end": {"date": date_only},
            "transparency": transparency,
        }
    return {
        "id": event_id,
        "summary": summary,
        "start": {"dateTime": start_iso},
        "end": {"dateTime": end_iso},
        "transparency": transparency,
    }


def _mock_calendar_service(events_by_cal: dict[str, list[dict]]):
    """Build a mock Google Calendar v3 service returning items per calendarId."""
    mock_service = MagicMock()

    def _list(calendarId, **kwargs):
        req = MagicMock()
        req.execute.return_value = {"items": events_by_cal.get(calendarId, [])}
        return req

    mock_service.events.return_value.list.side_effect = _list
    return mock_service


def _run_capacity(events_by_cal: dict[str, list[dict]], min_slot_minutes: int = 25, focus_cal_id: str = "focus-cal-id"):
    mock_service = _mock_calendar_service(events_by_cal)
    with (
        patch.object(gc, "get_google_credentials", return_value=MagicMock()),
        patch.object(gc, "build", return_value=mock_service),
        patch.object(gc.settings, "GOOGLE_CALENDAR_FOCUS_ID", focus_cal_id),
        patch.object(gc, "datetime", wraps=datetime) as mock_dt,
    ):
        mock_dt.now.return_value = FIXED_NOW
        return gc.get_todays_capacity_and_slots(min_slot_minutes=min_slot_minutes)


def test_empty_day_returns_single_open_slot_until_10pm():
    """An empty calendar returns a single free slot from 10:00 AM until 10:00 PM."""
    result = _run_capacity({"primary": [], "focus-cal-id": []})

    slots = result["free_slots"]
    assert len(slots) == 1
    assert "T10:00:00" in slots[0]["start"]
    assert "T22:00:00" in slots[0]["end"]
    assert slots[0]["minutes"] == 12 * 60
    assert result["total_free_minutes"] == 12 * 60
    assert result["next_event"] is None


def test_overlapping_events_across_primary_and_focus_merge_cleanly():
    """Overlapping busy blocks across primary and GOOGLE_CALENDAR_FOCUS_ID merge into one interval."""
    primary_events = [
        _make_event("2026-12-18T11:00:00-05:00", "2026-12-18T12:30:00-05:00", event_id="p-1"),
    ]
    focus_events = [
        _make_event("2026-12-18T12:00:00-05:00", "2026-12-18T13:00:00-05:00", event_id="f-1"),
    ]

    result = _run_capacity({"primary": primary_events, "focus-cal-id": focus_events})

    # Expected free slots: 10:00-11:00 (60m) and 13:00-22:00 (540m)
    slots = result["free_slots"]
    assert len(slots) == 2
    assert "T10:00:00" in slots[0]["start"] and "T11:00:00" in slots[0]["end"]
    assert "T13:00:00" in slots[1]["start"] and "T22:00:00" in slots[1]["end"]
    assert result["total_free_minutes"] == 60 + 540


def test_ignores_all_day_and_transparent_events():
    """All-day (date-only) and transparency='transparent' ('Free') events do not block capacity."""
    events = [
        _make_event(date_only="2026-12-18"),
        _make_event(
            "2026-12-18T14:00:00-05:00",
            "2026-12-18T16:00:00-05:00",
            transparency="transparent",
            event_id="free-1",
        ),
    ]

    result = _run_capacity({"primary": events, "focus-cal-id": []})

    assert len(result["free_slots"]) == 1
    assert result["total_free_minutes"] == 12 * 60


def test_filters_out_gaps_shorter_than_min_slot_minutes():
    """Gaps shorter than min_slot_minutes are dropped from free_slots."""
    events = [
        _make_event("2026-12-18T10:15:00-05:00", "2026-12-18T11:00:00-05:00", event_id="e-1"),  # 15m gap before
        _make_event("2026-12-18T11:15:00-05:00", "2026-12-18T12:00:00-05:00", event_id="e-2"),  # 15m gap between
    ]

    result = _run_capacity({"primary": events, "focus-cal-id": []}, min_slot_minutes=25)

    # Both 15m gaps are < 25m, so only 12:00-22:00 (600m) remains
    slots = result["free_slots"]
    assert len(slots) == 1
    assert "T12:00:00" in slots[0]["start"]
    assert "T22:00:00" in slots[0]["end"]
    assert result["total_free_minutes"] == 600