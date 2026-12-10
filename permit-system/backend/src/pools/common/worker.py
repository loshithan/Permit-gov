"""Generic ARQ worker factory. Each pool is an independently scalable deployment reading its own queue."""
from __future__ import annotations

import asyncio
from typing import Any

from ...config import get_settings
from ...domain.enums import POOL_QUEUES
from .base_supervisor import PoolSupervisor, post_callback


def make_worker_settings(name: str, supervisor_cls: type[PoolSupervisor]) -> type:
    from arq.connections import RedisSettings
    from arq.worker import Retry, func

    queue = POOL_QUEUES[supervisor_cls.pool]

    async def process_job(ctx: dict[str, Any], job: dict[str, Any]) -> dict[str, Any]:
        sup = ctx.setdefault("supervisor", supervisor_cls())
        # Supervisors are synchronous (and, in live mode, start their own event loop for the ADK runner), so they
        # must run off ARQ's loop: calling them inline raised "asyncio.run() cannot be called from a running event loop".
        try:
            env = await asyncio.to_thread(sup.handle, job)  # idempotent: orchestrator de-duplicates on idempotency_key
            return await asyncio.to_thread(post_callback, env)
        except Exception as e:  # noqa: BLE001
            # ARQ only retries on Retry, and provider errors are not picklable as a job result.
            attempt = int(ctx.get("job_try", 1))
            if attempt < get_settings().max_job_attempts:
                raise Retry(defer=min(60, 10 * attempt)) from e
            raise RuntimeError(f"{type(e).__name__}: {str(e)[:300]}") from None

    class WorkerSettings:
        # explicit name: the dispatcher enqueues "process_job"; ARQ would otherwise register the qualified local name
        functions = [func(process_job, name="process_job")]
        queue_name = queue
        redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
        max_tries = get_settings().max_job_attempts
        job_timeout = 300

    WorkerSettings.__name__ = f"{name.title()}WorkerSettings"
    return WorkerSettings
