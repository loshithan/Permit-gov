from __future__ import annotations

from typing import Any

from .. import db


def session_dep():
    s = db.session_factory()()
    try:
        yield s
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def commit_and_relay(s, payload: Any) -> Any:  # noqa: ANN001
    """Commit the request transaction, then relay the transactional outbox (inline mode runs pools now)."""
    from . import dispatcher
    s.commit()
    dispatcher.flush_jobs()
    return payload
