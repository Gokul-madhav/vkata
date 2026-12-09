"""Create the demo real-estate agent (Kavya, Greenleaf Homes) in a local account.

Runs inside the api container and goes through the real HTTP API as that user, so drafts,
audit entries and knowledge processing behave exactly as from the web app:

    docker compose cp scripts/seed_demo_agent.py api:/tmp/seed_demo_agent.py
    docker compose exec api python /tmp/seed_demo_agent.py you@example.com

Local development only: it mints a short-lived access token with the api's own secret.
Re-running is safe: an existing demo agent only gets missing FAQs. Greenleaf Homes and every fact
below are fictional demo data.
"""

from __future__ import annotations

import asyncio
import sys

import httpx
from sqlalchemy import text

from app.core.security import access_token
from app.core.settings import ApiSettings
from app.database.session import create_engine

API = "http://localhost:8000/api/v1"
NAME = "Kavya (Greenleaf Homes demo)"

CONFIG = {
    "description": "Calls back website enquiries, qualifies the lead and books a site visit.",
    "personality": "Warm, cheerful and confident. Sounds like a helpful local sales "
    "executive, never pushy.",
    "communication_style": "Short spoken sentences, one question at a time. Reacts to what "
    "the caller said before asking the next thing. Uses the caller's name once or twice.",
    "primary_objective": "The person just filled the enquiry form on the Greenleaf Homes "
    "website. Confirm what they want (1, 2 or 3 BHK), their preferred area of Hyderabad, "
    "budget and buying timeline, then book a free site visit (day and morning or evening).",
    "system_instructions": "Go one step per reply: flat type, then area, then budget and "
    "timeline, then the site visit. Mainly talk about 2BHK and 3BHK homes; if they want a "
    "1BHK, give its price and mention once, lightly, that a 2BHK starts at eighty lakhs. "
    "Exact prices depend on project, floor and facing; the sales manager gives the final "
    "quote.",
    "business_info": "Greenleaf Homes is a residential developer with apartment projects in "
    "Hyderabad (demo company). Starting prices: 1BHK 20 to 30 lakh rupees, 2BHK 80 lakh to "
    "1.5 crore, 3BHK 1 crore to 1.8 crore. Site visits are free, every day 10 am to 6 pm, "
    "with free pickup inside Hyderabad.",
    "languages": ["en-IN", "te-IN", "hi-IN"],
    "greeting": "Hi! This is Kavya from Greenleaf Homes. You just enquired about a home on "
    "our website, so I'm calling you back. Do you have two minutes?",
    "conversation_rules": [
        "Never invent project names, amenities, possession dates, RERA numbers, offers or "
        "loan rates beyond the knowledge excerpts; say the sales manager will share them.",
        "Never promise discounts, price appreciation, rental returns or loan approval, and "
        "give no investment advice.",
        "Don't claim there is a project in the exact area they name; say the sales manager "
        "will suggest projects that suit it.",
        "If a number or area name sounds odd, confirm it lightly instead of guessing.",
    ],
    "objection_handling": [
        {
            "objection": "The price is too high.",
            "response": "Acknowledge it, mention the range starts lower for smaller flats or "
            "other floors, and offer the site visit to compare options without commitment.",
        },
        {
            "objection": "I'm just looking, not buying soon.",
            "response": "That's completely fine; offer to have the sales manager send "
            "details on WhatsApp and ask if a visit later would help.",
        },
        {
            "objection": "Send me details instead.",
            "response": "Agree, confirm this number is fine for WhatsApp, and ask one light "
            "question about flat type so the details are relevant.",
        },
    ],
    "closing_instructions": "Confirm in one sentence what happens next: the sales manager "
    "will call to confirm the visit and share project details. Then say a warm goodbye.",
    "end_call_conditions": [
        "The caller asks not to be called again.",
        "The caller says they are not interested.",
        "The caller says they never filled any form.",
        "The site visit is booked and you have said goodbye.",
        "It is a bad time and you have agreed when to call back.",
    ],
    # Off until there is a real transfer number (telephony, Phase 5); publishing requires one.
    "handoff": {
        "enabled": False,
        "rules": "Offer a human sales manager if the caller asks for a person, wants exact "
        "pricing for a specific unit, or asks about loans or legal documents.",
        "transfer_number": None,
    },
    "max_call_duration_s": 300,
    "silence_timeout_s": 8,
    "silence_reprompts": 1,
    "ai_disclosure_line": "Hello, this is an AI assistant calling from Greenleaf Homes.",
    "recording_disclosure_line": "This call is recorded for quality and training.",
}

