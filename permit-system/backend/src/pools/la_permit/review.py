"""Document & regulation review for the Technical Officer (LA Permit pool specialist).

For every configured officer question this produces an *advisory* answer with its evidence:

* the supporting excerpt from the applicant's documents (deed, survey plan, ...), read by the extractor
* the RuleSet regulation finding it relies on, where the question is a rule check
* cited regulation passages from the regulatory RAG service, where one is configured

PASS / FAIL is always the result of a deterministic comparison (declared value vs. document value, RuleSet
finding, Intake verification). Anything the system cannot establish with confidence is NEEDS_OFFICER.
The Technical Officer confirms or overrides each answer; nothing here decides the application.
"""
from __future__ import annotations

import logging
import re
from statistics import mean
from typing import Any

from ...domain.officer_questions import questions_from
from ..common.base_supervisor import _CLAIM, PoolContext, SpecialistResult
from ..common.contracts import Citation
from ..common.regulations import get_regulation_retriever

log = logging.getLogger(__name__)
CONFIDENT = 0.8
MAX_EXCERPT = 300
MAX_PASSAGE = 600
PASS, FAIL, NEEDS = "PASS", "FAIL", "NEEDS_OFFICER"


def _norm(v: Any) -> str:
    return re.sub(r"\W+", "", str(v if v is not None else "")).upper()


_LABEL = re.compile(r"^(?:LOT|PLAN|DEED|SURVEY|INSTRUMENT|PERMIT|GRANT|NUMBER|NO)+")


def _same_reference(a: Any, b: Any) -> bool:
    """Reference numbers match ignoring case, punctuation, a leading label and leading zeros:
    "Lot 07" == "7", "Plan No. 4821" == "4821", "177,350" == "177350"."""
    def key(v: Any) -> str:
        return _LABEL.sub("", _norm(v)).lstrip("0")
    return _norm(a) == _norm(b) or (key(a) != "" and key(a) == key(b))


def _clamp(x: Any) -> float:
    try:
        return max(0.0, min(1.0, float(x)))
    except (TypeError, ValueError):
        return 0.0


def _number(v: Any) -> float | None:
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _get(source: dict[str, Any], dotted: str) -> Any:
    cur: Any = source
    for part in dotted.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def _quote(text: Any, limit: int) -> str | None:
    """Quoted evidence. Text that reads like a statutory claim is withheld so it can never be mistaken for one."""
    if not text:
        return None
    s = " ".join(str(text).split())[:limit]
    return "[excerpt withheld - open the source document]" if _CLAIM.search(s) else s


