from __future__ import annotations

import base64
import json
import uuid
from dataclasses import dataclass, field
from typing import Any

from src import db


def b64(obj: Any) -> str:
    raw = json.dumps(obj).encode() if not isinstance(obj, bytes) else obj
    return base64.b64encode(raw).decode()


CLEAN_METRICS = {"floor_area_sqm": 160, "storeys": 1, "height_m": 6, "plot_coverage_pct": 40, "use": "residential",
                 "setbacks_m": {"front": 4, "rear": 3, "left": 1.5, "right": 1.5}}
NIC = "901234567V"
NAME = "Nimal Perera"


class Api:
    def __init__(self, client, email: str):
        self.c, self.h = client, {"Authorization": f"Bearer dev:{email}"}

    def get(self, path: str, **kw):
        return self.c.get("/api/v1" + path, headers=self.h, **kw)

    def post(self, path: str, body: dict | None = None):
        return self.c.post("/api/v1" + path, json=body or {}, headers=self.h)


@dataclass
class Env:
    ws: Any
    client: Any
    ids: dict[str, str]
    _n: int = field(default=0)

    def api(self, email: str) -> Api:
        return Api(self.client, email)

    def key(self, prefix: str = "k") -> str:
        self._n += 1
        return f"{prefix}-{uuid.uuid4().hex[:10]}-{self._n}"

    # ---------- case building ----------
    def new_case(self, applicant="applicant@example.lk", land="private", authority="LA-PILOT-MC", zone="RES-1"):
        a = self.api(applicant)
        body = {"authority_id": self.ids[authority], "preferred_language": "si",
                "applicant": {"full_name": NAME, "nic": NIC},
                "land_parcel": {"type": land, "deed_or_instrument_no": "D-100", "survey_plan_no": "SP-77", "lot_no": "L5",
                                "extent_perches": 10, "ward_or_zone": zone}}
        if land != "private":
            body["land_parcel"]["ds_authority_id"] = self.ids["DS-THIM"]
        r = a.post("/cases", body)
        assert r.status_code == 201, r.text
        return a, r.json()["id"]

    def upload(self, a: Api, cid: str, doc_type: str, sidecar: dict | None = None, name: str | None = None):
        r = a.post(f"/cases/{cid}/documents", {"doc_type": doc_type, "filename": name or f"{doc_type}.json",
                                               "mime_type": "application/json", "content_base64": b64(sidecar or {"legibility": 0.95})})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def standard_docs(self, a: Api, cid: str, land="private", overrides: dict[str, dict] | None = None):
        ov = overrides or {}
        spec = {"APPLICATION_FORM": {}, "SURVEY_PLAN": {"fields": {"survey_plan_no": "SP-77", "lot_no": "L5"}},
                "APPLICANT_ID": {"fields": {"nic": NIC, "owner_name": NAME}}, "RATES_RECEIPT": {},
                "LOCATION_SKETCH": {}, "DECLARATION": {}}
        if land == "private":
            spec["DEED"] = {"fields": {"deed_no": "D-100", "owner_name": NAME}}
        else:
            spec["LDO_GRANT" if land == "State grant" else "LDO_PERMIT"] = {
                "fields": {"nic": NIC, "survey_plan_no": "SP-77", "owner_name": NAME},
                "conditions": [{"id": "LDO-USE-1", "kind": "use", "value": "residential"}]}
        ids = {}
        for t, sc in spec.items():
            sc = {"legibility": 0.95, **sc, **ov.get(t, {})}
            ids[t] = self.upload(a, cid, t, sc)
        return ids

    def drawing(self, a: Api, cid: str, metrics=None, kind="ARCHITECTURAL", extracted="same", **kw):
        m = metrics or CLEAN_METRICS
        sidecar = {"extracted_metrics": m if extracted == "same" else extracted, "resolution_ok": True, "scale_bar": True}
        body = {"drawing_kind": kind, "filename": f"{kind}.json", "content_base64": b64(sidecar),
                "architect_reg_no": "ARCH-1", "architect_signed": True, "declared_metrics": m}
        body.update(kw)
        r = a.post(f"/cases/{cid}/drawings", body)
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def precheck(self, a: Api, cid: str):
        r = a.post(f"/cases/{cid}/intake/run-precheck", {"idempotency_key": self.key("pc")})
        assert r.status_code == 202, r.text

    def submit(self, a: Api, cid: str, expect=200):
        r = a.post(f"/cases/{cid}/submit", {"applicant_confirmed": True, "architect_reg_no": "ARCH-1", "architect_signed": True,
                                            "idempotency_key": self.key("sub")})
        assert r.status_code == expect, r.text
        return r

    def submitted_case(self, land="private", metrics=None, doc_overrides=None, authority="LA-PILOT-MC"):
        a, cid = self.new_case(land=land, authority=authority)
        self.standard_docs(a, cid, land, doc_overrides)
        self.drawing(a, cid, metrics)
        self.precheck(a, cid)
        self.submit(a, cid)
        return a, cid

    def state(self, cid: str, email="applicant@example.lk") -> str:
        return self.api(email).get(f"/cases/{cid}").json()["state"]

    def decide(self, email: str, cid: str, decision: str, rationale: str | None = None, expect=200, **extra):
        o = self.api(email)
        h = o.get(f"/cases/{cid}/handover")
        assert h.status_code == 200, h.text
        h = h.json()
        body = {"gate_name": h["gate_name"], "decision": decision, "idempotency_key": self.key("dec"),
                "expected_state_version": h["state_version"], **extra}
        if rationale is not None:
            body["rationale"] = rationale
        r = o.post(f"/cases/{cid}/decisions", body)
        assert r.status_code == expect, r.text
        return r.json()

    def to_awaiting_inspection(self, cid: str):
        """fee paid -> clearances resolved -> at INSPECTION."""
        la = self.api("la.auth@example.lk")
        assert la.post(f"/cases/{cid}/fee-confirmation").status_code == 200
        d = la.get(f"/cases/{cid}").json()
        if d["state"] == "AWAITING_CLEARANCES":
            doc = self.upload(la, cid, "CLEARANCE_RESPONSE", {"legibility": 0.9})
            for c in d["clearances"]:
                r = la.post(f"/cases/{cid}/clearances/{c['id']}/manual-response",
                            {"status": "CONDITIONAL", "response_document_id": doc, "conditions_text": "Install extinguishers",
                             "recorded_by_notes": "scanned letter"})
                assert r.status_code == 200, r.text

    def inspect(self, cid: str, outcome="PASSED", notes="all checked on site"):
        tech = self.api("la.tech@example.lk")
        d = tech.get(f"/cases/{cid}").json()
        insp = [i for i in d["inspections"] if i["outcome"] == "SCHEDULED"][0]
        r = tech.post(f"/cases/{cid}/inspections/{insp['id']}/findings", {
            "outcome": outcome, "checklist_results": {"pegs": True}, "photo_document_ids": [], "notes": notes,
            "idempotency_key": self.key("ins")})
        assert r.status_code == 200, r.text

    def count(self, model, **flt) -> int:
        from sqlalchemy import func, select
        with db.session_scope() as s:
            q = select(func.count()).select_from(model)
            for k, v in flt.items():
                q = q.where(getattr(model, k) == v)
            return s.scalar(q)
