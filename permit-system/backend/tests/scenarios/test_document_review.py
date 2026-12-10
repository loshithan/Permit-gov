"""Technical Officer document & regulation review (advisory answers with evidence)."""
from __future__ import annotations

import pytest

from src.domain.officer_questions import DEFAULT_QUESTIONS, questions_from
from src.pools.common import regulations
from src.pools.common.extractors import MockExtractor

TECH, AUTH = "la.tech@example.lk", "la.auth@example.lk"


def _at_inspection(env, **kw):
    _, cid = env.submitted_case(**kw)
    env.to_awaiting_inspection(cid)
    assert env.state(cid) == "INSPECTION"
    return cid


def _review(env, cid, email=TECH):
    r = env.api(email).get(f"/cases/{cid}/document-review")
    assert r.status_code == 200, r.text
    return r.json()


def _by_id(review):
    return {q["question_id"]: q for q in review["questions"]}


@pytest.fixture(autouse=True)
def _no_retriever_leak():
    yield
    regulations.set_regulation_retriever(None)


def test_review_answers_questions_from_documents_rules_and_intake(env):
    cid = _at_inspection(env)
    review = _review(env, cid)
    q = _by_id(review)
    assert review["question_source"] == "default" and set(q) == {d["id"] for d in DEFAULT_QUESTIONS}
    # declared values are compared with what the documents show
    for qid, declared in (("Q-DEED-NUMBER", "D-100"), ("Q-SURVEY-PLAN-NUMBER", "SP-77"), ("Q-LOT-NUMBER", "L5")):
        assert q[qid]["status"] == "PASS" and q[qid]["reason"] == "MATCH", q[qid]
        assert q[qid]["answer"] == declared and q[qid]["expected"] == declared
        assert q[qid]["document_evidence"][0]["doc_type"] in {"DEED", "SURVEY_PLAN"}
    # the RuleSet verdict is reused, with the rule values as evidence
    assert q["Q-SETBACKS"]["status"] == "PASS" and q["Q-SETBACKS"]["rule_evidence"]
    assert all(r["status"] == "PASS" for r in q["Q-SETBACKS"]["rule_evidence"])
    assert q["Q-OWNER-IDENTITY"]["status"] == "PASS" and q["Q-OWNER-IDENTITY"]["reason"] == "VERIFIED_AT_INTAKE"
    # what the documents do not clearly show is never guessed
    for qid in ("Q-LAND-EXTENT", "Q-DEED-ENCUMBRANCE", "Q-SURVEYOR-CERTIFIED", "Q-ROAD-ACCESS"):
        assert q[qid]["status"] == "NEEDS_OFFICER" and q[qid]["reason"] == "NOT_FOUND_IN_DOCUMENT", q[qid]
    assert review["counts"] == {"PASS": 6, "FAIL": 0, "NEEDS_OFFICER": 4}
    # no RAG service configured in tests: stated explicitly, never silently empty
    assert q["Q-SETBACKS"]["regulation_evidence"] == {"available": False, "reason": "NOT_CONFIGURED", "passages": [],
                                                      "insufficient_evidence": True}


