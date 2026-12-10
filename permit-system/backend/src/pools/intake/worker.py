"""Pool 1 ARQ worker consuming queue.intake (run: `arq src.pools.intake.worker.WorkerSettings`)."""
from __future__ import annotations

from ..common.worker import make_worker_settings
from .agents import IntakeSupervisor

WorkerSettings = make_worker_settings("intake", IntakeSupervisor)
