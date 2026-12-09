"""Outbox relay: PENDING PoolJob -> pool queue (ARQ/Redis) or in-process pool (inline mode, tests/dev)."""
from __future__ import annotations

import asyncio
from datetime import timedelta

from sqlalchemy import select

from .. import clock, db
from ..config import get_settings
from ..domain import enums as E
from ..domain import models as M
from ..pools.common.contracts import CallbackEnvelope
from ..workspace.port import get_workspace
from . import notifications

_supervisors: dict = {}


def _supervisor(pool: E.Pool):
    from ..pools.registry import SUPERVISORS

    if pool not in _supervisors:
        _supervisors[pool] = SUPERVISORS[pool]()
    return _supervisors[pool]


def reset_supervisors() -> None:
    _supervisors.clear()


async def _arq_enqueue(payloads: list[tuple[str, dict, str]]) -> None:
    from arq import create_pool
    from arq.connections import RedisSettings

    redis = await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
    for queue, payload, key in payloads:
        await redis.enqueue_job("process_job", payload, _queue_name=queue, _job_id=key)
    await redis.aclose()


def _mark_failed(job_id, err: Exception) -> None:  # noqa: ANN001
    with db.session_scope() as s:
        job = s.get(M.PoolJob, job_id)
        job.attempts += 1
        job.last_error = f"{type(err).__name__}: {err}"[:500]
        if job.attempts >= get_settings().max_job_attempts or isinstance(err, PermissionError):
            job.status = E.JobStatus.FAILED_DLQ
        else:
            job.status = E.JobStatus.PENDING
            job.next_retry_at = clock.now() + timedelta(seconds=2 ** job.attempts)


def flush_jobs(max_rounds: int = 100) -> int:
    """Dispatch due PENDING jobs. In inline mode runs the pools and applies callbacks until quiescent."""
    from . import service

    mode = get_settings().pool_dispatch_mode
    done = 0
    for _ in range(max_rounds):
        with db.session_scope() as s:
            jobs = s.scalars(select(M.PoolJob).where(
                M.PoolJob.status == E.JobStatus.PENDING, M.PoolJob.next_retry_at <= clock.now())
                .order_by(M.PoolJob.created_at)).all()
            batch = [(j.id, j.target_pool, j.payload_json, j.idempotency_key) for j in jobs]
            for j in jobs:
                j.status = E.JobStatus.DISPATCHED
        if not batch:
            break
        if mode == "queue":
            asyncio.run(_arq_enqueue([(E.POOL_QUEUES[p], payload, key) for _, p, payload, key in batch]))
            done += len(batch)
            continue
        for job_id, pool, payload, _key in batch:
            try:
                env: CallbackEnvelope = _supervisor(pool).handle(payload)
                service.apply_callback(env)
                done += 1
            except Exception as e:  # noqa: BLE001 - retried idempotently; DLQ after max attempts
                _mark_failed(job_id, e)
    notifications.flush_notifications(get_workspace())
    return done


def requeue_stale(older_than: timedelta = timedelta(minutes=10)) -> int:
    """Crash recovery: DISPATCHED jobs that never called back are re-queued (callback is de-duplicated)."""
    n = 0
    with db.session_scope() as s:
        for j in s.scalars(select(M.PoolJob).where(M.PoolJob.status == E.JobStatus.DISPATCHED,
                                                   M.PoolJob.created_at < clock.now() - older_than)):
            j.status, j.next_retry_at = E.JobStatus.PENDING, clock.now()
            n += 1
    return n