def test_document_answers_drive_pass_fail_and_low_confidence_goes_to_the_officer(env):
    survey = {"answers": {
        "Q-LAND-EXTENT": {"answer": "10.05", "excerpt": "Extent: 0A-0R-10.05P", "page": 1, "confidence": 0.95},
        "Q-LOT-NUMBER": {"answer": "L9", "excerpt": "Lot 9", "page": 1, "confidence": 0.95},
        "Q-SURVEYOR-CERTIFIED": {"answer": "yes", "excerpt": "T. Fernando, Licensed Surveyor", "page": 1, "confidence": 0.9},
        "Q-ROAD-ACCESS": {"answer": "yes", "excerpt": "10ft road", "page": 1, "confidence": 0.5}}}
    deed = {"answers": {"Q-DEED-ENCUMBRANCE": {"answer": "yes", "excerpt": "subject to Mortgage Bond No. 4411", "page": 2,
                                                "confidence": 0.92}}}
    cid = _at_inspection(env, doc_overrides={"SURVEY_PLAN": survey, "DEED": deed})
    q = _by_id(_review(env, cid))
    assert (q["Q-LAND-EXTENT"]["status"], q["Q-LAND-EXTENT"]["reason"]) == ("PASS", "MATCH")  # 10.05 vs 10 within 1%
    assert (q["Q-LOT-NUMBER"]["status"], q["Q-LOT-NUMBER"]["reason"]) == ("FAIL", "MISMATCH")
    assert q["Q-LOT-NUMBER"]["answer"] == "L9" and q["Q-LOT-NUMBER"]["expected"] == "L5"
    assert q["Q-SURVEYOR-CERTIFIED"]["status"] == "PASS"
    assert (q["Q-DEED-ENCUMBRANCE"]["status"], q["Q-DEED-ENCUMBRANCE"]["reason"]) == ("FAIL", "NOT_AS_EXPECTED")
    assert q["Q-DEED-ENCUMBRANCE"]["document_evidence"][0] | {"document_id": "x"} == {
        "document_id": "x", "doc_type": "DEED", "excerpt": "subject to Mortgage Bond No. 4411", "page": 2}
    assert (q["Q-ROAD-ACCESS"]["status"], q["Q-ROAD-ACCESS"]["reason"]) == ("NEEDS_OFFICER", "LOW_CONFIDENCE")


@pytest.mark.parametrize("read,declared,same", [
    ("Lot 07", "07", True), ("Lot 07", "7", True), ("07", "L7", False), ("Plan No. 4821", "4821", True), ("177,350", "177350", True),
    ("Lot 08", "07", False), ("4811", "4821", False), ("Deed No. 1843", "1842", False), ("lot", "plan", False), ("L5", "l-5", True)])
def test_reference_numbers_match_ignoring_labels_and_leading_zeros(read, declared, same):
    from src.pools.la_permit.review import _same_reference
    assert _same_reference(read, declared) is same


def test_lot_number_read_with_its_label_still_matches(env):
    survey = {"answers": {"Q-LOT-NUMBER": {"answer": "Lot L5", "confidence": 0.95}}}
    q = _by_id(_review(env, _at_inspection(env, doc_overrides={"SURVEY_PLAN": survey})))
    assert (q["Q-LOT-NUMBER"]["status"], q["Q-LOT-NUMBER"]["reason"]) == ("PASS", "MATCH")


def test_extent_outside_tolerance_fails(env):
    survey = {"answers": {"Q-LAND-EXTENT": {"answer": "12", "confidence": 0.95}}}
    q = _by_id(_review(env, _at_inspection(env, doc_overrides={"SURVEY_PLAN": survey})))
    assert (q["Q-LAND-EXTENT"]["status"], q["Q-LAND-EXTENT"]["reason"]) == ("FAIL", "MISMATCH")


def test_rule_question_fails_with_the_ruleset_finding_as_evidence(env):
    from tests.helpers import CLEAN_METRICS
    bad = {**CLEAN_METRICS, "floor_area_sqm": 100, "setbacks_m": {"front": 1.0, "rear": 3, "left": 1.5, "right": 1.5}}
    q = _by_id(_review(env, _at_inspection(env, metrics=bad)))
    assert (q["Q-SETBACKS"]["status"], q["Q-SETBACKS"]["reason"]) == ("FAIL", "RULE_FAIL")
    failed = [r for r in q["Q-SETBACKS"]["rule_evidence"] if r["status"] == "FAIL"]
    assert failed and failed[0]["rule_id"].startswith("zoning_setbacks") and failed[0]["clause"]


