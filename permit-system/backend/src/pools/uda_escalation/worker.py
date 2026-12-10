"""Pool 4 ARQ worker consuming queue.uda."""
from __future__ import annotations

from ..common.worker import make_worker_settings
from .agents import UdaSupervisor

WorkerSettings = make_worker_settings("uda", UdaSupervisor)
