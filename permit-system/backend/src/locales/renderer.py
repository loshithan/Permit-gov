"""Trilingual (en / si / ta) notification template renderer (FR-010, Constitution V)."""
from __future__ import annotations

import string
from typing import Any

LANGS = ("en", "si", "ta")

# template_key -> lang -> (subject, body). Placeholders use str.format names.
TEMPLATES: dict[str, dict[str, tuple[str, str]]] = {
    "case_submitted": {
        "en": ("Application submitted - {case_ref}", "Your building permit application ({case_ref}) has been submitted and is being processed. Current status: {status}."),
        "si": ("අයදුම්පත ඉදිරිපත් කරන ලදී - {case_ref}", "ඔබගේ ගොඩනැගිලි අවසර අයදුම්පත ({case_ref}) ඉදිරිපත් කර ඇති අතර සැකසෙමින් පවතී. වත්මන් තත්ත්වය: {status}."),
        "ta": ("விண்ணப்பம் சமர்ப்பிக்கப்பட்டது - {case_ref}", "உங்கள் கட்டிட அனுமதி விண்ணப்பம் ({case_ref}) சமர்ப்பிக்கப்பட்டு செயலாக்கப்படுகிறது. தற்போதைய நிலை: {status}."),
    },
    "fee_notice": {
        "en": ("Processing fee notice - {case_ref}", "Your processing fee is {amount} {currency} (calculated from rule set {ruleset_version}). Please pay and ask the Local Authority to confirm payment."),
        "si": ("සැකසුම් ගාස්තු දැන්වීම - {case_ref}", "ඔබගේ සැකසුම් ගාස්තුව {amount} {currency} වේ (රීති කට්ටලය {ruleset_version} අනුව ගණනය කර ඇත). කරුණාකර ගෙවා ගෙවීම තහවුරු කරන ලෙස පළාත් පාලන ආයතනයෙන් ඉල්ලන්න."),
        "ta": ("செயலாக்கக் கட்டண அறிவிப்பு - {case_ref}", "உங்கள் செயலாக்கக் கட்டணம் {amount} {currency} (விதித் தொகுப்பு {ruleset_version} படி கணக்கிடப்பட்டது). தயவுசெய்து செலுத்தி, உள்ளூராட்சி நிறுவனத்தின் உறுதிப்படுத்தலைப் பெறுங்கள்."),
    },
    "info_requested": {
        "en": ("Additional information required - {case_ref}", "The officer needs more information: {message}. Please respond through the portal."),
        "si": ("අමතර තොරතුරු අවශ්‍යයි - {case_ref}", "නිලධාරියාට වැඩි තොරතුරු අවශ්‍යයි: {message}. කරුණාකර ද්වාරය හරහා ප්‍රතිචාර දක්වන්න."),
        "ta": ("கூடுதல் தகவல் தேவை - {case_ref}", "அதிகாரிக்கு மேலதிக தகவல் தேவை: {message}. தயவுசெய்து இணையதளம் மூலம் பதிலளிக்கவும்."),
    },
    "entitlement_refused": {
        "en": ("State land entitlement not confirmed - {case_ref}", "The Divisional Secretariat could not confirm your entitlement. Reason recorded by the Land Officer: {reason}. You may file an appeal within the configured window."),
        "si": ("රාජ්‍ය ඉඩම් අයිතිය තහවුරු කර නැත - {case_ref}", "ප්‍රාදේශීය ලේකම් කාර්යාලයට ඔබගේ අයිතිය තහවුරු කළ නොහැකි විය. ඉඩම් නිලධාරියා සටහන් කළ හේතුව: {reason}. නියමිත කාලය තුළ අභියාචනයක් ගොනු කළ හැක."),
        "ta": ("அரச காணி உரிமை உறுதிப்படுத்தப்படவில்லை - {case_ref}", "உங்கள் உரிமையைப் பிரதேச செயலகத்தால் உறுதிப்படுத்த முடியவில்லை. காணி அதிகாரி பதிவு செய்த காரணம்: {reason}. குறித்த காலத்திற்குள் மேன்முறையீடு செய்யலாம்."),
    },
    "case_rejected": {
        "en": ("Application refused - {case_ref}", "Your application was refused by an authorised officer. Reason: {reason}. You may file an appeal within the configured window."),
        "si": ("අයදුම්පත ප්‍රතික්ෂේප විය - {case_ref}", "ඔබගේ අයදුම්පත බලයලත් නිලධාරියෙකු විසින් ප්‍රතික්ෂේප කරන ලදී. හේතුව: {reason}. නියමිත කාලය තුළ අභියාචනයක් ගොනු කළ හැක."),
        "ta": ("விண்ணப்பம் நிராகரிக்கப்பட்டது - {case_ref}", "உங்கள் விண்ணப்பம் அங்கீகரிக்கப்பட்ட அதிகாரியால் நிராகரிக்கப்பட்டது. காரணம்: {reason}. குறித்த காலத்திற்குள் மேன்முறையீடு செய்யலாம்."),
    },
    "permit_issued": {
        "en": ("Development permit issued - {permit_no}", "Your development permit {permit_no} for case {case_ref} has been issued and is valid until {valid_until}."),
        "si": ("සංවර්ධන බලපත්‍රය නිකුත් කරන ලදී - {permit_no}", "{case_ref} සඳහා ඔබගේ සංවර්ධන බලපත්‍රය {permit_no} නිකුත් කර ඇති අතර {valid_until} දක්වා වලංගු වේ."),
        "ta": ("அபிவிருத்தி அனுமதிப்பத்திரம் வழங்கப்பட்டது - {permit_no}", "{case_ref} க்கான உங்கள் அபிவிருத்தி அனுமதிப்பத்திரம் {permit_no} வழங்கப்பட்டுள்ளது; {valid_until} வரை செல்லுபடியாகும்."),
    },
    "coc_issued": {
        "en": ("Certificate of Conformity issued - {coc_no}", "Certificate of Conformity {coc_no} has been issued for case {case_ref}."),
        "si": ("අනුකූලතා සහතිකය නිකුත් කරන ලදී - {coc_no}", "{case_ref} සඳහා අනුකූලතා සහතිකය {coc_no} නිකුත් කර ඇත."),
        "ta": ("இணக்கச் சான்றிதழ் வழங்கப்பட்டது - {coc_no}", "{case_ref} க்கான இணக்கச் சான்றிதழ் {coc_no} வழங்கப்பட்டுள்ளது."),
    },
    "deviation_notice": {
        "en": ("Deviation notice - {case_ref}", "The inspection found deviations from the approved plans:\n{deviations}\nPlease remediate and resubmit your Certificate of Conformity request."),
        "si": ("අපගමන දැන්වීම - {case_ref}", "පරීක්ෂාවේදී අනුමත සැලසුම්වලින් අපගමනයන් හමු විය:\n{deviations}\nකරුණාකර නිවැරදි කර අනුකූලතා සහතික ඉල්ලීම නැවත ඉදිරිපත් කරන්න."),
        "ta": ("விலகல் அறிவிப்பு - {case_ref}", "ஆய்வில் அங்கீகரிக்கப்பட்ட திட்டங்களிலிருந்து விலகல்கள் கண்டறியப்பட்டன:\n{deviations}\nதயவுசெய்து சரிசெய்து இணக்கச் சான்றிதழ் கோரிக்கையை மீண்டும் சமர்ப்பிக்கவும்."),
    },
    "clearance_request": {
        "en": ("Clearance request - {case_ref} - {agency}", "A clearance is requested from {agency} for case {case_ref}. Please reply to this email or use the portal link: {portal_link}. Response due by {due_at}."),
        "si": ("අනුමැති ඉල්ලීම - {case_ref} - {agency}", "{case_ref} සඳහා {agency} වෙතින් අනුමැතියක් ඉල්ලා සිටී. කරුණාකර මෙම ඊමේල් පණිවිඩයට පිළිතුරු දෙන්න හෝ ද්වාර සබැඳිය භාවිත කරන්න: {portal_link}. {due_at} දක්වා ප්‍රතිචාර දැක්විය යුතුය."),
        "ta": ("அனுமதி கோரிக்கை - {case_ref} - {agency}", "{case_ref} க்கு {agency} இடமிருந்து அனுமதி கோரப்படுகிறது. இந்த மின்னஞ்சலுக்குப் பதிலளிக்கவும் அல்லது இணையதள இணைப்பைப் பயன்படுத்தவும்: {portal_link}. {due_at} க்குள் பதில் தேவை."),
    },
    "clearance_chase": {
        "en": ("Reminder {n}: clearance request - {case_ref} - {agency}", "This is reminder number {n} for the pending clearance for case {case_ref}. Portal: {portal_link}."),
        "si": ("මතක්කිරීම {n}: අනුමැති ඉල්ලීම - {case_ref} - {agency}", "{case_ref} සඳහා ඉතිරි අනුමැතිය සම්බන්ධ {n} වන මතක්කිරීම මෙයයි. ද්වාරය: {portal_link}."),
        "ta": ("நினைவூட்டல் {n}: அனுமதி கோரிக்கை - {case_ref} - {agency}", "{case_ref} க்கான நிலுவையில் உள்ள அனுமதிக்கான {n} ஆவது நினைவூட்டல் இது. இணையதளம்: {portal_link}."),
    },
    "expiry_reminder": {
        "en": ("Permit expiry reminder - {permit_no}", "Your permit {permit_no} expires on {valid_until} ({days} days left). If construction has started you may request an extension through the portal."),
        "si": ("බලපත්‍ර කල් ඉකුත්වීමේ මතක්කිරීම - {permit_no}", "ඔබගේ බලපත්‍රය {permit_no} {valid_until} දින කල් ඉකුත් වේ (දින {days}ක් ඉතිරිය). ඉදිකිරීම් ආරම්භ කර ඇත්නම් ද්වාරය හරහා දීර්ඝ කිරීමක් ඉල්ලිය හැක."),
        "ta": ("அனுமதிப்பத்திர காலாவதி நினைவூட்டல் - {permit_no}", "உங்கள் அனுமதிப்பத்திரம் {permit_no} {valid_until} அன்று காலாவதியாகும் ({days} நாட்கள் மீதம்). கட்டுமானம் தொடங்கியிருந்தால் இணையதளம் மூலம் நீட்டிப்பு கோரலாம்."),
    },
    "permit_expired": {
        "en": ("Permit expired - {permit_no}", "Your permit {permit_no} expired on {valid_until}. You may request renewal within the grace period if eligible."),
        "si": ("බලපත්‍රය කල් ඉකුත් විය - {permit_no}", "ඔබගේ බලපත්‍රය {permit_no} {valid_until} දින කල් ඉකුත් විය. සුදුසුකම් ඇත්නම් සහන කාලය තුළ අලුත් කිරීමක් ඉල්ලිය හැක."),
        "ta": ("அனுமதிப்பத்திரம் காலாவதியானது - {permit_no}", "உங்கள் அனுமதிப்பத்திரம் {permit_no} {valid_until} அன்று காலாவதியானது. தகுதியிருந்தால் சலுகைக் காலத்திற்குள் புதுப்பிக்கக் கோரலாம்."),
    },
    "appeal_received": {
        "en": ("Appeal received - {case_ref}", "Your appeal for case {case_ref} was received and will be reviewed by a human officer."),
        "si": ("අභියාචනය ලැබුණි - {case_ref}", "{case_ref} සඳහා ඔබගේ අභියාචනය ලැබුණු අතර මිනිස් නිලධාරියෙකු විසින් සමාලෝචනය කරනු ලැබේ."),
        "ta": ("மேன்முறையீடு பெறப்பட்டது - {case_ref}", "{case_ref} க்கான உங்கள் மேன்முறையீடு பெறப்பட்டது; மனித அதிகாரி ஒருவரால் மீளாய்வு செய்யப்படும்."),
    },
    "renewal_decision": {
        "en": ("Renewal decision - {permit_no}", "Decision on your renewal request for permit {permit_no}: {outcome}. New expiry: {valid_until}."),
        "si": ("අලුත් කිරීමේ තීරණය - {permit_no}", "බලපත්‍රය {permit_no} සඳහා ඔබගේ අලුත් කිරීමේ ඉල්ලීම පිළිබඳ තීරණය: {outcome}. නව කල් ඉකුත්වීම: {valid_until}."),
        "ta": ("புதுப்பித்தல் முடிவு - {permit_no}", "அனுமதிப்பத்திரம் {permit_no} புதுப்பித்தல் கோரிக்கை மீதான முடிவு: {outcome}. புதிய காலாவதி: {valid_until}."),
    },
    "retention_notice": {
        "en": ("Data retention notice", "Personal data for case {case_ref} has been anonymised under the retention policy."),
        "si": ("දත්ත රඳවා ගැනීමේ දැන්වීම", "{case_ref} සඳහා පුද්ගලික දත්ත රඳවා ගැනීමේ ප්‍රතිපත්තිය යටතේ නිර්නාමික කර ඇත."),
        "ta": ("தரவு தக்கவைப்பு அறிவிப்பு", "{case_ref} க்கான தனிப்பட்ட தரவு தக்கவைப்புக் கொள்கையின் கீழ் அடையாளம் நீக்கப்பட்டது."),
    },
}