def test_regulation_passages_are_attached_and_statutory_wording_is_withheld(env):
    calls = []

    class Fake:
        def retrieve(self, query, category=None, jurisdiction=None, authority=None, top_k=3):
            calls.append((query, category))
            return {"insufficient_evidence": False, "passages": [
                {"text": "Every building shall maintain a rear space of not less than 3.0 m.", "document_title": "Planning Regs",
                 "section_number": "12", "page_number": 4, "page_end": 4, "source_url": "https://example.invalid/regs",
                 "verification_status": "verified", "needs_review": False, "relevance_score": 0.83, "version": "2021",
                 "chunk_id": "internal"},
                {"text": "The permit has been issued subject to these conditions.", "document_title": "Planning Regs",
                 "verification_status": "unverified", "page_number": 9, "page_end": 9}]}

    regulations.set_regulation_retriever(Fake())
    cid = _at_inspection(env)  # the pool job must survive regulation text that reads like a statutory claim
    reg = _by_id(_review(env, cid))["Q-SETBACKS"]["regulation_evidence"]
    assert reg["available"] is True and reg["insufficient_evidence"] is False and reg["category_matched"] is True
    first, second = reg["passages"]
    assert first["text"].startswith("Every building") and first["section_number"] == "12" and first["verification_status"] == "verified"
    assert "chunk_id" not in first
    assert second["text"].startswith("[excerpt withheld")
    # only the question and a category leave the pool - no applicant identifiers
    assert ("Do the proposed boundary setbacks meet the zone's minimum requirements?", "density_far_coverage_setbacks") in calls
    assert not any("Perera" in query or "901234567V" in query for query, _ in calls)


def test_uncategorised_library_falls_back_to_an_unfiltered_search(env):
    class Uncategorised:
        def retrieve(self, query, category=None, jurisdiction=None, authority=None, top_k=3):
            if category is not None:
                return {"passages": [], "insufficient_evidence": True}
            return {"insufficient_evidence": True, "passages": [{"text": "Rear space not less than 3.0 m.", "document_title": "Regs",
                                                                 "verification_status": "unverified", "page_number": 1, "page_end": 1}]}

    regulations.set_regulation_retriever(Uncategorised())
    reg = _by_id(_review(env, _at_inspection(env)))["Q-SETBACKS"]["regulation_evidence"]
    assert reg["category_matched"] is False and reg["passages"][0]["text"].startswith("Rear space")
    assert reg["insufficient_evidence"] is True  # unverified text is a lead, not confirmed law


def test_rag_outage_does_not_block_the_inspection(env):
    class Down:
        def retrieve(self, *a, **k):
            return {"error": "ConnectError"}

    regulations.set_regulation_retriever(Down())
    reg = _by_id(_review(env, _at_inspection(env)))["Q-SETBACKS"]["regulation_evidence"]
    assert reg["available"] is False and reg["reason"] == "UNAVAILABLE"


def test_unreadable_document_goes_to_the_officer_without_failing_the_job(env, monkeypatch):
    real = MockExtractor.answer_questions

    def flaky(self, data, mime, doc_type, questions):
        if doc_type == "DEED":
            raise RuntimeError("model could not process the file")
        return real(self, data, mime, doc_type, questions)

    monkeypatch.setattr(MockExtractor, "answer_questions", flaky)
    q = _by_id(_review(env, _at_inspection(env)))
    assert (q["Q-DEED-NUMBER"]["status"], q["Q-DEED-NUMBER"]["reason"]) == ("NEEDS_OFFICER", "DOCUMENT_UNREADABLE")
    assert q["Q-SURVEY-PLAN-NUMBER"]["status"] == "PASS"


