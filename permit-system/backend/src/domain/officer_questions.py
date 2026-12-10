"""Technical Officer review questions (document & regulation checks).

Each authority may publish its own set under the RuleSet key ``officer_questions``. When a RuleSet has
none, ``DEFAULT_QUESTIONS`` is used and the result is labelled ``question_source: "default"`` so the
officer can see the set has not been confirmed by the institution.

A question is answered by exactly one deterministic ``check``:

* ``match``               read ``field`` from the listed ``doc_types`` and compare it with a declared case
                          value (``compare_to``, dotted path into the case slice); ``numeric`` + ``tolerance_pct``
                          for measurements
* ``yes_no``              ask the document a yes/no question; PASS when the answer equals ``expected``
* ``rule``                take the verdict of the RuleSet regulation findings whose rule_id starts with ``rule_prefix``
* ``intake_verification`` reuse the Intake pool's identity/tamper verification of the listed ``doc_types``

The model only ever *reads* a document. PASS / FAIL always comes from the comparisons above, never from the model.
``regulation_category`` (a BuildConnect RAG category) attaches cited regulation passages as supporting evidence.
"""
from __future__ import annotations

from typing import Any

CHECKS = {"match", "yes_no", "rule", "intake_verification"}

DEFAULT_QUESTIONS: list[dict[str, Any]] = [
    {"id": "Q-OWNER-IDENTITY", "check": "intake_verification", "doc_types": ["DEED", "APPLICANT_ID"],
     "regulation_category": "land_ownership_submission",
     "text": {"en": "Do the deed and the applicant's identity document agree with the applicant's declared identity?",
              "si": "ඔප්පුව සහ අයදුම්කරුගේ අනන්‍යතා ලේඛනය අයදුම්කරු ප්‍රකාශ කළ අනන්‍යතාව සමඟ ගැළපේද?",
              "ta": "உறுதியும் விண்ணப்பதாரரின் அடையாள ஆவணமும் விண்ணப்பதாரர் அறிவித்த அடையாளத்துடன் பொருந்துகின்றனவா?"}},
    {"id": "Q-DEED-NUMBER", "check": "match", "doc_types": ["DEED"], "field": "deed_no",
     "ask": "What is the deed / instrument number?", "compare_to": "parcel.deed_or_instrument_no",
     "regulation_category": "land_ownership_submission",
     "text": {"en": "Does the deed number on the deed match the number declared in the application?",
              "si": "ඔප්පුවේ ඇති ඔප්පු අංකය අයදුම්පතේ ප්‍රකාශ කළ අංකය සමඟ ගැළපේද?",
              "ta": "உறுதியில் உள்ள உறுதி எண் விண்ணப்பத்தில் அறிவிக்கப்பட்ட எண்ணுடன் பொருந்துகிறதா?"}},
    {"id": "Q-DEED-ENCUMBRANCE", "check": "yes_no", "doc_types": ["DEED"], "expected": "no",
     "ask": "Does this deed record any mortgage, caveat, lease or other encumbrance over the land?",
     "regulation_category": "land_ownership_submission",
     "text": {"en": "Is the deed free of any mortgage, caveat or other encumbrance?",
              "si": "ඔප්පුව උකස්, තහනම් හෝ වෙනත් බැඳීම්වලින් තොරද?",
              "ta": "உறுதி அடமானம், தடை அல்லது வேறு சுமைகள் இன்றி உள்ளதா?"}},
    {"id": "Q-SURVEY-PLAN-NUMBER", "check": "match", "doc_types": ["SURVEY_PLAN"], "field": "survey_plan_no",
     "ask": "What is the survey plan number?", "compare_to": "parcel.survey_plan_no",
     "regulation_category": "land_ownership_submission",
     "text": {"en": "Does the survey plan number match the number declared in the application?",
              "si": "සමීක්ෂණ සැලැස්මේ අංකය අයදුම්පතේ ප්‍රකාශ කළ අංකය සමඟ ගැළපේද?",
              "ta": "அளவை வரைபட எண் விண்ணப்பத்தில் அறிவிக்கப்பட்ட எண்ணுடன் பொருந்துகிறதா?"}},
    {"id": "Q-LOT-NUMBER", "check": "match", "doc_types": ["SURVEY_PLAN"], "field": "lot_no",
     "ask": "What is the lot number this plan is for?", "compare_to": "parcel.lot_no",
     "regulation_category": "land_ownership_submission",
     "text": {"en": "Does the lot number on the survey plan match the declared lot?",
              "si": "සමීක්ෂණ සැලැස්මේ කැබලි අංකය ප්‍රකාශ කළ කැබැල්ල සමඟ ගැළපේද?",
              "ta": "அளவை வரைபடத்தில் உள்ள துண்டு எண் அறிவிக்கப்பட்ட துண்டுடன் பொருந்துகிறதா?"}},
    {"id": "Q-LAND-EXTENT", "check": "match", "doc_types": ["SURVEY_PLAN"], "field": "extent_perches",
     "ask": ("What is the extent of the lot in perches? Convert if needed (1 acre = 160 perches, 1 rood = 40 perches; "
             "A-R-P means acres-roods-perches). Answer with a plain decimal number."),
     "compare_to": "parcel.extent_perches", "numeric": True, "tolerance_pct": 1,
     "regulation_category": "density_far_coverage_setbacks",
     "text": {"en": "Does the land extent on the survey plan match the declared extent (within 1%)?",
              "si": "සමීක්ෂණ සැලැස්මේ ඉඩම් ප්‍රමාණය ප්‍රකාශ කළ ප්‍රමාණය සමඟ (1% ඇතුළත) ගැළපේද?",
              "ta": "அளவை வரைபடத்தில் உள்ள காணி அளவு அறிவிக்கப்பட்ட அளவுடன் (1% க்குள்) பொருந்துகிறதா?"}},
    {"id": "Q-SURVEYOR-CERTIFIED", "check": "yes_no", "doc_types": ["SURVEY_PLAN"], "expected": "yes",
     "ask": "Is this survey plan signed or certified by a licensed surveyor (name and signature or seal visible)?",
     "regulation_category": "land_ownership_submission",
     "text": {"en": "Is the survey plan signed or certified by a licensed surveyor?",
              "si": "සමීක්ෂණ සැලැස්ම බලපත්‍රලාභී මිනින්දෝරුවෙකු විසින් අත්සන් කර හෝ සහතික කර තිබේද?",
              "ta": "அளவை வரைபடம் உரிமம் பெற்ற நில அளவையாளரால் கையொப்பமிடப்பட்டு அல்லது சான்றளிக்கப்பட்டுள்ளதா?"}},
    {"id": "Q-ROAD-ACCESS", "check": "yes_no", "doc_types": ["SURVEY_PLAN"], "expected": "yes",
     "ask": "Does this survey plan show a road or right of way giving access to the lot?",
     "regulation_category": "zoning_site_access",
     "text": {"en": "Does the survey plan show road access or a right of way to the lot?",
              "si": "සමීක්ෂණ සැලැස්මේ කැබැල්ලට මාර්ග ප්‍රවේශයක් හෝ මාර්ග අයිතියක් පෙන්වා තිබේද?",
              "ta": "அளவை வரைபடம் துண்டுக்கு வீதி அணுகல் அல்லது பாதை உரிமையைக் காட்டுகிறதா?"}},
    {"id": "Q-SETBACKS", "check": "rule", "rule_prefix": "zoning_setbacks",
     "regulation_category": "density_far_coverage_setbacks",
     "text": {"en": "Do the proposed boundary setbacks meet the zone's minimum requirements?",
              "si": "යෝජිත මායිම් දුර කලාපයේ අවම අවශ්‍යතා සපුරාලන්නේද?",
              "ta": "முன்மொழியப்பட்ட எல்லை இடைவெளிகள் வலயத்தின் குறைந்தபட்ச தேவைகளைப் பூர்த்தி செய்கின்றனவா?"}},
    {"id": "Q-HEIGHT-COVERAGE", "check": "rule", "rule_prefix": "height_coverage_limits",
     "regulation_category": "density_far_coverage_setbacks",
     "text": {"en": "Are the proposed building height and plot coverage within the zone's limits?",
              "si": "යෝජිත ගොඩනැගිලි උස සහ බිම් ආවරණය කලාපයේ සීමාවන් තුළ තිබේද?",
              "ta": "முன்மொழியப்பட்ட கட்டிட உயரமும் நிலப்பரப்பு மூடுகையும் வலயத்தின் வரம்புகளுக்குள் உள்ளனவா?"}},
]


def _valid(q: Any) -> bool:
    if not isinstance(q, dict) or not isinstance(q.get("id"), str) or q.get("check") not in CHECKS:
        return False
    if not isinstance(q.get("text"), dict) or not q["text"].get("en"):
        return False
    check = q["check"]
    if check in {"match", "yes_no", "intake_verification"} and not q.get("doc_types"):
        return False
    if check == "match" and not (q.get("field") and q.get("compare_to")):
        return False
    if check == "yes_no" and q.get("expected") not in {"yes", "no"}:
        return False
    return not (check == "rule" and not q.get("rule_prefix"))


def questions_from(config: dict[str, Any]) -> tuple[list[dict[str, Any]], str, list[str]]:
    """Return (questions, source, rejected_ids). Malformed RuleSet entries are dropped and reported, never guessed."""
    configured = config.get("officer_questions")
    if not isinstance(configured, list) or not configured:
        return DEFAULT_QUESTIONS, "default", []
    good = [q for q in configured if _valid(q)]
    bad = [str(q.get("id", "?")) if isinstance(q, dict) else "?" for q in configured if not _valid(q)]
    return good, "ruleset", bad