STATE_LABELS: dict[str, dict[str, str]] = {
    s: {"en": en, "si": si, "ta": ta} for s, (en, si, ta) in {
        "DRAFT": ("Draft", "කෙටුම්පත", "வரைவு"),
        "SUBMITTED": ("Submitted", "ඉදිරිපත් කළා", "சமர்ப்பிக்கப்பட்டது"),
        "ENTITLEMENT_CHECK": ("State land entitlement check", "රාජ්‍ය ඉඩම් අයිතිය පරීක්ෂාව", "அரச காணி உரிமை சரிபார்ப்பு"),
        "ENTITLEMENT_CONFIRMED": ("Entitlement confirmed", "අයිතිය තහවුරු කළා", "உரிமை உறுதிசெய்யப்பட்டது"),
        "REGISTERED": ("Registered", "ලියාපදිංචි කළා", "பதிவு செய்யப்பட்டது"),
        "UNDER_REVIEW": ("Under review", "සමාලෝචනයේ", "மீளாய்வில்"),
        "AWAITING_CLEARANCES": ("Awaiting clearances", "අනුමැති බලාපොරොත්තුවෙන්", "அனுமதிகளுக்காகக் காத்திருப்பு"),
        "INSPECTION": ("Site inspection", "ස්ථාන පරීක්ෂාව", "தள ஆய்வு"),
        "DECISION_PENDING": ("Decision pending", "තීරණය බලාපොරොත්තුවෙන්", "முடிவு நிலுவையில்"),
        "APPROVED": ("Approved", "අනුමත", "அங்கீகரிக்கப்பட்டது"),
        "REJECTED": ("Refused", "ප්‍රතික්ෂේප", "நிராகரிக்கப்பட்டது"),
        "ESCALATED_TO_UDA": ("Escalated to UDA", "නාසං අධිකාරියට යොමු කළා", "UDA க்கு அனுப்பப்பட்டது"),
        "UDA_DECISION": ("UDA decision recorded", "UDA තීරණය සටහන්", "UDA முடிவு பதிவு"),
        "PERMIT_ISSUED": ("Permit issued", "බලපත්‍රය නිකුත් කළා", "அனுமதிப்பத்திரம் வழங்கப்பட்டது"),
        "CONSTRUCTION": ("Under construction", "ඉදිකිරීම් කරමින්", "கட்டுமானத்தில்"),
        "COC_REQUESTED": ("CoC requested", "අනුකූලතා සහතිකය ඉල්ලා ඇත", "இணக்கச் சான்றிதழ் கோரப்பட்டது"),
        "COC_INSPECTION": ("CoC inspection", "සහතික පරීක්ෂාව", "சான்றிதழ் ஆய்வு"),
        "COC_ISSUED": ("CoC issued", "සහතිකය නිකුත් කළා", "சான்றிதழ் வழங்கப்பட்டது"),
        "DEVIATIONS_FOUND": ("Deviations found", "අපගමන හමු විය", "விலகல்கள் கண்டறியப்பட்டன"),
        "INFO_REQUESTED": ("Information requested", "තොරතුරු ඉල්ලා ඇත", "தகவல் கோரப்பட்டது"),
        "PERMIT_EXPIRED": ("Permit expired", "බලපත්‍රය කල් ඉකුත් විය", "அனுமதிப்பத்திரம் காலாவதியானது"),
        "RENEWAL_REQUESTED": ("Renewal requested", "අලුත් කිරීම ඉල්ලා ඇත", "புதுப்பித்தல் கோரப்பட்டது"),
        "APPEAL": ("Appeal under review", "අභියාචනය සමාලෝචනයේ", "மேன்முறையீடு மீளாய்வில்"),
    }.items()
}


class MissingTemplateError(KeyError):
    pass


def placeholders(text: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(text) if f}


def render(template_key: str, lang: str, params: dict[str, Any]) -> tuple[str, str]:
    """Render subject/body. Never silently falls back to another language (SC-004)."""
    try:
        subject, body = TEMPLATES[template_key][lang]
    except KeyError as e:
        raise MissingTemplateError(f"{template_key}/{lang}") from e
    safe = {k: ("" if v is None else v) for k, v in params.items()}
    return subject.format(**safe), body.format(**safe)


def state_label(state: str, lang: str) -> str:
    return STATE_LABELS[state][lang]
