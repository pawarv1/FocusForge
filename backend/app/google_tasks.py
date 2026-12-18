import os
from pathlib import Path
from typing import Any, Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/tasks",
    "https://www.googleapis.com/auth/calendar.events",
]
BASE_DIR = Path(__file__).resolve().parent.parent
CREDENTIALS_PATH = BASE_DIR / "credentials.json"
TOKEN_PATH = BASE_DIR / "token.json"
REDIRECT_URI = "http://localhost:8000/api/auth/google/callback"

# Allow http://localhost during local development
os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")


def get_google_credentials() -> Optional[Credentials]:
    """Load saved credentials from token.json and refresh if expired."""
    if not TOKEN_PATH.exists():
        return None

    creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        TOKEN_PATH.write_text(creds.to_json())

    return creds if (creds and creds.valid) else None


def is_connected() -> bool:
    return get_google_credentials() is not None


def create_auth_flow(state: Optional[str] = None) -> Flow:
    if not CREDENTIALS_PATH.exists():
        raise FileNotFoundError(
            f"Missing {CREDENTIALS_PATH}. Download OAuth credentials.json into backend/."
        )
    flow = Flow.from_client_secrets_file(
        str(CREDENTIALS_PATH),
        scopes=SCOPES,
        state=state,
    )
    flow.redirect_uri = REDIRECT_URI
    return flow

_pending_flows: dict[str, Flow] = {}

def get_authorization_url() -> str:
    flow = create_auth_flow()
    auth_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    _pending_flows[state] = flow
    return auth_url

def exchange_code_for_token(code: str, state: Optional[str] = None) -> None:
    flow = _pending_flows.pop(state, None) if state else None
    if flow is None:
        flow = create_auth_flow()
    flow.fetch_token(code=code)
    TOKEN_PATH.write_text(flow.credentials.to_json())

def fetch_all_active_tasks() -> list[dict[str, Any]]:
    """Fetch all Google Task Lists and their incomplete tasks."""
    creds = get_google_credentials()
    if not creds:
        return []

    service = build("tasks", "v1", credentials=creds)
    lists_resp = service.tasklists().list(maxResults=50).execute()
    task_lists = lists_resp.get("items", [])

    merged_raw_tasks: list[dict[str, Any]] = []

    for task_list in task_lists:
        list_id = task_list["id"]
        list_title = task_list.get("title", "General")

        tasks_resp = (
            service.tasks()
            .list(
                tasklist=list_id,
                showCompleted=False,
                showHidden=False,
                maxResults=100,
            )
            .execute()
        )

        for item in tasks_resp.get("items", []):
            title = (item.get("title") or "").strip()
            if not title:
                continue

            # Google Tasks stores due dates as RFC 3339 strings ("YYYY-MM-DDT00:00:00.000Z")
            raw_due = item.get("due")
            due_date = raw_due[:10] if raw_due else None

            merged_raw_tasks.append(
                {
                    "google_task_id": item["id"],
                    "google_list_id": list_id,
                    "title": title,
                    "notes": item.get("notes") or None,
                    "category": list_title,
                    "due_date": due_date,
                    "status": item.get("status", "needsAction"),
                }
            )

    return merged_raw_tasks


def complete_google_task(google_list_id: str, google_task_id: str) -> None:
    """Mark a task as completed in Google Tasks."""
    creds = get_google_credentials()
    if not creds:
        raise RuntimeError("Google account is not connected.")

    service = build("tasks", "v1", credentials=creds)
    service.tasks().patch(
        tasklist=google_list_id,
        task=google_task_id,
        body={"status": "completed"},
    ).execute()