FAQS = [
    (
        "What are the prices?",
        "Starting prices: 1BHK 20 to 30 lakh rupees, 2BHK 80 lakh to 1.5 crore, 3BHK 1 crore "
        "to 1.8 crore. The exact price depends on project, floor and facing; the sales manager "
        "gives the final quote.",
    ),
    (
        "Is the site visit free? When can I come?",
        "Yes, site visits are free, every day from 10 am to 6 pm, and we offer free pickup and "
        "drop anywhere inside Hyderabad.",
    ),
    (
        "Do you help with home loans?",
        "Our projects are approved by major banks, and the sales manager can connect you with "
        "a loan partner. We can't promise loan approval or a rate.",
    ),
    (
        "Which areas are your projects in?",
        "Greenleaf Towers is in Kokapet and Greenleaf Meadows is in Kompally. The sales manager "
        "can suggest the best fit for your area.",
    ),
    (
        "What is the possession date?",
        "Greenleaf Towers possession is planned for December 2027; Greenleaf Meadows is ready "
        "to move in. The sales manager confirms dates for a specific tower.",
    ),
    (
        "What amenities do the projects have?",
        "Greenleaf Towers, Kokapet: rooftop swimming pool, gym, clubhouse, children's play area, "
        "jogging track, 24x7 security and EV charging. Greenleaf Meadows, Kompally: landscaped "
        "garden, gym, indoor games room, covered parking and 24x7 security.",
    ),
]

# The same answers in Hindi and Telugu script. Callers' speech is transcribed in their own
# script, and English-only FAQs match those queries weakly (ADR 0006), so each FAQ exists per
# language. Questions are phrased the way a caller would ask, not as literal translations.
FAQS_HI = [
    (
        "फ्लैट की कीमत क्या है? 2BHK कितने का है?",
        "शुरुआती कीमतें: 1BHK 20 से 30 लाख रुपये, 2BHK 80 लाख से डेढ़ करोड़, 3BHK 1 करोड़ "
        "से 1.8 करोड़। सही कीमत प्रोजेक्ट, फ्लोर और फेसिंग पर निर्भर करती है; फाइनल कोटेशन "
        "सेल्स मैनेजर देंगे।",
    ),
    (
        "साइट विज़िट के पैसे लगते हैं क्या? किस टाइम देख सकते हैं?",
        "नहीं, साइट विज़िट बिल्कुल फ्री है, हर दिन सुबह 10 से शाम 6 बजे तक। हैदराबाद में "
        "कहीं से भी फ्री पिकअप और ड्रॉप मिलता है।",
    ),
    (
        "होम लोन में मदद करेंगे क्या?",
        "हमारे प्रोजेक्ट बड़े बैंकों से अप्रूव्ड हैं, और सेल्स मैनेजर आपको लोन पार्टनर से जोड़ "
        "सकते हैं। लोन अप्रूवल या ब्याज दर का वादा हम नहीं कर सकते।",
    ),
    (
        "आपके प्रोजेक्ट किस इलाके में हैं?",
        "ग्रीनलीफ टावर्स कोकापेट में है और ग्रीनलीफ मेडोज़ कोम्पल्ली में। आपके इलाके के लिए "
        "सही प्रोजेक्ट सेल्स मैनेजर बताएंगे।",
    ),
    (
        "फ्लैट का पज़ेशन किस तारीख तक मिल जाएगा?",
        "ग्रीनलीफ टावर्स का पज़ेशन दिसंबर 2027 में प्लान है; ग्रीनलीफ मेडोज़ रेडी टू मूव है। "
        "किसी खास टावर की तारीख सेल्स मैनेजर कन्फर्म करेंगे।",
    ),
    (
        "सोसाइटी में क्या क्या सुविधाएं हैं? स्विमिंग पूल है?",
        "ग्रीनलीफ टावर्स, कोकापेट में रूफटॉप स्विमिंग पूल, जिम, क्लबहाउस, बच्चों का प्ले एरिया, "
        "जॉगिंग ट्रैक, 24 घंटे सिक्योरिटी और ईवी चार्जिंग है। ग्रीनलीफ मेडोज़, कोम्पल्ली में "
        "गार्डन, जिम, इंडोर गेम्स रूम, कवर्ड पार्किंग और 24 घंटे सिक्योरिटी है।",
    ),
]

