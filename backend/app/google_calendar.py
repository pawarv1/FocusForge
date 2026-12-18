from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from .config import settings
from .google_tasks import get_google_credentials

LOCAL_TZ = ZoneInfo("America/New_York")


def _round_up_15(dt: datetime) -> datetime:
    remainder = dt.minute % 15
    if remainder == 0 and dt.second == 0 and dt.microsecond == 0:
        return dt
    return (dt + timedelta(minutes=(15 - remainder))).replace(second=0, microsecond=0)


def get_todays_capacity_and_slots(min_slot_minutes: int = 25) -> dict:
    """Fetch today's events from primary + FocusForge calendars, next event, and free windows."""
    creds = get_google_credentials()
    service = build("calendar", "v3", credentials=creds)

    now = datetime.now(LOCAL_TZ)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = day_start + timedelta(days=1)
    workday_end = now.replace(hour=22, minute=0, second=0, microsecond=0)

    # Read from primary AND the dedicated FocusForge calendar (if different)
    focus_cal_id = settings.GOOGLE_CALENDAR_FOCUS_ID or "primary"
    calendar_ids = ["primary"] if focus_cal_id == "primary" else ["primary", focus_cal_id]

    busy_intervals: list[tuple[datetime, datetime]] = []
    upcoming_events: list[dict] = []

    for cal_id in calendar_ids:
        events_result = (
            service.events()
            .list(
                calendarId=cal_id,
                timeMin=day_start.isoformat(),
                timeMax=day_end.isoformat(),
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
        )

        for ev in events_result.get("items", []):
            # Skip all-day events and transparent ("Free") events from blocking time
            if "dateTime" not in ev.get("start", {}) or ev.get("transparency") == "transparent":
                continue

            ev_start = datetime.fromisoformat(ev["start"]["dateTime"]).astimezone(LOCAL_TZ)
            ev_end = datetime.fromisoformat(ev["end"]["dateTime"]).astimezone(LOCAL_TZ)
            busy_intervals.append((ev_start, ev_end))

            if ev_end > now:
                upcoming_events.append({
                    "id": ev["id"],
                    "title": ev.get("summary", "(Untitled)"),
                    "start": ev_start.isoformat(),
                    "end": ev_end.isoformat(),
                    "is_focus_block": (
                        cal_id == focus_cal_id and focus_cal_id != "primary"
                    ) or (
                        ev.get("extendedProperties", {})
                        .get("private", {})
                        .get("focusforge_category") == "TASK_FOCUS"
                    ),
                })

    # Sort upcoming events chronologically across both calendars
    upcoming_events.sort(key=lambda e: e["start"])

    # Merge overlapping busy intervals
    busy_intervals.sort(key=lambda pair: pair[0])
    merged_busy: list[tuple[datetime, datetime]] = []
    for start, end in busy_intervals:
        if not merged_busy or start > merged_busy[-1][1]:
            merged_busy.append((start, end))
        else:
            merged_busy[-1] = (merged_busy[-1][0], max(merged_busy[-1][1], end))

    # Compute open windows from now (rounded to 15m) until 10:00 PM
    cursor = _round_up_15(now)
    free_slots: list[dict] = []
    total_free_minutes = 0

    if cursor < workday_end:
        for b_start, b_end in merged_busy:
            if b_end <= cursor:
                continue
            if b_start >= workday_end:
                break
            if b_start > cursor:
                gap_mins = int((b_start - cursor).total_seconds() // 60)
                if gap_mins >= min_slot_minutes:
                    free_slots.append({
                        "start": cursor.isoformat(),
                        "end": b_start.isoformat(),
                        "minutes": gap_mins,
                    })
                    total_free_minutes += gap_mins
            cursor = max(cursor, _round_up_15(b_end))

        if cursor < workday_end:
            gap_mins = int((workday_end - cursor).total_seconds() // 60)
            if gap_mins >= min_slot_minutes:
                free_slots.append({
                    "start": cursor.isoformat(),
                    "end": workday_end.isoformat(),
                    "minutes": gap_mins,
                })
                total_free_minutes += gap_mins

    return {
        "next_event": upcoming_events[0] if upcoming_events else None,
        "free_slots": free_slots,
        "total_free_minutes": total_free_minutes,
    }


def create_focus_block_event(
    title: str,
    start_dt: datetime,
    duration_minutes: int,
    google_task_id: str,
    notes: Optional[str] = None,
) -> dict:
    creds = get_google_credentials()
    service = build("calendar", "v3", credentials=creds)
    focus_cal_id = settings.GOOGLE_CALENDAR_FOCUS_ID or "primary"

    if start_dt.tzinfo is None:
        start_dt = start_dt.replace(tzinfo=LOCAL_TZ)
    else:
        start_dt = start_dt.astimezone(LOCAL_TZ)

    end_dt = start_dt + timedelta(minutes=duration_minutes)

    event_body = {
        "summary": f"Focus: {title}",
        "description": notes or "Scheduled via FocusForge",
        "start": {"dateTime": start_dt.isoformat()},
        "end": {"dateTime": end_dt.isoformat()},
        "extendedProperties": {
            "private": {
                "focusforge_task_id": google_task_id,
                "focusforge_category": "TASK_FOCUS",
            }
        },
    }

    created = service.events().insert(calendarId=focus_cal_id, body=event_body).execute()
    return {
        "event_id": created["id"],
        "start": created["start"]["dateTime"],
        "end": created["end"]["dateTime"],
    }


def delete_focus_block_event(event_id: str) -> None:
    creds = get_google_credentials()
    service = build("calendar", "v3", credentials=creds)
    focus_cal_id = settings.GOOGLE_CALENDAR_FOCUS_ID or "primary"
    try:
        service.events().delete(calendarId=focus_cal_id, eventId=event_id).execute()
    except HttpError as exc:
        if exc.resp.status not in (404, 410):
            raise

def fetch_focus_block_events(days_back: int = 1, days_ahead: int = 14) -> dict[str, dict]:
    """Fetch scheduled FocusForge events keyed by Google Calendar event_id."""
    creds = get_google_credentials()
    service = build("calendar", "v3", credentials=creds)
    focus_cal_id = settings.GOOGLE_CALENDAR_FOCUS_ID or "primary"

    now = datetime.now(LOCAL_TZ)
    time_min = (now - timedelta(days=days_back)).isoformat()
    time_max = (now + timedelta(days=days_ahead)).isoformat()

    events_result = (
        service.events()
        .list(
            calendarId=focus_cal_id,
            timeMin=time_min,
            timeMax=time_max,
            singleEvents=True,
            showDeleted=False,
        )
        .execute()
    )

    events_by_id: dict[str, dict] = {}
    for ev in events_result.get("items", []):
        ev_id = ev.get("id")
        start_str = ev.get("start", {}).get("dateTime")
        end_str = ev.get("end", {}).get("dateTime")
        if not ev_id or not start_str or not end_str:
            continue

        start_dt = datetime.fromisoformat(start_str).astimezone(LOCAL_TZ)
        end_dt = datetime.fromisoformat(end_str).astimezone(LOCAL_TZ)
        duration_mins = max(1, int((end_dt - start_dt).total_seconds() // 60))

        events_by_id[ev_id] = {
            "start": start_dt,
            "end": end_dt,
            "duration_minutes": duration_mins,
        }

    return events_by_id