"""Built-in starting points: court-format presets and template skeletons (English + Marathi).

IMPORTANT: these are generic structures with {{placeholders}}, written without legal review.
They are stored as "Unverified" and the app says so wherever they appear. A practising
advocate must check and approve them (or replace them) before real use. No court rule,
section or citation is stated here.
"""

PRESETS = [
    {
        "code": "bombay-hc",
        "name_en": "Bombay High Court (starting values)",
        "name_mr": "मुंबई उच्च न्यायालय (प्रारंभिक मूल्ये)",
    },
    {
        "code": "maharashtra-district",
        "name_en": "Maharashtra District Courts (starting values)",
        "name_mr": "महाराष्ट्रातील जिल्हा न्यायालये (प्रारंभिक मूल्ये)",
    },
    {
        "code": "supreme-court",
        "name_en": "Supreme Court of India (starting values)",
        "name_mr": "भारताचे सर्वोच्च न्यायालय (प्रारंभिक मूल्ये)",
    },
]

PRESET_BLOCKS = {
    "cause_title": {
        "en": "IN THE {{court}}\n{{case_type}} No. {{case_number}}\n{{client_names}} … Applicant / Plaintiff\nVersus\n{{opposite_party}} … Respondent / Defendant",
        "mr": "{{court}} यांचे न्यायालयात\n{{case_type}} क्रमांक {{case_number}}\n{{client_names}} … अर्जदार / वादी\nविरुद्ध\n{{opposite_party}} … सामनेवाले / प्रतिवादी",
    },
    "verification": {
        "en": "VERIFICATION\nI, {{client_name}}, state that what is stated above is true to my knowledge and belief.\nPlace: ____________   Date: {{today}}",
        "mr": "सत्यापन\nमी, {{client_name}}, असे नमूद करतो/करते की वर लिहिलेला मजकूर माझ्या माहिती व समजुतीप्रमाणे खरा आहे.\nठिकाण: ____________   दिनांक: {{today}}",
    },
    "signature": {
        "en": "{{client_name}}\n(Signature)\n\nThrough: {{advocate_name}}, Advocate\nEnrolment No. {{enrolment_number}}",
        "mr": "{{client_name}}\n(सही)\n\nमार्फत: {{advocate_name}}, वकील\nसनद क्रमांक {{enrolment_number}}",
    },
}


def p(text: str, align: str | None = None, bold: bool = False) -> dict:
    node: dict = {"type": "paragraph"}
    if align:
        node["attrs"] = {"textAlign": align}
    if text:
        t: dict = {"type": "text", "text": text}
        if bold:
            t["marks"] = [{"type": "bold"}]
        node["content"] = [t]
    return node


def h(text: str, level: int = 2) -> dict:
    return {
        "type": "heading",
        "attrs": {"level": level, "textAlign": "center"},
        "content": [{"type": "text", "text": text}],
    }


def ol(*items: str) -> dict:
    return {
        "type": "orderedList",
        "attrs": {"start": 1},
        "content": [{"type": "listItem", "content": [p(i)]} for i in items],
    }


def doc(*nodes) -> dict:
    return {"type": "doc", "content": list(nodes)}


CAUSE_EN = [
    p("IN THE {{court}}", "center", True),
    p("{{case_type}} No. {{case_number}}", "center"),
    p("{{client_names}} … Applicant", "right"),
    p("Versus", "center"),
    p("{{opposite_party}} … Respondent", "right"),
]
CAUSE_MR = [
    p("{{court}} यांचे न्यायालयात", "center", True),
    p("{{case_type}} क्रमांक {{case_number}}", "center"),
    p("{{client_names}} … अर्जदार", "right"),
    p("विरुद्ध", "center"),
    p("{{opposite_party}} … सामनेवाले", "right"),
]
SIGN_EN = [
    p(""),
    p("Place: ____________", "left"),
    p("Date: {{today}}", "left"),
    p("{{advocate_name}}, Advocate for the Applicant", "right"),
]
SIGN_MR = [
    p(""),
    p("ठिकाण: ____________", "left"),
    p("दिनांक: {{today}}", "left"),
    p("{{advocate_name}}, अर्जदारातर्फे वकील", "right"),
]