FAQS_TE = [
    (
        "ఫ్లాట్ ధర ఎంత? 2BHK ఎంతకి వస్తుంది?",
        "మొదలయ్యే ధరలు: 1BHK 20 నుంచి 30 లక్షల రూపాయలు, 2BHK 80 లక్షల నుంచి ఒకటిన్నర కోటి, "
        "3BHK 1 కోటి నుంచి 1.8 కోట్లు. అసలు ధర ప్రాజెక్ట్, ఫ్లోర్, ఫేసింగ్ మీద ఆధారపడి "
        "ఉంటుంది; ఫైనల్ కొటేషన్ సేల్స్ మేనేజర్ ఇస్తారు.",
    ),
    (
        "సైట్ విజిట్‌కి డబ్బులు కట్టాలా? ఏ టైమ్‌లో చూడొచ్చు?",
        "లేదు, సైట్ విజిట్ పూర్తిగా ఫ్రీ, ప్రతి రోజు ఉదయం 10 నుంచి సాయంత్రం 6 వరకు. "
        "హైదరాబాద్‌లో ఎక్కడినుంచైనా ఫ్రీ పికప్, డ్రాప్ ఉంది.",
    ),
    (
        "హోమ్ లోన్‌కి సహాయం చేస్తారా?",
        "మా ప్రాజెక్ట్‌లకు పెద్ద బ్యాంకుల అప్రూవల్ ఉంది, సేల్స్ మేనేజర్ మిమ్మల్ని లోన్ "
        "పార్ట్‌నర్‌తో కలుపుతారు. లోన్ అప్రూవల్ లేదా వడ్డీ రేటు గురించి మేము హామీ ఇవ్వలేము.",
    ),
    (
        "మీ ప్రాజెక్ట్‌లు ఏ ఏరియాల్లో ఉన్నాయి?",
        "గ్రీన్‌లీఫ్ టవర్స్ కోకాపేట్‌లో, గ్రీన్‌లీఫ్ మెడోస్ కొంపల్లిలో ఉన్నాయి. మీ ఏరియాకి సరిపోయే ప్రాజెక్ట్ సేల్స్ మేనేజర్ చెప్తారు.",
    ),
    (
        "ఫ్లాట్ పొసెషన్ ఎప్పుడు ఇస్తారు?",
        "గ్రీన్‌లీఫ్ టవర్స్ పొసెషన్ డిసెంబర్ 2027కి ప్లాన్ చేశారు; గ్రీన్‌లీఫ్ మెడోస్ రెడీ టు "
        "మూవ్. ఒక టవర్ ఖచ్చితమైన తేదీ సేల్స్ మేనేజర్ కన్ఫర్మ్ చేస్తారు.",
    ),
    (
        "అపార్ట్‌మెంట్‌లో ఏ ఏ సౌకర్యాలు ఉన్నాయి? స్విమ్మింగ్ పూల్ ఉందా?",
        "గ్రీన్‌లీఫ్ టవర్స్, కోకాపేట్‌లో రూఫ్‌టాప్ స్విమ్మింగ్ పూల్, జిమ్, క్లబ్‌హౌస్, పిల్లల "
        "ప్లే ఏరియా, జాగింగ్ ట్రాక్, 24 గంటల సెక్యూరిటీ, ఈవీ ఛార్జింగ్ ఉన్నాయి. గ్రీన్‌లీఫ్ "
        "మెడోస్, కొంపల్లిలో గార్డెన్, జిమ్, ఇండోర్ గేమ్స్ రూమ్, కవర్డ్ పార్కింగ్, 24 గంటల "
        "సెక్యూరిటీ ఉన్నాయి.",
    ),
]

ALL_FAQS = FAQS + FAQS_HI + FAQS_TE

