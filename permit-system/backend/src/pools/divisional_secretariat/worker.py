"""Pool 2 ARQ worker consuming queue.ds."""
from __future__ import annotations

from ..common.worker import make_worker_settings
from .agents import DsSupervisor

WorkerSettings = make_worker_settings("ds", DsSupervisor)
