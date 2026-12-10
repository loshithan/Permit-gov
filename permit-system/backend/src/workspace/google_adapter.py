"""Live Google Workspace adapter (Drive, Docs, Sheets, Gmail, Calendar) via google-api-python-client.

Credentials: a service account with domain-wide delegation (GOOGLE_SERVICE_ACCOUNT_FILE +
GOOGLE_DELEGATED_USER) or pre-authorised OAuth credentials passed in by the caller.
All access stays behind WorkspacePort so RBAC and audit remain in the Orchestrator.
"""
from __future__ import annotations

import base64
import io
import os
from datetime import datetime, timedelta
from email.message import EmailMessage as MimeMessage
from typing import Any

from .port import EmailMessage, Slot, WorkspacePort

SCOPES = [
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/calendar",
]


class GoogleWorkspaceAdapter(WorkspacePort):
    def __init__(self, credentials: Any, root_folder_id: str | None = None, service_factory: Any = None):
        if service_factory is None:
            from googleapiclient.discovery import build

            def service_factory(name: str, version: str):  # type: ignore[misc]
                return build(name, version, credentials=credentials, cache_discovery=False)
        self._svc = service_factory
        self._root = root_folder_id
        self._sent: dict[str, str] = {}  # in-process idempotency cache; durable keys live in Notification

    @classmethod
    def from_env(cls) -> GoogleWorkspaceAdapter:
        from google.oauth2 import service_account

        creds = service_account.Credentials.from_service_account_file(
            os.environ["GOOGLE_SERVICE_ACCOUNT_FILE"], scopes=SCOPES)
        user = os.environ.get("GOOGLE_DELEGATED_USER")
        if user:
            creds = creds.with_subject(user)
        return cls(creds, os.environ.get("GOOGLE_DRIVE_ROOT_FOLDER_ID"))

    # ---- Drive ----
    def ensure_folder(self, path: str) -> str:
        drive = self._svc("drive", "v3")
        parent = self._root or "root"
        for part in [p for p in path.split("/") if p]:
            q = (f"name = '{part}' and '{parent}' in parents and "
                 "mimeType = 'application/vnd.google-apps.folder' and trashed = false")
            found = drive.files().list(q=q, fields="files(id)").execute().get("files", [])
            if found:
                parent = found[0]["id"]
            else:
                meta = {"name": part, "mimeType": "application/vnd.google-apps.folder", "parents": [parent]}
                parent = drive.files().create(body=meta, fields="id").execute()["id"]
        return parent

    def put_file(self, folder_id: str, name: str, data: bytes, mime: str) -> str:
        from googleapiclient.http import MediaIoBaseUpload

        media = MediaIoBaseUpload(io.BytesIO(data), mimetype=mime, resumable=False)
        meta = {"name": name, "parents": [folder_id]}
        return self._svc("drive", "v3").files().create(body=meta, media_body=media, fields="id").execute()["id"]

    def get_file(self, file_id: str) -> bytes:
        return self._svc("drive", "v3").files().get_media(fileId=file_id).execute()

    # ---- Docs ----
    def create_doc_draft(self, title: str, body: str, template_key: str) -> str:
        docs = self._svc("docs", "v1")
        doc_id = docs.documents().create(body={"title": f"DRAFT - {title}"}).execute()["documentId"]
        docs.documents().batchUpdate(documentId=doc_id, body={"requests": [
            {"insertText": {"location": {"index": 1}, "text": f"[DRAFT - {template_key}]\n\n{body}"}}]}).execute()
        return doc_id

    def read_doc(self, doc_id: str) -> str:
        doc = self._svc("docs", "v1").documents().get(documentId=doc_id).execute()
        parts = []
        for el in doc.get("body", {}).get("content", []):
            for run in el.get("paragraph", {}).get("elements", []):
                parts.append(run.get("textRun", {}).get("content", ""))
        return "".join(parts)

    # ---- Sheets ----
    def read_sheet(self, sheet_id: str, a1_range: str) -> list[list[str]]:
        res = self._svc("sheets", "v4").spreadsheets().values().get(spreadsheetId=sheet_id, range=a1_range).execute()
        return res.get("values", [])

    # ---- Gmail ----
    def send_email(self, msg: EmailMessage) -> str:
        if msg.idempotency_key and msg.idempotency_key in self._sent:
            return self._sent[msg.idempotency_key]
        m = MimeMessage()
        m["To"], m["Subject"] = msg.to, msg.subject
        m.set_content(msg.body)
        for fname, data, mime in msg.attachments:
            maintype, _, subtype = mime.partition("/")
            m.add_attachment(data, maintype=maintype, subtype=subtype or "octet-stream", filename=fname)
        raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
        mid = self._svc("gmail", "v1").users().messages().send(userId="me", body={"raw": raw}).execute()["id"]
        if msg.idempotency_key:
            self._sent[msg.idempotency_key] = mid
        return mid

    # ---- Calendar ----
    def find_slots(self, officer_email: str, earliest: datetime, count: int = 3) -> list[Slot]:
        cal = self._svc("calendar", "v3")
        end = earliest + timedelta(days=14)
        busy = cal.freebusy().query(body={"timeMin": earliest.isoformat(), "timeMax": end.isoformat(),
                                          "items": [{"id": officer_email}]}).execute()
        busy_ranges = [(b["start"], b["end"]) for b in busy["calendars"][officer_email].get("busy", [])]
        slots: list[Slot] = []
        cursor = earliest.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        while len(slots) < count and cursor < end:
            s, e = cursor, cursor + timedelta(hours=1)
            if 9 <= s.hour < 16 and s.weekday() < 5 and not any(
                    datetime.fromisoformat(b0.replace("Z", "+00:00")) < e and
                    datetime.fromisoformat(b1.replace("Z", "+00:00")) > s for b0, b1 in busy_ranges):
                slots.append(Slot(s, e))
            cursor += timedelta(hours=1)
        return slots

    def book_slot(self, officer_email: str, slot: Slot, title: str, description: str) -> str:
        body = {"summary": title, "description": description,
                "start": {"dateTime": slot.start.isoformat()}, "end": {"dateTime": slot.end.isoformat()},
                "attendees": [{"email": officer_email}]}
        return self._svc("calendar", "v3").events().insert(calendarId="primary", body=body).execute()["id"]