def _read_documents(ctx: PoolContext, questions: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """One extractor call per relevant document: {document_id: {"ref", "answers", "error"}}."""
    out: dict[str, dict[str, Any]] = {}
    for ref in ctx.slice.get("document_refs", []):
        asked = [{"id": q["id"], "ask": q.get("ask") or q["text"]["en"], "kind": q["check"], "field": q.get("field")}
                 for q in questions if q["check"] in {"match", "yes_no"} and ref["doc_type"] in q.get("doc_types", [])]
        if not asked:
            continue
        try:
            ex = ctx.extractor.answer_questions(ctx.read(ref["drive_file_id"]), ref.get("mime_type") or "application/pdf",
                                                ref["doc_type"], asked)
            answers = ex.get("answers") if isinstance(ex.get("answers"), dict) else {}
            out[ref["document_id"]] = {"ref": ref, "answers": answers, "error": False}
        except Exception as e:  # noqa: BLE001 - an unreadable file must not fail the whole job; the officer reads it
            log.warning("document review could not read %s %s: %s", ref["doc_type"], ref["document_id"], type(e).__name__)
            out[ref["document_id"]] = {"ref": ref, "answers": {}, "error": True}
    return out


def _best_answer(q: dict[str, Any], read: dict[str, dict[str, Any]]) -> tuple[dict[str, Any] | None, dict[str, Any] | None, bool]:
    """(answer, document ref, any_document_present) - the most confident answer across the question's documents."""
    best: tuple[dict[str, Any] | None, dict[str, Any] | None] = (None, None)
    present = False
    for entry in read.values():
        if entry["ref"]["doc_type"] not in q.get("doc_types", []):
            continue
        present = True
        a = entry["answers"].get(q["id"])
        if not isinstance(a, dict) or a.get("answer") in (None, ""):
            continue
        if best[0] is None or _clamp(a.get("confidence")) > _clamp(best[0].get("confidence")):
            best = (a, entry["ref"])
    return best[0], best[1], present


def _doc_evidence(ref: dict[str, Any], a: dict[str, Any]) -> list[dict[str, Any]]:
    page = a.get("page")
    return [{"document_id": ref["document_id"], "doc_type": ref["doc_type"],
             "excerpt": _quote(a.get("excerpt"), MAX_EXCERPT), "page": page if isinstance(page, int) else None}]


def _answer_match(q: dict[str, Any], ctx: PoolContext, read: dict[str, dict[str, Any]]) -> dict[str, Any]:
    declared = _get(ctx.slice, q["compare_to"])
    a, ref, present = _best_answer(q, read)
    if not present:
        return {"status": NEEDS, "reason": "DOCUMENT_MISSING", "confidence": 0.0, "expected": declared}
    if a is None or ref is None:
        return {"status": NEEDS, "reason": "NOT_FOUND_IN_DOCUMENT", "confidence": 0.0, "expected": declared}
    conf = _clamp(a.get("confidence"))
    base = {"answer": str(a["answer"]).strip(), "expected": declared, "confidence": conf, "document_evidence": _doc_evidence(ref, a)}
    if declared in (None, ""):
        return {**base, "status": NEEDS, "reason": "NOT_DECLARED"}
    if conf < CONFIDENT:
        return {**base, "status": NEEDS, "reason": "LOW_CONFIDENCE"}
    if q.get("numeric"):
        got, want = _number(a["answer"]), _number(declared)
        if got is None or want is None:
            return {**base, "status": NEEDS, "reason": "NOT_A_NUMBER"}
        tol = abs(want) * float(q.get("tolerance_pct", 0)) / 100
        ok = abs(got - want) <= tol
    else:
        ok = _same_reference(a["answer"], declared)
    return {**base, "status": PASS if ok else FAIL, "reason": "MATCH" if ok else "MISMATCH"}


def _answer_yes_no(q: dict[str, Any], read: dict[str, dict[str, Any]]) -> dict[str, Any]:
    a, ref, present = _best_answer(q, read)
    if not present:
        return {"status": NEEDS, "reason": "DOCUMENT_MISSING", "confidence": 0.0, "expected": q["expected"]}
    if a is None or ref is None:
        return {"status": NEEDS, "reason": "NOT_FOUND_IN_DOCUMENT", "confidence": 0.0, "expected": q["expected"]}
    conf = _clamp(a.get("confidence"))
    said = str(a["answer"]).strip().lower()
    base = {"answer": said, "expected": q["expected"], "confidence": conf, "document_evidence": _doc_evidence(ref, a)}
    if said not in {"yes", "no"}:
        return {**base, "status": NEEDS, "reason": "UNCLEAR_ANSWER"}
    if conf < CONFIDENT:
        return {**base, "status": NEEDS, "reason": "LOW_CONFIDENCE"}
    ok = said == q["expected"]
    return {**base, "status": PASS if ok else FAIL, "reason": "AS_EXPECTED" if ok else "NOT_AS_EXPECTED"}


def _answer_rule(q: dict[str, Any], ctx: PoolContext) -> dict[str, Any]:
    table = ctx.slice.get("prior_findings", {}).get("regulation", {}).get("table", [])
    rows = [r for r in table if str(r.get("rule_id", "")).startswith(q["rule_prefix"])]
    evidence = [{k: r.get(k) for k in ("rule_id", "clause", "required_value", "proposed_value", "status")} for r in rows]
    if not rows:
        return {"status": NEEDS, "reason": "RULE_NOT_EVALUATED", "confidence": 0.0, "rule_evidence": []}
    statuses = {r.get("status") for r in rows}
    if "FAIL" in statuses:
        return {"status": FAIL, "reason": "RULE_FAIL", "confidence": 1.0, "rule_evidence": evidence}
    if statuses == {"PASS"}:
        return {"status": PASS, "reason": "RULE_PASS", "confidence": 1.0, "rule_evidence": evidence}
    return {"status": NEEDS, "reason": "RULE_MISSING_OR_CONFLICT", "confidence": 0.4, "rule_evidence": evidence}


def _answer_intake(q: dict[str, Any], ctx: PoolContext) -> dict[str, Any]:
    types = set(q.get("doc_types", []))
    docs = [d for d in ctx.slice.get("prior_findings", {}).get("intake", {}).get("documents", []) if d.get("doc_type") in types]
    evidence = [{"document_id": d.get("document_id"), "doc_type": d.get("doc_type"),
                 "excerpt": _quote("; ".join(d.get("issues") or []) or f"Intake verification: {d.get('status')}", MAX_EXCERPT),
                 "page": None} for d in docs]
    if not docs:
        return {"status": NEEDS, "reason": "NOT_VERIFIED_AT_INTAKE", "confidence": 0.0}
    statuses = {d.get("status") for d in docs}
    conf = min(_clamp(d.get("legibility", 0)) for d in docs)
    if statuses & {"MISMATCH", "TAMPER_SUSPECTED"}:
        return {"status": FAIL, "reason": "IDENTITY_MISMATCH_OR_TAMPER", "confidence": conf, "document_evidence": evidence}
    if statuses == {"VERIFIED"}:
        return {"status": PASS, "reason": "VERIFIED_AT_INTAKE", "confidence": conf, "document_evidence": evidence}
    return {"status": NEEDS, "reason": "UNREADABLE_AT_INTAKE", "confidence": conf, "document_evidence": evidence}


def _regulation_evidence(q: dict[str, Any], retriever: Any) -> dict[str, Any] | None:
    category = q.get("regulation_category")
    if not category:
        return None
    query = q.get("regulation_query") or q["text"]["en"]
    scope = {"jurisdiction": q.get("regulation_jurisdiction"), "authority": q.get("regulation_authority")}
    res = retriever.retrieve(query, category=category, top_k=3, **scope)
    category_matched = True
    if isinstance(res, dict) and not res.get("error") and not res.get("passages"):
        # Documents ingested without section-to-category mappings carry no category: search the whole library instead.
        wider = retriever.retrieve(query, category=None, top_k=3, **scope)
        if isinstance(wider, dict) and wider.get("passages"):
            res, category_matched = wider, False
    if res is None:
        return {"available": False, "reason": "NOT_CONFIGURED", "passages": [], "insufficient_evidence": True}
    if res.get("error"):
        return {"available": False, "reason": "UNAVAILABLE", "passages": [], "insufficient_evidence": True}
    keep = ("document_title", "authority", "section_number", "section_title", "page_number", "page_end", "source_url",
            "version", "verification_status", "needs_review", "relevance_score")
    passages = [{**{k: p.get(k) for k in keep}, "text": _quote(p.get("text"), MAX_PASSAGE)}
                for p in res.get("passages", []) if isinstance(p, dict)]
    return {"available": True, "reason": None if passages else "NO_PASSAGES_INDEXED", "passages": passages,
            "insufficient_evidence": bool(res.get("insufficient_evidence", True)), "category_matched": category_matched}


def document_review_agent(ctx: PoolContext) -> SpecialistResult:
    questions, source, rejected = questions_from(ctx.engine.c)
    land_type = ctx.slice.get("land_type")
    questions = [q for q in questions if not q.get("land_types") or land_type in q["land_types"]]
    read = _read_documents(ctx, questions)
    retriever = get_regulation_retriever()
    results: list[dict[str, Any]] = []
    citations: list[Citation] = []
    for q in questions:
        check = q["check"]
        if check == "match":
            res = _answer_match(q, ctx, read)
        elif check == "yes_no":
            res = _answer_yes_no(q, read)
        elif check == "rule":
            res = _answer_rule(q, ctx)
        else:
            res = _answer_intake(q, ctx)
        if res["reason"] == "NOT_FOUND_IN_DOCUMENT" and any(
                e["error"] for e in read.values() if e["ref"]["doc_type"] in q.get("doc_types", [])):
            res["reason"] = "DOCUMENT_UNREADABLE"
        if res.get("expected") is not None:
            res["expected"] = str(res["expected"])
        row = {"question_id": q["id"], "text": q["text"], "check": check, "answer": None, "expected": None,
               "document_evidence": [], "rule_evidence": [], **res, "confidence": round(_clamp(res.get("confidence")), 3),
               "regulation_evidence": _regulation_evidence(q, retriever)}
        results.append(row)
        if row["status"] != PASS:
            doc_id = row["document_evidence"][0]["document_id"] if row["document_evidence"] else None
            citations.append(Citation(rule_id=q["id"], clause=row["reason"], document_id=doc_id))
    counts = {s: sum(r["status"] == s for r in results) for s in (PASS, FAIL, NEEDS)}
    return SpecialistResult(
        outputs={"questions": results, "question_source": source, "rejected_question_ids": rejected, "counts": counts,
                 "unreadable_document_ids": [d for d, e in read.items() if e["error"]]},
        confidence=round(mean(r["confidence"] for r in results), 3) if results else 1.0,
        citations=citations, inputs={"document_ids": sorted(read), "question_ids": [q["id"] for q in questions]})
