"""FastAPI entrypoint: pool callbacks, handover & decision endpoints (T016) + routers."""
from __future__ import annotations

import os
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from .. import db
from ..config import get_settings
from ..llm.provider import assert_no_vertex_ai
from ..pools.common.contracts import CallbackEnvelope, verify
from . import dispatcher, rbac, service
from .rbac import Principal, current_principal


def get_session():
    with db.session_scope() as s:
        yield s


def after_commit() -> None:
    """Outbox relay after the request transaction committed (inline mode runs pools synchronously)."""
    dispatcher.flush_jobs()


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ANN201
    assert_no_vertex_ai()  # boot fails if Vertex AI is enabled (Constitution)
    db.get_engine()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="SL House Permit & CoC Orchestrator", version="1.0.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(","),
                       allow_methods=["*"], allow_headers=["*"], allow_credentials=True)

    from . import routes_admin, routes_coc, routes_lifecycle, routes_ocr, routes_permit
    for r in (routes_permit.router, routes_coc.router, routes_lifecycle.router, routes_admin.router, routes_ocr.router):
        app.include_router(r, prefix="/api/v1")

    @app.exception_handler(HTTPException)
    async def _http_exc(_: Request, exc: HTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, dict) else {"code": f"HTTP_{exc.status_code}", "message": str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content={"detail": detail})

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "vertex_ai": "disabled"}

    @app.get("/api/v1/me")
    def me(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        return p.as_dict()

    @app.get("/api/v1/authorities")
    def authorities(s: Session = Depends(get_session)) -> list[dict[str, Any]]:
        from sqlalchemy import select

        from ..domain import models as M
        return [{"id": str(a.id), "code": a.code, "name_en": a.name_en, "name_si": a.name_si, "name_ta": a.name_ta,
                 "institution_type": a.institution_type.value} for a in s.scalars(select(M.Authority).filter_by(active=True))]

    # ---- T016: handover, decisions, internal pool callbacks ----
    @app.get("/api/v1/cases/{case_id}/handover")
    def handover(case_id: uuid.UUID, p: Principal = Depends(current_principal), s: Session = Depends(get_session)):
        return service.handover_view(s, p, service.get_case(s, case_id))

    @app.post("/api/v1/cases/{case_id}/decisions")
    def decisions(case_id: uuid.UUID, body: dict[str, Any], p: Principal = Depends(current_principal),
                  s: Session = Depends(get_session)):
        for k in ("gate_name", "decision", "idempotency_key", "expected_state_version"):
            if k not in body:
                raise HTTPException(422, {"code": "VALIDATION", "message": f"{k} is required"})
        try:
            out = service.decide(s, p, service.get_case(s, case_id), body)
        except HTTPException:
            s.rollback()
            raise
        s.commit()
        after_commit()
        return out

    async def _callback(request: Request) -> dict[str, Any]:
        raw = await request.body()
        if not verify(raw, request.headers.get("X-Pool-Signature", ""), get_settings().pool_hmac_secret):
            rbac.log_denial(None, "bad_pool_signature", detail="invalid HMAC on /internal/pools/callbacks")
            raise HTTPException(401, {"code": "BAD_SIGNATURE", "message": "invalid pool signature"})
        env = CallbackEnvelope.model_validate_json(raw)

        def _apply() -> dict[str, Any]:
            res = service.apply_callback(env)
            after_commit()  # may enqueue to Redis via asyncio.run -> must not run on the event-loop thread
            return res

        return await run_in_threadpool(_apply)

    app.add_api_route("/internal/pools/callbacks", _callback, methods=["POST"])
    app.add_api_route("/api/v1/internal/pools/callbacks", _callback, methods=["POST"])
    return app


app = create_app()
