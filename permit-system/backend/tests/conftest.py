from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src import clock, db
from src.config import reset_settings
from src.domain.seed_sample_ruleset import seed
from src.orchestrator import dispatcher, notifications
from src.orchestrator.app import create_app
from src.workspace.mock_adapter import MockWorkspace
from src.workspace.port import set_workspace
from tests.helpers import Env


@pytest.fixture()
def env():
    reset_settings(database_url="sqlite://", auth_mode="dev", workspace_mode="mock", llm_mode="mock",
                   pool_dispatch_mode="inline", pool_hmac_secret="test-secret", regulation_rag_url="")
    db.init_engine("sqlite://", create_schema=True)
    ws = MockWorkspace()
    set_workspace(ws)
    dispatcher.reset_supervisors()
    notifications._ATTACH.clear()
    clock.reset()
    with db.session_scope() as s:
        seeded = seed(s)
        ids = {code: str(a.id) for code, a in seeded["authorities"].items()}
    client = TestClient(create_app())
    yield Env(ws=ws, client=client, ids=ids)
    set_workspace(None)
    clock.reset()
