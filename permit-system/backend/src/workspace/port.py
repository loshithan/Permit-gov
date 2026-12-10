"""WorkspacePort: the only boundary through which the system touches Google Workspace (Drive, Docs,
Sheets, Gmail, Calendar). Orchestrator and pools depend on this interface, never on Google clients."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class EmailMessage:
    to: str
    subject: str
    body: str
    attachments: list[tuple[str, bytes, str]] = field(default_factory=list)  # (filename, data, mime)
    idempotency_key: str | None = None


@dataclass
class Slot:
    start: datetime
    end: datetime


class WorkspacePort(ABC):
    # ---- Drive ----
    @abstractmethod
    def ensure_folder(self, path: str) -> str: ...

    @abstractmethod
    def put_file(self, folder_id: str, name: str, data: bytes, mime: str) -> str: ...

    @abstractmethod
    def get_file(self, file_id: str) -> bytes: ...

    # ---- Docs ----
    @abstractmethod
    def create_doc_draft(self, title: str, body: str, template_key: str) -> str: ...

    @abstractmethod
    def read_doc(self, doc_id: str) -> str: ...

    # ---- Sheets ----
    @abstractmethod
    def read_sheet(self, sheet_id: str, a1_range: str) -> list[list[str]]: ...

    # ---- Gmail ----
    @abstractmethod
    def send_email(self, msg: EmailMessage) -> str:
        """Idempotent on msg.idempotency_key: a replay returns the original message id."""

    # ---- Calendar ----
    @abstractmethod
    def find_slots(self, officer_email: str, earliest: datetime, count: int = 3) -> list[Slot]: ...

    @abstractmethod
    def book_slot(self, officer_email: str, slot: Slot, title: str, description: str) -> str: ...


_instance: WorkspacePort | None = None


def get_workspace() -> WorkspacePort:
    global _instance
    if _instance is None:
        from ..config import get_settings
        if get_settings().workspace_mode == "google":
            from .google_adapter import GoogleWorkspaceAdapter
            _instance = GoogleWorkspaceAdapter.from_env()
        else:
            from .mock_adapter import DiskMockWorkspace
            _instance = DiskMockWorkspace(get_settings().workspace_mock_dir)
    return _instance


def set_workspace(ws: WorkspacePort | None) -> None:
    global _instance
    _instance = ws
