"""In-memory Workspace adapter for local dev and offline tests (WORKSPACE_MODE=mock)."""
from __future__ import annotations

import csv
import io
import itertools
import uuid
from datetime import timedelta

from .. import clock
from .port import EmailMessage, Slot, WorkspacePort


class MockWorkspace(WorkspacePort):
    def __init__(self) -> None:
        self.folders: dict[str, str] = {}
        self.files: dict[str, tuple[str, str, bytes, str]] = {}  # id -> (folder, name, data, mime)
        self.docs: dict[str, tuple[str, str, str]] = {}
        self.sheets: dict[str, list[list[str]]] = {}
        self.sent: list[EmailMessage] = []
        self._sent_by_key: dict[str, str] = {}
        self.events: list[dict] = []
        self.fail_next_send = False
        self._counter = itertools.count(1)

    def _id(self, prefix: str) -> str:
        return f"{prefix}-{next(self._counter)}-{uuid.uuid4().hex[:6]}"

    # Drive
    def ensure_folder(self, path: str) -> str:
        if path not in self.folders:
            self.folders[path] = self._id("folder")
        return self.folders[path]

    def put_file(self, folder_id: str, name: str, data: bytes, mime: str) -> str:
        fid = self._id("file")
        self.files[fid] = (folder_id, name, data, mime)
        return fid

    def get_file(self, file_id: str) -> bytes:
        return self.files[file_id][2]

    # Docs
    def create_doc_draft(self, title: str, body: str, template_key: str) -> str:
        did = self._id("doc")
        self.docs[did] = (title, body, template_key)
        return did

    def read_doc(self, doc_id: str) -> str:
        return self.docs[doc_id][1]

    # Sheets
    def read_sheet(self, sheet_id: str, a1_range: str) -> list[list[str]]:
        return self.sheets[sheet_id]

    def load_sheet_csv(self, sheet_id: str, csv_text: str) -> None:
        self.sheets[sheet_id] = [list(r) for r in csv.reader(io.StringIO(csv_text))]

    # Gmail
    def send_email(self, msg: EmailMessage) -> str:
        if msg.idempotency_key and msg.idempotency_key in self._sent_by_key:
            return self._sent_by_key[msg.idempotency_key]
        if self.fail_next_send:
            self.fail_next_send = False
            raise ConnectionError("simulated Gmail outage")
        mid = self._id("msg")
        self.sent.append(msg)
        if msg.idempotency_key:
            self._sent_by_key[msg.idempotency_key] = mid
        return mid

    # Calendar
    def find_slots(self, officer_email: str, earliest, count: int = 3) -> list[Slot]:  # noqa: ANN001
        base = max(earliest, clock.now()).replace(minute=0, second=0, microsecond=0) + timedelta(days=1, hours=1)
        return [Slot(base + timedelta(days=i), base + timedelta(days=i, hours=1)) for i in range(count)]

    def book_slot(self, officer_email: str, slot: Slot, title: str, description: str) -> str:
        eid = self._id("event")
        self.events.append({"id": eid, "officer": officer_email, "start": slot.start, "end": slot.end, "title": title})
        return eid


class DiskMockWorkspace(MockWorkspace):
    """File-backed mock so the API, the five pool workers and the scheduler (separate processes) share one 'Drive'.

    Layout under `root`: files/<id>.bin + .json meta, docs/<id>.json, sheets/<id>.json, sent/<n>.json, events/<id>.json.
    Used when WORKSPACE_MODE=mock outside tests (tests inject the in-memory MockWorkspace)."""

    def __init__(self, root: str) -> None:
        super().__init__()
        import json
        import pathlib

        self._json, self.root = json, pathlib.Path(root)
        for sub in ("files", "docs", "sheets", "sent", "events", "folders", "sent_keys"):
            (self.root / sub).mkdir(parents=True, exist_ok=True)

    def _write(self, sub: str, name: str, obj: object) -> None:
        (self.root / sub / f"{name}.json").write_text(self._json.dumps(obj, default=str), encoding="utf8")

    def _read(self, sub: str, name: str):  # noqa: ANN202
        return self._json.loads((self.root / sub / f"{name}.json").read_text(encoding="utf8"))

    def ensure_folder(self, path: str) -> str:
        import hashlib

        fid = "folder-" + hashlib.sha1(path.encode()).hexdigest()[:12]  # deterministic across processes
        self._write("folders", fid, {"path": path})
        return fid

    def put_file(self, folder_id: str, name: str, data: bytes, mime: str) -> str:
        fid = self._id("file")
        (self.root / "files" / f"{fid}.bin").write_bytes(data)
        self._write("files", fid, {"folder": folder_id, "name": name, "mime": mime})
        return fid

    def get_file(self, file_id: str) -> bytes:
        return (self.root / "files" / f"{file_id}.bin").read_bytes()

    def create_doc_draft(self, title: str, body: str, template_key: str) -> str:
        did = self._id("doc")
        self._write("docs", did, {"title": title, "body": body, "template_key": template_key})
        return did

    def read_doc(self, doc_id: str) -> str:
        return self._read("docs", doc_id)["body"]

    def read_sheet(self, sheet_id: str, a1_range: str) -> list[list[str]]:
        return self._read("sheets", sheet_id)

    def load_sheet_csv(self, sheet_id: str, csv_text: str) -> None:
        self._write("sheets", sheet_id, [list(r) for r in csv.reader(io.StringIO(csv_text))])

    def send_email(self, msg: EmailMessage) -> str:
        import hashlib

        key = hashlib.sha1((msg.idempotency_key or "").encode()).hexdigest() if msg.idempotency_key else None
        if key and (self.root / "sent_keys" / f"{key}.json").exists():
            return self._read("sent_keys", key)["id"]
        mid = self._id("msg")
        self._write("sent", mid, {"to": msg.to, "subject": msg.subject, "body": msg.body,
                                  "attachments": [a[0] for a in (msg.attachments or [])]})
        if key:
            self._write("sent_keys", key, {"id": mid})
        return mid

    def book_slot(self, officer_email: str, slot: Slot, title: str, description: str) -> str:
        eid = self._id("event")
        self._write("events", eid, {"officer": officer_email, "start": slot.start, "end": slot.end, "title": title})
        return eid