def test_access_is_limited_to_reviewing_officers_of_the_authority(env):
    a, cid = env.submitted_case()
    assert env.api(TECH).get(f"/cases/{cid}/document-review").status_code == 404  # nothing prepared before inspection
    env.to_awaiting_inspection(cid)
    assert env.api(TECH).get(f"/cases/{cid}/document-review").status_code == 200
    assert env.api(AUTH).get(f"/cases/{cid}/document-review").status_code == 200
    assert a.get(f"/cases/{cid}/document-review").status_code == 403           # applicant
    assert env.api("la2.tech@example.lk").get(f"/cases/{cid}/document-review").status_code == 403  # another authority
    assert env.api("ds.officer@example.lk").get(f"/cases/{cid}/document-review").status_code == 403


def test_officer_confirms_or_overrides_each_answer_and_an_override_needs_a_reason(env):
    cid = _at_inspection(env)
    tech = env.api(TECH)
    insp = [i for i in tech.get(f"/cases/{cid}").json()["inspections"] if i["outcome"] == "SCHEDULED"][0]

    def record(reviews, key):
        return tech.post(f"/cases/{cid}/inspections/{insp['id']}/findings", {
            "outcome": "PASSED", "checklist_results": {}, "photo_document_ids": [], "notes": "all checked on site",
            "question_reviews": reviews, "idempotency_key": key})

    r = record([{"question_id": "Q-ROAD-ACCESS", "agrees": False, "note": "short"}], env.key("f"))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "RATIONALE_REQUIRED"
    assert record([{"question_id": "Q-ROAD-ACCESS"}], env.key("f")).status_code == 422
    reviews = [{"question_id": "Q-DEED-NUMBER", "agrees": True},
               {"question_id": "Q-ROAD-ACCESS", "agrees": False, "note": "Access confirmed on site via the 10ft road."}]
    assert record(reviews, env.key("f")).status_code == 200
    saved = _review(env, cid, AUTH)["officer_reviews"]  # visible to the Authorised Officer who decides
    assert saved == [{"question_id": "Q-DEED-NUMBER", "agrees": True, "note": ""},
                     {"question_id": "Q-ROAD-ACCESS", "agrees": False, "note": "Access confirmed on site via the 10ft road."}]


def test_review_is_advisory_and_does_not_move_the_decision(env):
    cid = _at_inspection(env)  # 4 questions need the officer, yet a clean case is still recommended for approval
    env.inspect(cid)
    h = env.api(AUTH).get(f"/cases/{cid}/handover").json()
    assert h["agent_recommendation"] == "APPROVE" and h["confidence_score"] >= 0.7


def test_ruleset_questions_replace_the_defaults_and_malformed_ones_are_dropped():
    assert questions_from({})[:2] == (DEFAULT_QUESTIONS, "default")
    custom = [{"id": "Q-1", "check": "yes_no", "doc_types": ["DEED"], "expected": "yes", "text": {"en": "Is it stamped?"}},
              {"id": "Q-BAD", "check": "match", "doc_types": ["DEED"], "text": {"en": "no field/compare_to"}},
              {"id": "Q-NOCHECK", "text": {"en": "?"}}, "nonsense"]
    good, source, rejected = questions_from({"officer_questions": custom})
    assert [q["id"] for q in good] == ["Q-1"] and source == "ruleset" and rejected == ["Q-BAD", "Q-NOCHECK", "?"]


def test_live_supervisor_outage_falls_back_to_the_deterministic_specialists(env, monkeypatch):
    """A model overload while the supervisor orchestrates must not strand the case mid-pipeline."""
    from src.config import get_settings
    from src.orchestrator import dispatcher
    from src.pools.common import base_supervisor as B

    def overloaded(*a, **k):
        raise RuntimeError("503 UNAVAILABLE: model overloaded")

    get_settings().llm_mode = "live"
    monkeypatch.setattr(B, "get_extractor", lambda mode, model: MockExtractor())
    monkeypatch.setattr(B.PoolSupervisor, "build_adk_agent", overloaded)
    dispatcher.reset_supervisors()
    cid = _at_inspection(env)
    assert _review(env, cid)["counts"]["PASS"] >= 6