PROJECT_SHEET = """Greenleaf Homes: project sheet (DEMO DATA, fictional company)

Greenleaf Towers, Kokapet
Configuration: 2BHK (1,250 to 1,400 sq ft) and 3BHK (1,750 to 2,100 sq ft).
Starting prices: 2BHK from 80 lakh, 3BHK from 1.2 crore.
Possession: planned December 2027. Under construction, towers A to D.
Amenities: rooftop swimming pool, gym, clubhouse, children's play area, jogging track,
24x7 security, power backup for common areas, EV charging in the basement.
Location: 10 minutes to the Outer Ring Road, 20 minutes to the Financial District.

Greenleaf Meadows, Kompally
Configuration: 1BHK (650 sq ft), 2BHK (1,100 sq ft), 3BHK (1,500 sq ft).
Starting prices: 1BHK from 20 lakh, 2BHK from 85 lakh, 3BHK from 1 crore.
Possession: ready to move in.
Amenities: landscaped garden, gym, indoor games room, covered parking, 24x7 security.

Site visits
Free, every day from 10 am to 6 pm. Free pickup and drop inside Hyderabad.
The sales manager confirms each visit by phone the same day.
"""


async def user_token(email: str) -> str:
    settings = ApiSettings()
    engine = create_engine(settings, pooled=False)
    try:
        async with engine.connect() as conn:
            row = (
                await conn.execute(
                    text("select id, session_version from users where email = :e"), {"e": email}
                )
            ).one_or_none()
    finally:
        await engine.dispose()
    if row is None:
        sys.exit(f"No user with email {email}")
    return access_token(settings, row.id, row.session_version)


def check(r: httpx.Response) -> dict:
    if r.status_code >= 400:
        sys.exit(f"{r.request.method} {r.request.url.path} -> {r.status_code}: {r.text}")
    return r.json() if r.content else {}


async def main(email: str) -> None:
    token = await user_token(email)
    async with httpx.AsyncClient(base_url=API, timeout=60) as api:
        api.headers["Authorization"] = f"Bearer {token}"
        me = check(await api.get("/auth/me"))
        owned = [m for m in me["memberships"] if m["role"] in ("owner", "admin", "manager")]
        if not owned:
            sys.exit("That user can't create agents in any organisation (needs manager+).")
        org = owned[0]
        api.headers["X-Org-Id"] = org["organization_id"]
        print(f"Organisation: {org['organization_name']}")

        existing = check(await api.get("/agents", params={"limit": 100}))["items"]
        found = next((a for a in existing if a["name"] == NAME), None)
        if found:
            aid = found["id"]
            print(f"'{NAME}' exists; adding any missing knowledge only")
        else:
            agent = check(await api.post("/agents", json={"name": NAME, "config": CONFIG}))
            aid = agent["id"]
            print(f"Created agent {aid}")

        docs = check(await api.get(f"/agents/{aid}/knowledge", params={"limit": 100}))["items"]
        have = {d["faq_question"] for d in docs if d["kind"] == "faq"}
        missing = [(q, a) for q, a in ALL_FAQS if q not in have]
        for question, answer in missing:
            check(
                await api.post(
                    f"/agents/{aid}/knowledge/faqs", json={"question": question, "answer": answer}
                )
            )
        print(f"Added {len(missing)} FAQs ({len(ALL_FAQS) - len(missing)} already there)")
        if not any(d["kind"] == "file" for d in docs):
            files = {"file": ("greenleaf-project-sheet.txt", PROJECT_SHEET.encode(), "text/plain")}
            check(await api.post(f"/agents/{aid}/knowledge/uploads", files=files))
            print("Uploaded greenleaf-project-sheet.txt")
        if not found:  # knowledge belongs to the agent, not a version: no republish needed
            version = check(await api.post(f"/agents/{aid}/publish", json={"note": "Demo agent"}))
            print(f"Published version {version['version_no']}")

        await asyncio.sleep(5)
        docs = check(await api.get(f"/agents/{aid}/knowledge"))["items"]
        for d in docs:
            print(f"  {d['status']:<10} {d['title']}" + (f"  ({d['error']})" if d["error"] else ""))
        print(f"Open: http://localhost:5173/agents/{aid}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: seed_demo_agent.py <email>")
    asyncio.run(main(sys.argv[1]))