TEMPLATES = [
    # --- Vakalatnama ---
    (
        "vakalatnama-en",
        "vakalatnama",
        "en",
        "Vakalatnama (skeleton)",
        doc(
            *CAUSE_EN,
            h("VAKALATNAMA"),
            p(
                "I/We, {{client_names}}, the above-named Applicant(s), appoint {{advocate_name}}, Advocate "
                "(Enrolment No. {{enrolment_number}}), of {{advocate_address}}, to appear, act and plead for me/us "
                "in the above matter and in all proceedings connected with it."
            ),
            p(
                "[Add here the powers given to the advocate, as required by the court and the advocate's practice. "
                "This paragraph must be completed and checked by the advocate.]"
            ),
            p("Accepted: {{advocate_name}}, Advocate", "right"),
            p("Signature of client(s): ____________", "left"),
            p("Date: {{today}}", "left"),
        ),
    ),
    (
        "vakalatnama-mr",
        "vakalatnama",
        "mr",
        "वकीलपत्र (आराखडा)",
        doc(
            *CAUSE_MR,
            h("वकीलपत्र"),
            p(
                "मी/आम्ही, {{client_names}}, वरील नमूद अर्जदार, याद्वारे {{advocate_name}}, वकील (सनद क्रमांक "
                "{{enrolment_number}}), पत्ता {{advocate_address}}, यांना वरील प्रकरणात व त्याच्याशी संबंधित सर्व "
                "कामकाजात माझ्या/आमच्या वतीने हजर राहण्यासाठी, काम पाहण्यासाठी व बाजू मांडण्यासाठी नेमत आहे/आहोत."
            ),
            p(
                "[वकिलांना दिलेले अधिकार येथे न्यायालयाच्या व वकिलांच्या पद्धतीनुसार लिहावेत. हा परिच्छेद वकिलांनी "
                "पूर्ण करून तपासणे आवश्यक आहे.]"
            ),
            p("स्वीकारले: {{advocate_name}}, वकील", "right"),
            p("पक्षकाराची सही: ____________", "left"),
            p("दिनांक: {{today}}", "left"),
        ),
    ),
    # --- Application ---
    (
        "application-en",
        "application",
        "en",
        "Application (general skeleton)",
        doc(
            *CAUSE_EN,
            h("APPLICATION FOR ____________"),
            p("The Applicant, {{client_name}}, respectfully submits as follows:"),
            ol(
                "[State the facts briefly.]",
                "[State the grounds for the request.]",
                "[State the urgency, if any.]",
            ),
            p("PRAYER", "left", True),
            p("It is therefore prayed that ____________."),
            *SIGN_EN,
        ),
    ),
    (
        "application-mr",
        "application",
        "mr",
        "अर्ज (सर्वसाधारण आराखडा)",
        doc(
            *CAUSE_MR,
            h("____________ साठी अर्ज"),
            p("अर्जदार {{client_name}} नम्रपणे खालीलप्रमाणे सादर करतात:"),
            ol("[थोडक्यात वस्तुस्थिती लिहा.]", "[मागणीची कारणे लिहा.]", "[तातडी असल्यास नमूद करा.]"),
            p("मागणी", "left", True),
            p("सबब विनंती की ____________."),
            *SIGN_MR,
        ),
    ),
    # --- Affidavit ---
    (
        "affidavit-en",
        "affidavit",
        "en",
        "Affidavit (skeleton)",
        doc(
            *CAUSE_EN,
            h("AFFIDAVIT"),
            p("I, {{client_name}}, residing at {{client_address}}, state on solemn affirmation as follows:"),
            ol("[Statement 1]", "[Statement 2]"),
            p("Solemnly affirmed at ____________ on {{today}}.", "left"),
            p("Deponent", "right"),
        ),
    ),
    (
        "affidavit-mr",
        "affidavit",
        "mr",
        "प्रतिज्ञापत्र (आराखडा)",
        doc(
            *CAUSE_MR,
            h("प्रतिज्ञापत्र"),
            p("मी, {{client_name}}, राहणार {{client_address}}, शपथेवर खालीलप्रमाणे नमूद करतो/करते:"),
            ol("[विधान १]", "[विधान २]"),
            p("____________ येथे दिनांक {{today}} रोजी प्रतिज्ञेवर लिहून दिले.", "left"),
            p("प्रतिज्ञापक", "right"),
        ),
    ),
    # --- Legal notice ---
    (
        "notice-en",
        "notice",
        "en",
        "Legal notice (skeleton)",
        doc(
            p("{{advocate_name}}, Advocate", "right", True),
            p("{{advocate_address}}", "right"),
            p("Date: {{today}}", "right"),
            p("To,"),
            p("{{opposite_party}}"),
            p("____________ (address)"),
            h("NOTICE"),
            p(
                "Under instructions from and on behalf of my client {{client_name}}, I give you notice as follows:"
            ),
            ol("[Facts]", "[What the client requires and by when]"),
            p("[Consequence if not complied with — to be written by the advocate.]"),
            p("{{advocate_name}}, Advocate for {{client_name}}", "right"),
        ),
    ),
    (
        "notice-mr",
        "notice",
        "mr",
        "कायदेशीर नोटीस (आराखडा)",
        doc(
            p("{{advocate_name}}, वकील", "right", True),
            p("{{advocate_address}}", "right"),
            p("दिनांक: {{today}}", "right"),
            p("प्रति,"),
            p("{{opposite_party}}"),
            p("____________ (पत्ता)"),
            h("नोटीस"),
            p("माझे पक्षकार {{client_name}} यांच्या सूचनेनुसार व त्यांच्या वतीने मी आपणास खालीलप्रमाणे नोटीस देत आहे:"),
            ol("[वस्तुस्थिती]", "[पक्षकाराची मागणी व मुदत]"),
            p("[पालन न केल्यास होणारी कार्यवाही — वकिलांनी लिहावी.]"),
            p("{{advocate_name}}, {{client_name}} यांचे वकील", "right"),
        ),
    ),
    # --- Written statement ---
    (
        "written-statement-en",
        "written_statement",
        "en",
        "Written statement (skeleton)",
        doc(
            *CAUSE_EN,
            h("WRITTEN STATEMENT ON BEHALF OF THE DEFENDANT"),
            p("The Defendant, {{client_name}}, submits this written statement as under:"),
            ol("[Preliminary objections, if any]", "[Para-wise reply]", "[Additional facts]"),
            p("PRAYER", "left", True),
            p("It is therefore prayed that ____________."),
            *SIGN_EN,
        ),
    ),
    (
        "written-statement-mr",
        "written_statement",
        "mr",
        "लेखी म्हणणे (आराखडा)",
        doc(
            *CAUSE_MR,
            h("प्रतिवादीतर्फे लेखी म्हणणे"),
            p("प्रतिवादी {{client_name}} खालीलप्रमाणे लेखी म्हणणे सादर करतात:"),
            ol("[प्राथमिक आक्षेप असल्यास]", "[परिच्छेदनिहाय उत्तर]", "[अधिकची वस्तुस्थिती]"),
            p("मागणी", "left", True),
            p("सबब विनंती की ____________."),
            *SIGN_MR,
        ),
    ),
    # --- Reply ---
    (
        "reply-en",
        "reply",
        "en",
        "Reply / Say (skeleton)",
        doc(
            *CAUSE_EN,
            h("REPLY ON BEHALF OF ____________"),
            p("The Respondent submits the following reply to the application dated ____________:"),
            ol("[Reply to para 1]", "[Reply to para 2]"),
            *SIGN_EN,
        ),
    ),
    (
        "reply-mr",
        "reply",
        "mr",
        "उत्तर / म्हणणे (आराखडा)",
        doc(
            *CAUSE_MR,
            h("____________ तर्फे उत्तर"),
            p("सामनेवाले दिनांक ____________ च्या अर्जास खालीलप्रमाणे उत्तर देतात:"),
            ol("[परिच्छेद १ चे उत्तर]", "[परिच्छेद २ चे उत्तर]"),
            *SIGN_MR,
        ),
    ),
    # --- Petition ---
    (
        "petition-en",
        "petition",
        "en",
        "Petition (skeleton)",
        doc(
            *CAUSE_EN,
            h("PETITION"),
            p("The Petitioner, {{client_name}}, states as follows:"),
            ol("[Parties]", "[Facts]", "[Grounds]"),
            p("PRAYERS", "left", True),
            ol("[Main prayer]", "[Interim prayer, if any]"),
            *SIGN_EN,
        ),
    ),
    (
        "petition-mr",
        "petition",
        "mr",
        "याचिका (आराखडा)",
        doc(
            *CAUSE_MR,
            h("याचिका"),
            p("याचिकाकर्ते {{client_name}} खालीलप्रमाणे नमूद करतात:"),
            ol("[पक्षकार]", "[वस्तुस्थिती]", "[कारणे]"),
            p("मागण्या", "left", True),
            ol("[मुख्य मागणी]", "[अंतरिम मागणी असल्यास]"),
            *SIGN_MR,
        ),
    ),
    # --- Agreement ---
    (
        "agreement-en",
        "agreement",
        "en",
        "Agreement (skeleton)",
        doc(
            h("AGREEMENT"),
            p("This agreement is made on {{today}} between:"),
            ol(
                '{{client_name}}, residing at {{client_address}} ("First Party")',
                '____________ ("Second Party")',
            ),
            p("The parties agree as follows:"),
            ol("[Term 1]", "[Term 2]"),
            p("Signed by the parties on the date written above."),
            p("First Party: ____________      Second Party: ____________"),
            p("Witnesses: 1. ____________   2. ____________"),
        ),
    ),
    (
        "agreement-mr",
        "agreement",
        "mr",
        "करारनामा (आराखडा)",
        doc(
            h("करारनामा"),
            p("हा करारनामा दिनांक {{today}} रोजी खालील पक्षांमध्ये करण्यात येत आहे:"),
            ol('{{client_name}}, राहणार {{client_address}} ("पहिला पक्ष")', '____________ ("दुसरा पक्ष")'),
            p("पक्षकार खालीलप्रमाणे मान्य करतात:"),
            ol("[अट १]", "[अट २]"),
            p("वर लिहिलेल्या दिनांकास पक्षकारांनी सह्या केल्या."),
            p("पहिला पक्ष: ____________      दुसरा पक्ष: ____________"),
            p("साक्षीदार: १. ____________   २. ____________"),
        ),
    ),
    # --- Letter ---
    (
        "letter-en",
        "letter",
        "en",
        "Letter to client (skeleton)",
        doc(
            p("Date: {{today}}", "right"),
            p("To,"),
            p("{{client_name}}"),
            p("{{client_address}}"),
            p("Subject: {{case_title}} ({{case_number}})", "left", True),
            p("Dear {{client_name}},"),
            p("[Write the update here.] The next date in the matter is {{next_hearing_date}}."),
            p("Regards,"),
            p("{{advocate_name}}, Advocate"),
        ),
    ),
    (
        "letter-mr",
        "letter",
        "mr",
        "पक्षकारास पत्र (आराखडा)",
        doc(
            p("दिनांक: {{today}}", "right"),
            p("प्रति,"),
            p("{{client_name}}"),
            p("{{client_address}}"),
            p("विषय: {{case_title}} ({{case_number}})", "left", True),
            p("{{client_name}} यांस,"),
            p("[येथे माहिती लिहा.] प्रकरणातील पुढील तारीख {{next_hearing_date}} आहे."),
            p("आपला,"),
            p("{{advocate_name}}, वकील"),
        ),
    ),
]
