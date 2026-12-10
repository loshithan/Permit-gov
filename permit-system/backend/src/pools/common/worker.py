"""Generic ARQ worker factory. Each pool is an independently scalable deployment reading its own queue."""
from __future__ import annotations

from typing import Any

from ...config import get_settings
from ...domain.enums import POOL_QUEUES
from .base_supervisor import PoolSupervisor, post_callback


def make_worker_settings(name: str, supervisor_cls: type[PoolSupervisor]) -> type:
    from arq.connections import RedisSettings
    from arq.worker import func

    queue = POOL_QUEUES[supervisor_cls.pool]

    async def process_job(ctx: dict[str, Any], job: dict[str, Any]) -> dict[str, Any]:
        sup = ctx.setdefault("supervisor", supervisor_cls())
        env = sup.handle(job)  # idempotent: orchestrator de-duplicates on idempotency_key
        return post_callback(env)

    class WorkerSettings:
        # explicit name: the dispatcher enqueues "process_job"; ARQ would otherwise register the qualified local name
        functions = [func(process_job, name="process_job")]
        queue_name = queue
        redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
        max_tries = get_settings().max_job_attempts
        job_timeout = 300

    WorkerSettings.__name__ = f"{name.title()}WorkerSettings"
    return WorkerSettings
