"""'Describe your problem' -> suggested practice areas and district (A6.6).

This only sorts a client towards suitable kinds of advocates. It never says what law applies,
what the outcome may be, or gives any advice. The disclaimer is always returned with results.

Engines (adapter):
- rules (default, no AI): keyword lists in English, Marathi and Hindi.
- ollama (optional, free, local): asks a local model to pick codes *from our list only*; any
  error, timeout or invalid answer falls back to the rules.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.request
from dataclasses import dataclass, field

from django.conf import settings

log = logging.getLogger(__name__)

DISCLAIMER = {
    "en": "This is only to help you find an advocate. It is not legal advice.",
    "mr": "हे फक्त योग्य वकील शोधण्यासाठी मदत आहे. हा कायदेशीर सल्ला नाही.",
    "hi": "यह केवल वकील खोजने में मदद के लिए है। यह कानूनी सलाह नहीं है।",
}

# Practice-area code -> words people use (lower case). Routing words only, not legal terms of art.
KEYWORDS: dict[str, list[str]] = {
    "family": [
        "divorce",
        "marriage",
        "husband",
        "wife",
        "custody",
        "maintenance",
        "alimony",
        "dowry",
        "domestic violence",
        "घटस्फोट",
        "लग्न",
        "विवाह",
        "पती",
        "पत्नी",
        "नवरा",
        "बायको",
        "पोटगी",
        "हुंडा",
        "मुलांचा ताबा",
        "कौटुंबिक हिंसा",
        "तलाक",
        "शादी",
        "पति",
        "गुजारा भत्ता",
        "दहेज",
        "घरेलू हिंसा",
    ],
    "criminal": [
        "police",
        "fir",
        "arrest",
        "bail",
        "theft",
        "assault",
        "cheating",
        "murder",
        "threat",
        "complaint against",
        "पोलीस",
        "पोलिस",
        "एफआयआर",
        "अटक",
        "जामीन",
        "चोरी",
        "मारहाण",
        "फसवणूक",
        "धमकी",
        "गुन्हा",
        "पुलिस",
        "गिरफ्तार",
        "जमानत",
        "मारपीट",
        "धोखा",
        "धमकी",
        "अपराध",
    ],
    "property": [
        "property",
        "land",
        "plot",
        "flat",
        "house",
        "partition",
        "possession",
        "encroachment",
        "builder",
        "tenant",
        "rent",
        "मालमत्ता",
        "जमीन",
        "प्लॉट",
        "फ्लॅट",
        "वाटणी",
        "ताबा",
        "अतिक्रमण",
        "बिल्डर",
        "भाडेकरू",
        "भाडे",
        "सातबारा",
        "संपत्ति",
        "ज़मीन",
        "जमीन",
        "मकान",
        "बंटवारा",
        "कब्ज़ा",
        "किरायेदार",
        "किराया",
    ],
    "consumer": [
        "consumer",
        "defective",
        "refund",
        "warranty",
        "insurance claim",
        "service provider",
        "online order",
        "ग्राहक",
        "सदोष",
        "परतावा",
        "वॉरंटी",
        "विमा",
        "उपभोक्ता",
        "रिफंड",
        "बीमा",
    ],
    "labour": [
        "salary",
        "wages",
        "employer",
        "terminated",
        "dismissed",
        "gratuity",
        "provident fund",
        "pf",
        "factory",
        "पगार",
        "वेतन",
        "नोकरीतून काढले",
        "ग्रॅच्युइटी",
        "भविष्य निर्वाह",
        "कामगार",
        "तनख्वाह",
        "नौकरी से निकाला",
        "मज़दूरी",
        "मजदूर",
    ],
    "cheque-bounce": [
        "cheque bounce",
        "cheque bounced",
        "dishonour",
        "चेक बाउन्स",
        "धनादेश",
        "चेक परत",
        "चेक बाउंस",
    ],
    "motor-accident": [
        "accident",
        "vehicle",
        "hit by",
        "injured in accident",
        "अपघात",
        "गाडी",
        "वाहन",
        "दुर्घटना",
        "एक्सीडेंट",
    ],
    "revenue": [
        "7/12",
        "mutation",
        "ferfar",
        "tahsildar",
        "सातबारा",
        "फेरफार",
        "तहसीलदार",
        "७/१२",
        "खसरा",
        "नामांतरण",
    ],
    "service": [
        "government job",
        "transfer order",
        "promotion",
        "pension",
        "सरकारी नोकरी",
        "बदली",
        "पदोन्नती",
        "निवृत्तीवेतन",
        "पेन्शन",
    ],
    "banking": ["loan", "bank", "recovery", "emi", "npa", "कर्ज", "बँक", "वसुली", "हप्ता", "लोन", "बैंक", "वसूली"],
    "cyber": [
        "online fraud",
        "hacked",
        "upi fraud",
        "social media",
        "otp",
        "सायबर",
        "ऑनलाइन फसवणूक",
        "हॅक",
        "साइबर",
        "ऑनलाइन धोखा",
    ],
    "cooperative": ["housing society", "co-operative", "society", "सोसायटी", "सहकारी", "गृहनिर्माण संस्था"],
    "tax": ["income tax", "gst", "tax notice", "आयकर", "जीएसटी", "कर नोटीस", "टैक्स"],
    "civil": [
        "recovery of money",
        "civil suit",
        "injunction",
        "agreement",
        "contract",
        "दिवाणी दावा",
        "करार",
        "मनाई",
        "अनुबंध",
    ],
}

FOLLOW_UPS = {
    "where": {
        "en": "Which district is this about?",
        "mr": "हे कोणत्या जिल्ह्यातील आहे?",
        "hi": "यह किस ज़िले से जुड़ा है?",
    },
    "when": {
        "en": "When did it happen (roughly)?",
        "mr": "हे साधारण कधी घडले?",
        "hi": "यह लगभग कब हुआ?",
    },
    "type": {
        "en": "Which of these is closest to your problem?",
        "mr": "तुमची अडचण यांपैकी कशाच्या सर्वात जवळ आहे?",
        "hi": "आपकी समस्या इनमें से किसके सबसे करीब है?",
    },
    "mode": {
        "en": "Would you like to meet in person or online?",
        "mr": "तुम्हाला प्रत्यक्ष भेटायचे आहे की ऑनलाइन?",
        "hi": "आप आमने-सामने मिलना चाहेंगे या ऑनलाइन?",
    },
}


@dataclass
class Triage:
    practice_areas: list[str]
    district: str
    follow_up: list[dict]
    disclaimer: str
    source: str = "rules"
    reasons: dict[str, list[str]] = field(default_factory=dict)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower())


def _districts():
    from apps.core.models import Court

    out = {}
    for c in Court.objects.exclude(district="").values_list("district", flat=True).distinct():
        out[c.lower()] = c
    return out


DISTRICT_MR = {
    "पुणे": "Pune",
    "मुंबई": "Mumbai",
    "ठाणे": "Thane",
    "नागपूर": "Nagpur",
    "नाशिक": "Nashik",
    "सातारा": "Satara",
    "सांगली": "Sangli",
    "कोल्हापूर": "Kolhapur",
    "सोलापूर": "Solapur",
    "औरंगाबाद": "Chhatrapati Sambhajinagar",
    "छत्रपती संभाजीनगर": "Chhatrapati Sambhajinagar",
    "अहमदनगर": "Ahilyanagar",
    "अहिल्यानगर": "Ahilyanagar",
    "रत्नागिरी": "Ratnagiri",
    "जळगाव": "Jalgaon",
    "लातूर": "Latur",
    "नांदेड": "Nanded",
    "अमरावती": "Amravati",
    "अकोला": "Akola",
    "रायगड": "Raigad",
    "पालघर": "Palghar",
    "बीड": "Beed",
    "धुळे": "Dhule",
    "जालना": "Jalna",
    "पुणे शहर": "Pune",
    "चंद्रपूर": "Chandrapur",
    "वर्धा": "Wardha",
    "यवतमाळ": "Yavatmal",
}


def find_district(text: str) -> str:
    low = _norm(text)
    for word, name in DISTRICT_MR.items():
        if word in text:
            return name
    for key, name in _districts().items():
        if re.search(rf"\b{re.escape(key)}\b", low):
            return name
    return ""


def by_rules(text: str) -> tuple[list[str], dict[str, list[str]]]:
    low = _norm(text)
    scores: dict[str, list[str]] = {}
    for code, words in KEYWORDS.items():
        for w in words:
            pattern = rf"(?<![\w]){re.escape(w)}(?![\w])" if w.isascii() else re.escape(w)
            if re.search(pattern, low):
                scores.setdefault(code, []).append(w)
    ranked = sorted(scores, key=lambda c: (-len(scores[c]), list(KEYWORDS).index(c)))
    return ranked[:3], {c: scores[c][:3] for c in ranked[:3]}


def by_ollama(text: str, allowed: list[str]) -> list[str] | None:
    """Ask a local Ollama model to choose codes from `allowed` only. None on any problem."""
    prompt = (
        "You sort a person's problem into kinds of lawyer. Reply with JSON only: "
        '{"areas": [codes]} using at most 3 codes from this list and nothing else: '
        f"{', '.join(allowed)}. Do not give advice.\n\nProblem: {text[:2000]}"
    )
    body = json.dumps(
        {"model": settings.OLLAMA_MODEL, "prompt": prompt, "stream": False, "format": "json"}
    ).encode()
    req = urllib.request.Request(  # noqa: S310 - fixed local URL from settings
        f"{settings.OLLAMA_URL.rstrip('/')}/api/generate",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=settings.OLLAMA_TIMEOUT) as resp:  # noqa: S310
            answer = json.loads(json.loads(resp.read().decode("utf-8")).get("response") or "{}")
    except Exception as exc:  # noqa: BLE001 - any failure falls back to the rules
        log.info("ollama triage unavailable: %s", type(exc).__name__)
        return None
    areas = answer.get("areas") if isinstance(answer, dict) else None
    if not isinstance(areas, list):
        return None
    picked = [a for a in areas if isinstance(a, str) and a in allowed]
    return list(dict.fromkeys(picked))[:3] or None


def triage(text: str, language: str = "en") -> Triage:
    from apps.core.models import PracticeArea

    lang = language if language in DISCLAIMER else "en"
    areas, reasons = by_rules(text)
    source = "rules"
    if settings.TRIAGE_ENGINE == "ollama":
        allowed = list(PracticeArea.objects.values_list("code", flat=True))
        ai = by_ollama(text, allowed)
        if ai:
            areas, source = ai, "ollama"
    district = find_district(text)
    follow_up = []
    if not district:
        follow_up.append({"key": "where", "question": FOLLOW_UPS["where"][lang], "kind": "district"})
    follow_up.append({"key": "when", "question": FOLLOW_UPS["when"][lang], "kind": "date"})
    if len(areas) != 1:
        follow_up.append({"key": "type", "question": FOLLOW_UPS["type"][lang], "kind": "practice_area"})
    follow_up.append({"key": "mode", "question": FOLLOW_UPS["mode"][lang], "kind": "mode"})
    return Triage(areas, district, follow_up[:4], DISCLAIMER[lang], source, reasons)
