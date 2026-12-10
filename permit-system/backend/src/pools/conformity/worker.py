"""Pool 5 ARQ worker consuming queue.coc."""
from __future__ import annotations

from ..common.worker import make_worker_settings
from .agents import ConformitySupervisor

WorkerSettings = make_worker_settings("coc", ConformitySupervisor)
