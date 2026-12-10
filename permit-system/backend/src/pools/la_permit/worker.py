"""Pool 3 ARQ worker consuming queue.la_permit."""
from __future__ import annotations

from ..common.worker import make_worker_settings
from .agents import LaPermitSupervisor

WorkerSettings = make_worker_settings("la_permit", LaPermitSupervisor)
