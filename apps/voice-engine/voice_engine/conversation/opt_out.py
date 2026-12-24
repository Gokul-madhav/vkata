"""Did the caller just say "don't call me again"? A fixed check beside the LLM.

Respecting this request is a legal duty, so it must not depend only on the LLM choosing the
`record_opt_out` tool: in a Telugu test call it said goodbye and forgot the tool.

It must also be careful, because a match stops every later call to that person. So it looks for
the plain, complete ways of saying it, and leaves unusual wording to the LLM. When in doubt a
missed request is worse than a false alarm.

The caller's words are cut into clauses. A clause that asks to stop (`_REQUESTS`, `_FIRM`) is
weighed against the words around it:
1. "ever", "from tomorrow", "next time" (`_FROM_NOW_ON`): always a stop.
2. "again", or a firm request ("delete my number", "stop calling", "I will complain"): a stop,
   unless the same clause limits it ("until Monday", "this week", "in office time": `_LIMIT`).
3. Just "don't call me": a stop, unless anything the caller said gives a limit, a moment
   ("now", "I'm driving": `_MOMENT`) or another meaning ("message me instead": `_OTHER`).
These therefore do not count: "Don't call me now, I'm driving", "Don't call on Sunday", "Don't
call, I will call you", "Don't cut the call", "You never call me back".
A clause that says the opposite, or only talks about it ("don't stop calling me", "I never said
don't call me", "is this on the do not call list?": `_NOT_ASKED`), is left out.

Indian languages are matched in their own script and, for the plain requests, in English letters,
because the speech-to-text sometimes writes "call mat karo".
"""

# ruff: noqa: E501  (word lists read better on one line)
from __future__ import annotations

import re
import unicodedata

# Words of Indian scripts end in vowel signs, where \b does not work: this is "end of the word".
_END = r"(?=[\s.,!?;:।|]|$)"
# The words that may stand between "call" and "don't do".
_TE_AGAIN = "ఇంకెప్పుడూ|ఇంకెప్పుడు|ఎప్పుడూ|ఇంకోసారి|ఇంకొకసారి|మళ్ళీ|మళ్లీ|మల్లీ|ఇంక|ఇకపై|ఇకమీద|ఇకనుంచి|ఇక|అసలు|నాకు|మాకు"
_HI_AGAIN = "दोबारा|दुबारा|फिर से|फिर|कभी भी|कभी|आगे से|बार बार|बार-बार|अब|मुझे|हमें|को|भी|यार|भाई"
_TA_AGAIN = "மறுபடியும்|மறுபடி|இனிமேல்|இனிமே|இனி|திரும்ப|எப்பவும்|எனக்கு"
_KN_AGAIN = "ಮತ್ತೆ|ಇನ್ಮೇಲೆ|ಇನ್ಮುಂದೆ|ಇನ್ನು ಮುಂದೆ|ಇನ್ನು|ಯಾವತ್ತೂ|ನನಗೆ"
_ML_AGAIN = "ഇനിയും|ഇനി|വീണ്ടും|ഒരിക്കലും|എന്നെ|എനിക്ക്"
_BN_AGAIN = "আর কখনো|আর কখনও|আর কোনোদিন|আর কোনদিন|আর|আবার|কখনো|কখনও|কোনোদিন|কোনদিন|আমাকে|আমায়|আমাদের"
_MR_AGAIN = "पुन्हा|परत|कधीही|कधीच|यापुढे|आता|मला|आम्हाला"
_GU_AGAIN = "ફરીથી|ફરી|ક્યારેય|હવે|પાછો|મને|અમને"
_PA_AGAIN = "ਦੁਬਾਰਾ|ਦੋਬਾਰਾ|ਮੁੜ ਕੇ|ਮੁੜ|ਫਿਰ ਤੋਂ|ਫਿਰ|ਕਦੇ ਵੀ|ਕਦੇ|ਹੁਣ|ਮੈਨੂੰ|ਸਾਨੂੰ"
_OD_AGAIN = "ଆଉ କେବେ|ଆଉ|ପୁଣି|କେବେବି|କେବେ|ମୋତେ|ଆମକୁ"

_EN_NOT = r"(?:do not|don'?t|dont|should not|shouldn'?t|must not|not to|never)"
_EN_CONTACT = r"(?:call|phone|ring|contact|message|text)"
_EN_AGAIN = r"(?:again|any ?more|ever)"
_EN_NAME = r"(?:sir|madam|ma'?am|mam|ya|yaar|bro|boss|brother|dude|man|ji|anna|bhai|okay|ok)"
# What may follow "don't call (me)": the end of the sentence, or words that keep the meaning.
_EN_AFTER = (
    r"(?=\s*(?:[.!,;?]|$)|\s+(?:again|any ?more|ever|please|at all|from|for|on (?:this|my)|because"
    rf"|and|next time|{_EN_NAME}\b|(?:now |today )?or ever))"
)

_TE_CALL = "(?:calls?|phones?|కాల్|కాల్స్|కాల్లు|కాల్‌లు|ఫోన్|ఫోన్స్|ఫోన్లు)"
_HI_CALL = "(?:calls?|phones?|कॉल|कॉल्स|काल|फोन)"
_TA_CALL = "(?:calls?|phones?|கால்|கால்ஸ்|ஃபோன்|போன்)"
_KN_CALL = "(?:calls?|phones?|ಕಾಲ್|ಕಾಲ್ಸ್|ಫೋನ್|ಕರೆ)"
_ML_CALL = "(?:calls?|phones?|കോൾ|കോള്‍|കോളുകൾ|ഫോൺ|ഫോണ്‍)"
_BN_CALL = "(?:calls?|phones?|কল|কলস|ফোন)"
_MR_CALL = _HI_CALL
_GU_CALL = "(?:calls?|phones?|કૉલ|કોલ|કૉલ્સ|ફોન)"
_PA_CALL = "(?:calls?|phones?|ਕਾਲ|ਕਾਲਾਂ|ਕਾੱਲ|ਫੋਨ|ਫ਼ੋਨ)"
_OD_CALL = "(?:calls?|phones?|କଲ୍?|ଫୋନ୍?|ଡାଏଲ୍?)"
_OD_NOT = "(?:ନାହିଁ|ନାହି|ନାଇଁ|ନି)(?!ଁ)"
_CALL = r"\b(?:calls?|phones?|fones?)"  # in English letters

_REQUESTS = [
    # English
    rf"(?<!you ){_EN_NOT}\s+(?:ever\s+)?(?:call|phone|ring|contact)\s+(?:me|us){_EN_AFTER}",
    rf"(?<!why )\b(?:do not|don'?t|dont)\s+(?:ever\s+)?(?:call|phone){_EN_AFTER}",
    rf"\b(?:do not|don'?t|dont|should not|shouldn'?t|not to|dare)\s+(?:ever\s+)?(?:{_EN_CONTACT}"
    rf"|disturb|bother|trouble)\s+(?:me|us|here|this number|my number)?\s*{_EN_AGAIN}\b",
    rf"\bnever\s+(?:ever\s+)?{_EN_CONTACT}\s+(?:me|us|this number|here)\s+(?:again|any ?more)\b",
    rf"(?<!why )\b(?:do not|don'?t|dont|never)\s+{_EN_CONTACT}\s+(?:(?:me|us)\s+)?(?:or|and|nor)"
    rf"\s+{_EN_CONTACT}\b",
    r"\b(?:don'?t|dont|do not)\s+(?:you\s+)?(?:dare|keep|be)\s+call(?:ing)?\s+(?:me|us)\b",
    r"\b(?:don'?t|do not)\s+(?:give me a|make any|make)\s+calls?\b",
    r"\b(?:don'?t|do not|dont)\s+want\s+(?:to\s+(?:receive|get)\s+)?"
    r"(?:(?:any|these|your|this|such|a|more|further|sales|marketing|promotional|spam|phone)\s+)*"
    r"calls?\b(?!\s+(?:back|to))",
    r"(?<!why )\b(?:do not|don'?t|dont|never)\s+(?:ever\s+)?(?:call|phone|ring)\s+"
    r"(?:(?:on|to)\s+)?this\s+number\b",
    r"\bnot\s+to\s+(?:call|phone|ring|contact)\s+(?:me|us)\b",
    r"\b(?:don'?t|do not)\s+want\s+(?:you|anyone|anybody)\s+to\s+(?:call|phone|ring|contact)\b",
    rf"\b(?:do not|don'?t|dont|never)\s+(?:ever\s+)?(?:disturb|(?:disturb|bother|trouble|harass"
    rf"|irritate)\s+(?:me|us)){_EN_AFTER}",
    # Telugu
    rf"{_TE_CALL}\s+(?:(?:{_TE_AGAIN})\s+)*(?:చేయ|చెయ్య|చెయ|చేయి)(?:కండి|కు{_END}|ొద్ద|వద్ద|ద్ద|మాక)",
    rf"{_TE_CALL}\s+(?:వద్దు|అక్కర్లేదు|అవసరం\s+లేదు)",
    r"(?:డిస్టర్బ్|disturb|ఇబ్బంది)\s+(?:చేయ|చెయ్య|పెట్ట)(?:కండి|కు|ొద్ద|వద్ద|మాక)",
    r"(?:విసిగించ|వేధించ|సతాయించ|విసిగించొ)(?:కండి|కు|ొద్ద|వద్ద|మాక)",
    rf"{_CALL}\s+(?:\w+\s+)?ch[ei]y+[ai]*(?:kandi|ku\b|k[au]nd|[ov]+ddh?u|odhu|vaddh?u|maak|mak)",
    rf"{_CALL}\s+(?:voddu|vaddu|oddu)\b",
    # Hindi
    rf"{_HI_CALL}\s+(?:(?:{_HI_AGAIN})\s+)*(?:मत|ना|न)\s+(?:कर|कीजि|कीजे|किया|कि?जिए|लगा)",
    rf"(?:मत|ना|न)\s+{_HI_CALL}\s+(?:कर|कीजि|किया)",
    rf"(?:मत|ना)\s+(?:करो|करना|कीजिए|किया करो|करिए)\s+{_HI_CALL}",
    rf"{_HI_CALL}\s+क्यों\s+(?:\S+\s+){{1,4}}(?:मत|ना|न)\s+(?:कर|कीजि|किया)",
    rf"{_HI_CALL}\s+नहीं\s+(?:करना|चाहिए|करें|कीजिए)",
    rf"{_HI_CALL}\s+(?:न|ना|नहीं)\s+आ(?:ए|ना|नी)",
    r"परेशान\s+(?:मत|ना|न)\s+(?:कर|कीजि|किया)",
    r"(?:डिस्टर्ब|disturb|तंग)\s+(?:मत|ना|न)\s+(?:कर|कीजि|किया)",
    rf"{_CALL}\s+(?:mat|math|na|naa|nahi|nahin)\s+(?:kar|kij|kiy|kee?j)",
    rf"{_CALL}\s+(?:nahi|nahin|nai)\s+(?:cha+h?i?y?e|mangta)\b",
    r"\b(?:pareshan|disturb|tang)\s+(?:mat|na)\s+kar",
    # Tamil
    rf"{_TA_CALL}\s*(?:(?:{_TA_AGAIN})\s*)*(?:பண்ணாத|பண்ண\s*(?:வேண்டா|வேணா)|செய்யாத|செய்ய\s*(?:வேண்டா|வேணா))",
    rf"{_TA_CALL}\s*(?:வேண்டா|வேணா)",
    r"(?:கூப்பிடாத|அழைக்காத|(?:கூப்பிட|அழைக்க)\s*(?:வேண்டா|வேணா|கூடாது))",
    r"(?:தொந்தரவு|தொல்லை|டிஸ்டர்ப்|disturb)\s*(?:பண்ணாத|செய்யாத|பண்ண\s*(?:வேண்டா|வேணா))",
    rf"{_TA_CALL}\s*(?:பண்ணவே\s*பண்ணாத|பண்ண\s*கூடாது|பண்ணக்கூடாது)",
    rf"{_CALL}\s*pann?aa?(?:dh?|th|\s*ve+n)",
    r"\bk[ou]+p+i?d(?:aa?dh?|aa?th|a\s+ve+n)",
    # Kannada
    rf"{_KN_CALL}\s*(?:(?:{_KN_AGAIN})\s*)*(?:ಮಾಡಬೇಡ|ಮಾಡ್ಬೇಡ|ಮಾಡಬ್ಯಾಡ|ಮಾಡ್ಬ್ಯಾಡ|ಮಾಡ್ಲೇಬೇಡ|ಮಾಡಲೇಬೇಡ|ಬೇಡ)",
    r"(?:ತೊಂದರೆ|ಡಿಸ್ಟರ್ಬ್|disturb|ಕಿರಿಕಿರಿ)\s*(?:ಕೊಡಬೇಡ|ಕೊಡ್ಬೇಡ|ಮಾಡಬೇಡ|ಮಾಡ್ಬೇಡ)",
    rf"{_KN_CALL}\s*ಮಾಡಬಾರದು",
    rf"{_CALL}\s*ma+d[aiu]*(?:le)?\s*be+d",
    # Malayalam
    rf"{_ML_CALL}\s*(?:(?:{_ML_AGAIN})\s*)*(?:ചെയ്യരുത്|ചെയ്യണ്ട|ചെയ്യേണ്ട|ചെയ്യല്ല|ചെയ്യാതിരിക്ക|വേണ്ട)",
    r"വിളിക്ക(?:രുത്|ണ്ട|േണ്ട|ല്ലേ|ാതിരിക്ക)",
    r"(?:ശല്യപ്പെടുത്തരുത്|(?:ശല്യം|ഡിസ്റ്റർബ്|ഡിസ്റ്റര്‍ബ്|ബുദ്ധിമുട്ടി)\s*(?:ചെയ്യരുത്|ചെയ്യല്ല|ക്കരുത്))",
    rf"{_CALL}\s*che+y+[ae]*(?:ru+th|nda|ll?e)",
    r"\bvilikk?(?:a?ru+th|a?nda|alle)",
    # Bengali ("ফোন করবেন না?" is a question: won't you call?)
    rf"{_BN_CALL}\s+(?:(?:{_BN_AGAIN})\s+)*(?:করবেন|করবা|করবে|করিস|করো|কোরো|করিয়েন|কইরেন|দেবেন|দিবেন|দিয়েন|দিও)\s+না(?!\s*\?)",
    rf"{_BN_CALL}\s+(?:চাই|লাগবে)\s+না(?!\s*\?)",
    r"(?:ডিস্টার্ব|disturb|বিরক্ত)\s+(?:করবেন|করবে|করো|কোরো|করিস)\s+না(?!\s*\?)",
    rf"{_CALL}\s+k[ao]r(?:ben|o|bi)\s+na\b",
    rf"চাই\s+না\s+(?:যে\s+)?(?:\S+\s+){{0,5}}{_BN_CALL}\s+(?:করুন|করেন|করো|আসুক)",
    rf"{_BN_CALL}\s+(?:যেন\s+)?(?:\S+\s+){{0,3}}না\s+(?:আসে|আসুক|করা হয়|করেন)",
    # Marathi
    rf"{_MR_CALL}\s+(?:(?:{_MR_AGAIN})\s+)*(?:करू|करु|करत जाऊ)\s+(?:नका|नको|नये)",
    rf"{_MR_CALL}\s+(?:नको|नकोय|नकोत|करायचा\s+नाही)(?=[\s.,!?;:।|]|$)",
    rf"{_MR_CALL}\s+(?:(?:{_MR_AGAIN})\s+)*(?:नका|नको)\s+(?:करू|करु)",
    r"(?:त्रास|डिस्टर्ब|disturb)\s+(?:देऊ|करू|करु)\s+(?:नका|नको)",
    rf"{_CALL}\s+kar(?:u|oo)\s+nak[ao]\b",
    rf"{_MR_CALL}\s+(?:\S+\s+){{0,2}}(?:येता\s+कामा\s+नये|करता\s+कामा\s+नये|यायला\s+नको|येऊ\s+(?:नये|देऊ\s+नका))",
    # Gujarati ("ફોન કરો ને" / "કરો ના" is a plea to call, so "ના" counts only after "કરશો", "કરતા")
    rf"{_GU_CALL}\s+(?:(?:{_GU_AGAIN})\s+)*(?:ના|ન|નહીં|નહિ|નહી)\s+(?:કરો|કરશો|કરતા|કરવો|કરવા|કરજો)",
    rf"{_GU_CALL}\s+(?:(?:{_GU_AGAIN})\s+)*(?:કરશો|કરતા|કરવો|કરજો)\s+(?:નહીં|નહિ|નહી|ના|મા)(?!ં|\s*\?)",
    rf"{_GU_CALL}\s+(?:\S+\s+){{0,3}}(?:નથી\s+જોઈત|જોઈત(?:ો|ા|ી|ું)\s+નથી|(?:ન|ના)\s+આવ(?:વો|વા|ે)|ન\s+આવવ)",
    rf"{_GU_CALL}\s+(?:{_GU_AGAIN}\s+)?કરવાનો\s+નથી",
    rf"{_GU_CALL}\s+(?:નથી\s+જોઈ|નથી\s+જોઇ|ન\s+જોઈએ|નહીં\s+જોઈએ)",
    r"(?:હેરાન|પરેશાન|ડિસ્ટર્બ|disturb)\s+(?:(?:ના|ન)\s+કર|(?:કરશો|કરતા|કરો)\s+(?:નહીં|નહિ|નહી))",
    rf"{_CALL}\s+(?:karsho|karso)\s+n(?:ahi|ahin|ai|a)\b",
    # Punjabi
    rf"{_PA_CALL}\s+(?:(?:{_PA_AGAIN})\s+)*(?:ਨਾ|ਨਾਂ|ਮਤ)\s+(?:ਕਰੋ|ਕਰਿਓ|ਕਰਿਉ|ਕਰਨਾ|ਕਰੀਂ|ਕਰਨੀ|ਕਰਿਆ|ਕਰਿਆਂ|ਲਾਓ|ਲਾਇਓ)",
    rf"{_PA_CALL}\s+(?:ਨਹੀਂ|ਨਹੀ)\s+(?:ਚਾਹੀਦ|ਕਰਨੀ|ਕਰਨਾ)",
    rf"{_PA_CALL}\s+(?:\S+\s+){{0,2}}(?:ਨਹੀਂ|ਨਹੀ|ਨਾ)\s+(?:ਆਉਣੀ|ਆਉਣਾ|ਆਉਣੀਆਂ|ਆਵੇ|ਆਉਣ)",
    r"(?:ਤੰਗ|ਪਰੇਸ਼ਾਨ|ਡਿਸਟਰਬ|disturb)\s+(?:ਨਾ|ਨਾਂ|ਮਤ)\s+ਕਰ",
    # Odia
    rf"{_OD_CALL}\s+(?:\S+\s+){{0,2}}(?:ଆସିବା\s+ଉଚିତ୍?\s+ନୁହେଁ|ନ\s+ଆସୁ)",
    rf"{_OD_CALL}\s+(?:(?:{_OD_AGAIN})\s+)*(?:ଦିଅନ୍ତୁ|କରନ୍ତୁ|କରିବେ|କରିବ|କର)\s*{_OD_NOT}(?!\s*\?)",
    rf"{_OD_CALL}\s+(?:(?:{_OD_AGAIN})\s+)*ନ\s*(?:କରନ୍ତୁ|କରିବେ|କରିବାକୁ)",
    rf"(?:ବିରକ୍ତ|ହଇରାଣ|ଡିଷ୍ଟର୍ବ|disturb)\s+(?:କରନ୍ତୁ|କରିବେ|କର)\s*{_OD_NOT}(?!\s*\?)",
    rf"{_CALL}\s+(?:karantu|kara|karibe)\s+na+h?i\b",
]
# Requests that a "now" or "busy" beside them does not weaken.
_FIRM = [
    # English
    r"\bstop\s+(?:calling|phoning|ringing|contacting)\b(?!\s+(?:him|her|them))",
    r"\bstop\s+(?:these|the|your|all|this)\s+calls?\b",
    r"\bno more calls\b",
    r"\bstop\s+(?:getting|receiving)\s+(?:\w+\s+){0,3}calls?\b",
    r"\bcalls?\s+(?:to|must|should|have\s+to|need\s+to)\s+stop\b",
    r"\bopt\s+(?:me\s+)?out\s+(?:of|from)\s+(?:\w+\s+){0,2}calls?\b",
    r"\b(?:remove|delete|erase|block|drop)\s+(?:out\s+)?(?:me|my\s+(?:phone\s+|mobile\s+"
    r"|contact\s+)?(?:number|no|contact|details|data|name))\b",
    r"\btake\s+(?:me|my\s+(?:phone\s+|mobile\s+)?(?:number|no|name))\s+(?:off|out|from)\b"
    r"(?!.*\b(?:hold|speaker)\b)",
    r"\bstop\s+(?:bothering|disturbing|troubling|harassing)\s+(?:me|us)\b",
    r"\bunsubscribe\b",
    r"\b(?:quit|avoid)\s+(?:calling|phoning|ringing|contacting)\b",
    r"\bdo\s+not\s+call\s+list\b",
    r"\blose\s+my\s+number\b",
    r"\bif\s+(?:you|u|anyone|they)\s+(?:guys\s+|people\s+)?(?:ever\s+)?(?:call|phone|ring|contact)"
    r"\b.*\b(?:complain\w*|police|trai|block|report|sue|case|legal)\b",
    r"\b(?:complain\w*|police|trai|block|report|sue|case|legal)\b.*\bif\s+(?:you|u|anyone|they)\s+"
    r"(?:guys\s+|people\s+)?(?:ever\s+)?(?:call|phone|ring|contact)\b",
    # Telugu
    rf"{_TE_CALL}\s+(?:ఆపండి|ఆపేయండి|(?:చేయడం|చెయ్యడం)\s+(?:ఆపండి|ఆపేయండి|మానేయండి|మానండి))",
    r"(?:నంబర్|నెంబర్|number)\s*(?:ని|ను)?\s*(?:\S+\s+){0,4}?(?:తీసేయ|తీసెయ్|తీసివేయ|తొలగించ|డిలీట్|డిలిట్|రిమూవ్|బ్లాక్|delete|remove)",
    rf"{_TE_CALL}\s+(?:చేస్తే|వస్తే)\s+(?:\S+\s+){{0,4}}(?:కంప్లైంట్|కంప్లయింట్|కంప్లెయింట్|complaint|పోలీ|కేసు|బ్లాక్|block)",
    r"\bnumber\s*(?:ni|nu)?\s+(?:\w+\s+){0,3}(?:teese|tisey|delete|remove)",
    # Hindi
    rf"{_HI_CALL}\s+करना\s+(?:बंद|बन्द)\s+(?:कर|कीजि)",
    rf"{_HI_CALL}\s+करना\s+(?:छोड|छोड़)",
    r"(?:नंबर|नम्बर|number)\s+(?:को\s+)?(?:\S+\s+){0,3}?(?:हटा|निकाल|डिलीट|डिलिट|ब्लॉक|मिटा|delete|remove)",
    rf"{_HI_CALL}\s+(?:किया|आया|करोगे|की)\s+(?:तो\s+)?(?:\S+\s+){{0,4}}(?:शिकायत|कंप्लेंट|कम्प्लेंट|कंप्लेन|complaint|पुलिस|केस|ब्लॉक|block)",
    rf"{_CALL}\s+karna\s+(?:band|bandh|chhod|chod)",
    r"\bnumber\s+(?:ko\s+)?(?:\w+\s+){0,3}(?:hata|nikal|delete|remove)",
    # Tamil
    r"(?:நம்பர்|நம்பர|எண்ண|number)\S*\s*(?:\S+\s+){0,3}?(?:நீக்க|எடுத்துட|எடுத்திட|டெலீட்|டெலிட்|பிளாக்|delete|remove)",
    rf"{_TA_CALL}\s*(?:பண்றதை|பண்றத|பண்ணுவதை|செய்வதை)\s*(?:நிறுத்த|விடு|ஸ்டாப்)",
    rf"{_TA_CALL}\s*(?:பண்ணா|பண்ணினா|வந்தா|செய்தா)\S*\s+(?:\S+\s+){{0,4}}(?:கம்ப்ளை|கம்ப்ளெ|புகார்|போலீ|கேஸ்|பிளாக்|complaint)",
    # Kannada
    rf"{_KN_CALL}\s*(?:ಮಾಡೋದು|ಮಾಡೋದನ್ನು?|ಮಾಡುವುದು|ಮಾಡುವುದನ್ನು)\s*(?:ನಿಲ್ಲಿಸ|ಬಿಡಿ|ಬಿಟ್ಬಿಡಿ|ಸ್ಟಾಪ್)",
    r"(?:ನಂಬರ್|ನಂಬರನ್ನು|number)\s*(?:\S+\s+){0,3}?(?:ತೆಗೆ|ತೆಗೀ|ಡಿಲೀಟ್|ಡಿಲಿಟ್|ಅಳಿಸ|ಬ್ಲಾಕ್|delete|remove)",
    rf"{_KN_CALL}\s*(?:ಮಾಡಿದ್ರೆ|ಮಾಡಿದರೆ|ಬಂದ್ರೆ|ಬಂದರೆ)\s+(?:\S+\s+){{0,4}}(?:ಕಂಪ್ಲೇಂಟ್|ಕಂಪ್ಲೈಂಟ್|ದೂರು|ಪೊಲೀ|ಪೋಲೀ|ಕೇಸ್|ಬ್ಲಾಕ್|complaint)",
    # Malayalam
    r"(?:നമ്പർ|നമ്പര്‍|നമ്പറ്|number)\s*(?:\S+\s+){0,3}?(?:മാറ്റ|നീക്ക|കളയ|ഡിലീറ്റ്|ബ്ലോക്ക്|delete|remove)",
    r"(?:വിളിക്കുന്നത്|വിളി)\s*(?:നിർത്ത|നിര്‍ത്ത)",
    r"(?:വിളിച്ചാൽ|വിളിച്ചാല്‍)\s+(?:\S+\s+){0,4}(?:പരാതി|കംപ്ല|കമ്പ്ല|പോലീ|കേസ്|ബ്ലോക്ക്|complaint)",
    # Bengali
    # "Put my number on the do not call list", as each language writes the English words
    r"ডু\s*নট\s*(?:কল|ডিস্টার্ব)|डू\s*नॉट\s*(?:कॉल|डिस्टर्ब)|ડુ\s*નોટ\s*(?:કોલ|કૉલ|ડિસ્ટર્બ)|ਡੂ\s*ਨਾਟ\s*(?:ਕਾਲ|ਡਿਸਟਰਬ)|ଡୁ\s*ନଟ୍?\s*(?:କଲ|ଡିଷ୍ଟର୍ବ|ଡିସ୍ଟର୍ବ)|\bdnd\s+list\b",
    rf"{_BN_CALL}\s+(?:করা|দেওয়া)\s+(?:\S+\s+){{0,2}}(?:বন্ধ|বাদ|ছাড়)",
    r"(?:নম্বর|নাম্বার|নাম্বর|number)\S*\s+(?:\S+\s+){0,5}?(?:মুছে|সরিয়ে|সরান|ডিলিট|রিমুভ|বাদ দ|কেটে দ|ব্লক|delete|remove)",
    rf"{_BN_CALL}\s+(?:করলে|এলে|আসলে)\s+(?:\S+\s+){{0,4}}(?:কমপ্লেন|কমপ্লেইন|অভিযোগ|পুলিশ|কেস|ব্লক|complaint)",
    # Marathi
    rf"{_MR_CALL}\s+(?:करणे|करणं|करायचे|करायचं)\s+(?:\S+\s+){{0,2}}(?:बंद|थांबव|सोड)",
    r"(?:नंबर|नम्बर|number)\s+(?:\S+\s+){0,5}?(?:काढून|काढा|काढ|हटवा|पुसून)",
    rf"{_MR_CALL}\s+(?:केला|केलात|केलास|आला)\s+तर\s+(?:\S+\s+){{0,4}}(?:तक्रार|कंप्लेंट|कम्प्लेंट|पोलीस|पोलिस|केस|ब्लॉक|complaint)",
    # Gujarati
    rf"{_GU_CALL}\s+કરવાનું?\s+(?:\S+\s+){{0,2}}(?:બંધ|છોડ)",
    rf"(?:બધા|તમારા|આવા)\s+(?:\S+\s+){{0,2}}{_GU_CALL}\s+(?:\S+\s+)?બંધ",
    r"(?:નંબર|number)\s+(?:\S+\s+){0,5}?(?:કાઢી|કાઢો|હટાવ|ડિલીટ|ડિલિટ|બ્લોક|delete|remove)",
    rf"{_GU_CALL}\s+(?:કર્યો|આવ્યો|કરશો)\s+તો\s+(?:\S+\s+){{0,4}}(?:ફરિયાદ|કમ્પ્લેન|કમ્પ્લેઇન|કમ્પ્લેઈન|પોલીસ|કેસ|બ્લોક|complaint)",
    # Punjabi
    rf"{_PA_CALL}\s+(?:ਕਰਨਾ|ਕਰਨੀ|ਕਰਨੀਆਂ|ਕਰਨੇ)\s+(?:\S+\s+){{0,2}}(?:ਬੰਦ|ਛੱਡ)",
    r"(?:ਨੰਬਰ|number)\s+(?:\S+\s+){0,5}?(?:ਹਟਾ|ਕੱਢ|ਡਿਲੀਟ|ਮਿਟਾ|ਬਲਾਕ|ਬਲੌਕ|delete|remove)",
    rf"{_PA_CALL}\s+(?:ਕੀਤਾ|ਕੀਤੀ|ਆਇਆ|ਆਈ)\s+ਤਾਂ\s+(?:\S+\s+){{0,4}}(?:ਸ਼ਿਕਾਇਤ|ਕੰਪਲੇਂਟ|ਪੁਲਿਸ|ਪੁਲਸ|ਕੇਸ|ਬਲਾਕ|complaint)",
    # Odia
    rf"{_OD_CALL}\s+କରିବା\s+(?:\S+\s+){{0,2}}(?:ବନ୍ଦ|ଛାଡ)",
    r"(?:ନମ୍ବର|number)\S*\s+(?:\S+\s+){0,5}?(?:ବାହାର କର|ମୁଛି|ହଟା|କାଢ|କାଟି|ଡିଲିଟ|ଡିଲିଟ୍|ବ୍ଲକ|delete|remove)",
    rf"{_OD_CALL}\s+(?:କଲେ|ଆସିଲେ)\s+(?:\S+\s+){{0,4}}(?:ଅଭିଯୋଗ|କମ୍ପ୍ଲେନ|ପୋଲିସ|କେସ|ବ୍ଲକ|complaint)",
]
# "No need to call" alone may only mean "I will come myself": it needs an "again" beside it.
_NO_NEED = [
    r"\bno need (?:to|for|of)\s+(?:\w+\s+)?(?:call|phone|ring|contact)(?:ing|s)?\b",
    r"\b(?:don'?t|dont|do not|needn'?t|need not)\s+(?:need|have)?\s*(?:to\s+)?(?:call|phone|ring|contact)\b",
    rf"{_TE_CALL}\s+(?:చేయ|చెయ్య|చేయాల్సిన)\s*(?:నవసరం|అవసరం|నక్కర|క్కర|అక్కర)\s*(?:లేదు|ర్లేదు|ర)?",
    rf"{_HI_CALL}\s+(?:करने\s+)?की\s+(?:कोई\s+)?(?:जरूरत|जरुरत)\s+नहीं",
    rf"{_TA_CALL}\s*(?:பண்ண|செய்ய)\s*(?:தேவையில்ல|தேவை\s*இல்ல|அவசியமில்ல|அவசியம்\s*இல்ல)",
    rf"{_KN_CALL}\s*ಮಾಡ(?:ಬೇಕಾಗಿಲ್ಲ|ೋ\s*ಅವಶ್ಯಕತೆ\s*ಇಲ್ಲ|ುವ\s*ಅಗತ್ಯವಿಲ್ಲ|ೋ\s*ಅಗತ್ಯ\s*ಇಲ್ಲ)",
    r"വിളിക്ക(?:േണ്ട\s*(?:ആവശ്യമില്ല|കാര്യമില്ല)|ണമെന്നില്ല)",
    rf"{_BN_CALL}\s+(?:করার\s+(?:কোনো\s+|কোন\s+)?(?:দরকার|প্রয়োজন)\s+নেই|করতে\s+হবে\s+না)",
    rf"{_MR_CALL}\s+(?:करण्याची|करायची)\s+(?:काही\s+|काहीच\s+)?(?:गरज|आवश्यकता)\s+नाही",
    rf"{_GU_CALL}\s+કરવાની\s+(?:કોઈ\s+|કોઇ\s+)?(?:જરૂર|જરુર)\s+નથી",
    rf"{_PA_CALL}\s+ਕਰਨ\s+ਦੀ\s+(?:ਕੋਈ\s+)?(?:ਲੋੜ|ਜ਼ਰੂਰਤ|ਜਰੂਰਤ)\s+ਨਹੀਂ",
    rf"{_OD_CALL}\s+କରିବା(?:ର|କୁ)?\s+(?:କିଛି\s+|କୌଣସି\s+)?(?:ଦରକାର|ଆବଶ୍ୟକତା|ଆବଶ୍ୟକ)\s+{_OD_NOT}",
]
# A correction ("remove my old number, write the new one") or another way to reach them.
_OTHER = [
    r"\b(?:old|new|another|other|wrong|add|update)\b.*\b(?:number|one|booking)\b",
    r"(?<!or )(?<!and )(?<!nor )(?<!not )(?<!n't )(?<!dont )\b(?:message|whatsapp|text|sms|e-?mail)"
    r"\s+(?:me|us)\b|\bhope\b|\bdid (?:they|you)\b",
    r"(?<!or )(?<!and )(?<!not )(?<!n't )\b(?:send|only|just|by|via|on)\b[^.]*"
    r"\b(?:whatsapp|message|sms|e-?mail)\b",
    r"\b(?:take|use|try|note)\s+(?!my\s+(?:phone\s+|mobile\s+)?number).*\bnumber\b|\botherwise\b",
    # "call me Ravi", "call me at home": what to do instead.
    r"(?:^|[,;.!]\s*|\b(?:just|please|instead|but|only|then)\s+)call me\b",
    r"\b(?:i am|i'm|im)\s+(?:a|an|not a|not an)\s+(?:\w+\s+)?(?:man|lady|woman|girl|boy|male|female|sir|madam)\b",
    r"\b(?:message|whatsapp|sms|e-?mail)\s+(?:pe|par|kar|karo|karna|bhej\w*|cheyandi|pettandi)\b",
    "పాత|కొత్త|పాఠ|మెసేజ్|వాట్సాప్",
    "पुराना|पुराने|नया|नये|मैसेज|व्हाट्सएप|व्हाट्सऐप|अगर मैं",
    "பழைய|புதுசு|புதிய|மெசேஜ்|வாட்ஸ்அப்",
    "ಹಳೆ|ಹೊಸ|ಮೆಸೇಜ್|ವಾಟ್ಸಾಪ್",
    "പഴയ|പുതിയ|മെസേജ്|വാട്സാപ്പ്",
    "ইমেল|ইমেইল|ईमेल|इमेल|ઈમેલ|ઇમેલ|ઈમેઈલ|ઇમેઇલ|ਈਮੇਲ|ଇମେଲ|ଇ-ମେଲ",
    "পুরনো|পুরোনো|পুরানো|নতুন|মেসেজ|হোয়াটসঅ্যাপ|হোয়াটসঅ্যাপ",
    "जुना|जुने|नवीन|नवा|मेसेज|व्हॉट्सअॅप|व्हॉट्सॲप|व्हॉट्सअप",
    "જૂનો|જુનો|નવો|મેસેજ|વોટ્સએપ|વૉટ્સએપ|વોટ્સઍપ",
    "ਪੁਰਾਣਾ|ਪੁਰਾਣੇ|ਨਵਾਂ|ਮੈਸੇਜ|ਵਟਸਐਪ|ਵਟਸਅੱਪ|ਵਟਸਐੱਪ",
    "ପୁରୁଣା|ନୂଆ|ମେସେଜ|ହ୍ୱାଟସ|ହ୍ଵାଟସ|ୱାଟସ",
]
# The opposite of a request, or a question about the list.
_NOT_ASKED = [
    r"(?<!why )(?<!you )(?<!people )(?<!guys )(?<!they )\b(?:do not|don'?t|dont|never)\s+(?:ever\s+)?"
    r"(?:stop|quit|remove|delete|erase|block|drop|take\s+(?:me|my))\b",
    r"\b(?:i|we)\s*(?:never|did not|didn'?t|have not|haven'?t|am not|'m not|are not|aren'?t)\s+"
    r"(?:say|said|saying|tell|told|telling|mean|meant)\b",
    r"^\W*(?:(?:hello|hi|ok|okay|and|so|sir|madam)\s+)*(?:is|are|am|was|what|what's|which|do you|does|did)\b"
    r".*\bdo\s+not\s+call\s+list\b",
    r"(?:తీసేయ|తీసివేయ|తొలగించ|(?:డిలీట్|రిమూవ్|బ్లాక్|delete|remove)\s+(?:చేయ|చెయ్య))(?:కండి|కు|ొద్ద|వద్ద)",
    "అనలేదు|చెప్పలేదు|(?:అనడం|చెప్పడం)\\s+లేదు",
    r"(?:मत|ना|न)\s+(?:हटा|निकाल|मिटा)|(?:डिलीट|डिलिट|ब्लॉक|delete|remove)\s+(?:मत|ना|न)\s",
    r"(?:मैंने|मैने|हमने|मैं)\s+(?:\S+\s+){0,3}नहीं\s+(?:कहा|बोला|कह|बोल)(?!\S*\s+था)(?!.*क्या)",
    r"நீக்காத|எடுத்துடாத|(?:டெலீட்|டெலிட்|பிளாக்|delete|remove)\s*(?:பண்ணாத|செய்யாத)",
    "சொல்லல(?!ையா)|சொல்லவில்லை(?!யா)",
    r"ತೆಗೆಯಬೇಡ|ತೆಗೀಬೇಡ|(?:ಡಿಲೀಟ್|ಡಿಲಿಟ್|ಬ್ಲಾಕ್|delete|remove)\s*(?:ಮಾಡಬೇಡ|ಮಾಡ್ಬೇಡ)|ಹೇಳಿಲ್ಲ(?!ವಾ)|ಹೇಳಲಿಲ್ಲ(?!ವಾ)",
    r"(?:മാറ്റ|നീക്ക)രുത്|(?:ഡിലീറ്റ്|ബ്ലോക്ക്|delete|remove)\s*ചെയ്യരുത്|പറഞ്ഞില്ല(?!േ)|പറഞ്ഞിട്ടില്ല(?!േ)",
    r"(?:মুছবেন|মুছো|সরাবেন|সরিও)\s+না|(?:ডিলিট|ব্লক|delete|remove)\s+(?:করবেন|করো|কোরো)\s+না|বলিনি|বলি\s+নি",
    r"(?:काढू|हटवू|पुसू)\s+(?:नका|नको)|(?:डिलीट|डिलिट|ब्लॉक|delete|remove)\s+(?:करू|करु)\s+(?:नका|नको)|(?:म्हटलं|म्हटले|म्हणालो|म्हणाले|सांगितलं|सांगितले|बोललो|बोलले)\s+नाही",
    r"(?:કાઢતા|કાઢશો|હટાવતા|હટાવશો)\s+(?:નહીં|નહિ|ના)|(?:ના|ન)\s+(?:કાઢ|હટાવ)|(?:ડિલીટ|ડિલિટ|બ્લોક|delete|remove)\s+(?:(?:ના|ન)\s|(?:કરતા|કરશો)\s+(?:નહીં|નહિ|ના))|(?:નથી\s+(?:કહ્યું|કીધું)|(?:કહ્યું|કીધું)\s+નથી)",
    r"(?:ਨਾ|ਮਤ)\s+(?:ਹਟਾ|ਕੱਢ|ਮਿਟਾ)|(?:ਡਿਲੀਟ|ਬਲਾਕ|delete|remove)\s+(?:ਨਾ|ਮਤ)\s|ਨਹੀਂ\s+(?:ਕਿਹਾ|ਆਖਿਆ)",
    rf"(?:ହଟାନ୍ତୁ|ହଟାଇବେ|କାଢନ୍ତୁ|କାଢିବେ)\s+{_OD_NOT}|(?:ଡିଲିଟ୍?|ବ୍ଲକ୍?|delete|remove)\s+(?:କରନ୍ତୁ|କରିବେ)\s+{_OD_NOT}|କହି\s*{_OD_NOT}|କହିନି",
]
_WHY = r"\bwhy\b(?!.*\bagain\b)(?!\s+(?:don'?t|can'?t|won'?t)\s+(?:you|u)\s+(?:just\s+)?stop\b)"
_AGAIN = [
    r"\b(?:again|any ?more|at all|further)\b",
    r"\b(?:how many times|many times|already (?:told|said|asked))\b",
    r"ఇంకెప్పుడ|ఎప్పుడూ|ఇంకోసారి|ఇంకొకసారి|మళ్ళీ|మళ్లీ|మల్లీ|ఎన్నిసార్లు",
    "दोबारा|दुबारा|फिर से|कभी|कितनी बार",
    "மறுபடி|திரும்ப|எத்தனை தடவ",
    "ಮತ್ತೆ|ಯಾವತ್ತೂ|ಎಷ್ಟು ಸಲ",
    "വീണ്ടും|ഒരിക്കലും|എത്ര തവണ",
    rf"আর\s+(?:কখন|কোনোদিন|কোনদিন|আমাকে|আমায়|{_BN_CALL})|{_BN_CALL}\s+আর\s|আবার|কখনো|কখনও|কোনোদিন|কোনদিন|কতবার",
    "पुन्हा|परत|कधीही|कधीच|किती वेळा",
    "ફરી|ક્યારેય|કેટલી વાર",
    "ਦੁਬਾਰਾ|ਦੋਬਾਰਾ|ਮੁੜ|ਕਦੇ|ਫਿਰ ਤੋਂ|ਕਿੰਨੀ ਵਾਰ",
    rf"ଆଉ\s+(?:କେବେ|ମୋତେ|ଥରେ|{_OD_CALL})|{_OD_CALL}\s+ଆଉ\s|ପୁଣି|କେବେବି|କେତେ ଥର",
    r"\b(?:dobara|dubara|phir se|kabhi|malli|inko ?sari|inkeppudu|marubadiyum|matte|mathe|veendum)\b",
]
# "Again" in a weaker sense ("ఇక" is also "now", "so"): enough beside "no need to call".
_STILL = [
    "ఇంక|ఇక",
    "अब|आगे",
    "இனி",
    "ಇನ್ನು|ಇನ್ಮ",
    "ഇനി",
    r"\b(?:any longer|now on)\b",
    r"(?:^|\s)আর\s",
    "यापुढे",
    "હવે",
    "ਅੱਗੇ",
    "ଆଉ",
]
_FROM_NOW_ON = [
    r"\b(?:ever|any ?day|hereafter|hence ?forth|next time)\b",
    r"\b(?:from|after)\s+(?:now|today|tomorrow|this|next\s+\w+)\b(?!\s+\w+\s+number)(?!\s+number)",
    r"(?:రేపటి|నేటి|ఈరోజు|ఈ రోజు|ఇవాళ్టి|ఇప్పటి|ఇక|ఇకపై|ఇకమీద)\s*(?:నుంచి|నుండి|నించి)|ఇకపై|ఇకమీద|(?:నెక్స్ట్|next) (?:టైమ్|టైం|time)",
    r"(?:कल|आज|अब|आगे|अभी)\s+से|(?:आज|इस|अब)\s+के\s+बाद|आइंदा|आईंदा|अगली\s+(?:बार|दफा)|फिर\s+कभी|अब\s+(?:कभी|मत)|जिंदगी\s+में",
    r"(?:நாளை|நாளைக்கு|இன்னைக்கு|இன்னையில|நாளையில|நாளையிலி|இப்ப|இப்பயில)\s*(?:இருந்து|ருந்து)|இனிமே|இனிமேல்|அடுத்த (?:தடவ|முறை)",
    r"(?:ನಾಳೆ|ಇವತ್ತಿನ|ಇಂದಿನ|ಈಗಿನ)\s*(?:ಯಿಂದ|ಿಂದ|ಇಂದ)|ಇವತ್ತಿನಿಂದ|ಇಂದಿನಿಂದ|ಇನ್ಮೇಲೆ|ಇನ್ಮುಂದೆ|ಇನ್ನು\s*(?:ಮುಂದೆ|ಮೇಲೆ)|ಮುಂದಿನ ಸಲ",
    r"(?:നാളെ|ഇന്ന്|ഇന്നു|ഇപ്പോൾ)\s*മുതൽ|മേലിൽ|മേലാൽ|അടുത്ത തവണ",
    r"(?:আজ|আজকে|কাল|এখন|আগামীকাল)\s+থেকে|আজকের\s+পর|এরপর|এর\s+পরে|পরের\s*বার|ভবিষ্যতে",
    r"(?:उद्या|आज|आता|इथून)\s*(?:पासून|पुढे)|यापुढे|पुढच्या\s+वेळी|पुढल्या\s+वेळी|भविष्यात",
    r"(?:કાલ|કાલે|આજ|હવે|આવતીકાલ|અત્યાર)\s*થી(?=[\s.,!?]|$)|(?:હવે|આજ)\s+પછી|(?:આવતી|આગલી|બીજી)\s+(?:વાર|વખતે)|ભવિષ્યમાં",
    r"(?:ਕੱਲ੍ਹ|ਕੱਲ|ਅੱਜ|ਹੁਣ|ਅੱਗੇ)\s+ਤੋਂ|(?:ਅੱਜ|ਇਸ)\s+ਤੋਂ\s+ਬਾਅਦ|ਅਗਲੀ\s+ਵਾਰ",
    r"(?:ଆଜି|କାଲି|ଏବେ|ଏଠା)\s*(?:ଠାରୁ|ଠୁ)|ଏଣିକି|ପରବର୍ତ୍ତୀ\s+ଥର|ଆର\s+ଥର|ଭବିଷ୍ୟତରେ",
    r"\b(?:kal|aaj|ab|aage) se\b|\baaj ke baad\b|\bagli baar\b|\b(?:repati|ivalti|ika) nun?chi\b"
    r"|\binime(?:l|a)?\b|\bin?nu munde\b|\binmel[ae]\b|\bini mel",
]
# A limit: they may be called at another time or in another case.
_LIMIT = [
    r"\b(?:until|till|unless|except|during|while|when(?:ever)?)\b",
    r"\bif\s+(?:i|the|it|he|she|there|my|no)\b",
    r"\b(?:this|next)\s+(?:week|month)\b|\bfor\s+(?:a|the next|some|few|\d+)\s*(?:few\s+)?(?:week|day|month|hour|time)s?\b",
    r"\b(?:office|work|working|business|school|class|duty|prayer|sleeping|lunch|dinner|meal)\s+(?:hours?|times?)\b",
    r"\bat\s+(?:work|(?:my\s+|the\s+)?office|school|noon|night|\d)|\b(?:midday|noon|lunch)\b",
    r"\b(?:before|after)\s+(?!(?:don'?t|dont|do|also|itself|that|and|not|please|this|you|today|now|tomorrow)\b)\w",
    r"\b(?:on\s+)?(?:weekends?|weekdays?|holidays?|festivals?|(?:sun|mon|tues|wednes|thurs|fri|satur)days?)\b",
    r"\b\d{1,2}\s*[ap]\.?m\b|\bo'?clock\b",
    # "for the next two hours" (not "you have been calling for two weeks")
    r"(?<!calling )(?<!calling me )(?<!calling us )\bfor\s+(?:the\s+)?(?:next\s+)?(?:a|an|one|two|three|four|five|six|seven"
    r"|eight|ten|half\s+an|another|some|few|\d+)\s+(?:few\s+|couple\s+of\s+|more\s+)?(?:minute|hour|day|week|month)s?\b",
    r"\basleep\b|\b(?:sleep|nap|rest)\s+(?:time|hours?)\b",
    r"\b(?:diwali|deepavali|deepawali|dussehra|dasara|holi|eid|ramzan|ramadan|bakrid|christmas|xmas|sankranti|ugadi|pongal|onam|vishu"
    r"|navratri|rakhi|new year|puja|pooja|festival|wedding|marriage|function)\b",
    # The same, and festival days, in the Indian languages.
    r"(?:ఒక|రెండు|మూడు|నాలుగు|ఐదు|కొన్ని|\d+)\s+(?:నిమిషా|గంట|రోజు|వారా|నెల)\S*(?!\S*\s+(?:నుంచి|నుండి|నించి))(?=\s)",
    r"(?:పండగ|పండుగ)(?!\s+అయినా)|దీపావళి|సంక్రాంతి|దసరా|ఉగాది|రంజాన్|క్రిస్మస్|పెళ్లి|నిద్రపోతున్న|నిద్రపోయే|నిద్రలో|పడుకున్న|పడుకునే",
    r"(?:एक|दो|तीन|चार|पाँच|पांच|कुछ|थोड़ी|\d+)\s+(?:मिनट|घंटे|घंटा|दिन|दिनों|हफ्ते|महीने|देर)(?!\S)(?!\s+(?:से|में|पहले))",
    "त्योहार|त्यौहार|दिवाली|दीपावली|होली|दशहरा|नवरात्रि|ईद|रमजान|राखी|रक्षाबंधन|क्रिसमस|शादी|(?:के|वाले)\\s+दिन|सोते|सो\\s+(?:रहा|रही|रहे)",
    r"(?:ஒரு|ரெண்டு|இரண்டு|மூணு|மூன்று|நாலு|கொஞ்ச|\d+)\s+(?:நிமிஷம்|மணி\s*நேரம்|நாள்|நாளைக்கு|வாரம்|மாசம்|மாதம்|நேரம்)",
    "பண்டிகை|தீபாவளி|பொங்கல்|ரம்ஜான்|கிறிஸ்துமஸ்|கல்யாண|அன்னைக்கு|அன்று|தூங்கும்|தூங்கிட்டு|தூங்குற",
    r"(?:ಒಂದು|ಎರಡು|ಮೂರು|ನಾಲ್ಕು|ಸ್ವಲ್ಪ|\d+)\s+(?:ನಿಮಿಷ|ಗಂಟೆ|ದಿನ|ವಾರ|ತಿಂಗಳು|ಹೊತ್ತು)(?!\S*ಿಂದ)(?!\s+(?:ಇಂದ|ಆಯ್ತು))",
    "ಹಬ್ಬ|ದೀಪಾವಳಿ|ದಸರಾ|ಯುಗಾದಿ|ಸಂಕ್ರಾಂತಿ|ರಂಜಾನ್|ಕ್ರಿಸ್ಮಸ್|ಮದುವೆ|ಮಲಗಿ|ನಿದ್ದೆ\\s*(?:ಮಾಡ|ಯಲ್ಲಿ)",
    r"(?:ഒരു|രണ്ട്|മൂന്ന്|നാല്|കുറച്ച്|\d+)\s+(?:മിനിറ്റ്|മണിക്കൂർ|മണിക്കൂര്‍|ദിവസം|ദിവസത്തേക്ക്|ആഴ്ച|മാസം|നേരം)(?!\s+(?:ആയി|മുമ്പ്))",
    "ഓണത്തിന്|ഓണ\\s*ദിവസ|വിഷു|പെരുന്നാ|ഉത്സവ|ദീപാവലി|ക്രിസ്മസ്|റംസാൻ|കല്യാണ|ഉറങ്ങുമ്പോ|ഉറങ്ങുക|ഉറക്കത്തി",
    # Telugu
    r"ఈ వారం|ఈ నెల|వారం రోజులు|ఆఫీస్|ఆఫీసు|డ్యూటీ|స్కూల్|(?:టైమ్|టైం|సమయం|సమయ)\s*(?:లో|కి|ల)|వరకు|దాకా|అప్పుడు|ఉన్నప్పుడు|భోజనం|పనిలో|ఎత్తకపోతే|లేపకపోతే|తప్ప|ఎక్కువైతే|లంచ్|మధ్యాహ్నం|రాత్రి",
    "ఆదివారం|సోమవారం|మంగళవారం|బుధవారం|గురువారం|శుక్రవారం|శనివారం|సండే|మండే",
    # Hindi
    r"इस (?:हफ्ते|सप्ताह|महीने|वीक)|(?:ऑफिस|आफिस|दफ्तर|स्कूल|ड्यूटी|काम)\s+(?:में|के|वाले|टाइम|समय|hours|time)|(?:टाइम|समय|वक्त|time)\s*(?:में|पर|पे|मे)?\s*(?:कॉल|फोन|काल|मुझे|call|phone)|जब\s+(?:तक|मैं|भी|मेरा)|\sतक\s|के दौरान|नमाज|पूजा|छुट्टी|अगर\s+(?!आप|तुम|दोबारा|फिर)|वरना|नहीं\s+उठा|न\s+उठा|ना\s+उठा|लंच|दोपहर|रात|बजे",
    "संडे|मंडे|रविवार|सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार|इतवार",
    # Tamil
    r"இந்த (?:வாரம்|மாசம்|மாதம்)|ஆபீஸ்|ஆஃபீஸ்|ஆபிஸ்|அலுவலக|டைம்ல|டைம்\s|நேரத்துல|நேரத்தில்|வரைக்கும்|(?<!இது)வரை\s|போது|சாப்பாட்டு|எடுக்கல|லஞ்ச்|மதியம்|ராத்திரி|ஞாயிற்று|திங்கள்|சண்டே",
    # Kannada
    r"ಈ (?:ವಾರ|ತಿಂಗಳು)|ಆಫೀಸ್|ಆಫೀಸು|ಕಚೇರಿ|ಟೈಮ\S*|ಸಮಯದಲ್ಲಿ|ವರೆಗೆ|ವರೆಗೂ|ತನಕ|ಹೊತ್ತಲ್ಲಿ|ಊಟದ|ಎತ್ತದಿದ್|ಮಧ್ಯಾಹ್ನ|ಲಂಚ್|ರಾತ್ರಿ|ಭಾನುವಾರ|ಸೋಮವಾರ",
    # Malayalam
    r"ഈ (?:ആഴ്ച|മാസം)|ഓഫീസ്|ഓഫിസ്|ജോലി|സമയത്ത്|സമയം|ടൈമിൽ|നേരത്ത്|വരെ|ഉള്ളപ്പോൾ|എടുത്തില്ല|ഉച്ച|ലഞ്ച്|രാത്രി|ഞായറാഴ്ച|തിങ്കളാഴ്ച",
    # Bengali
    rf"(?:এক|দুই|দু|তিন|চার|কয়েক|কিছু|\d+)\s+(?:মিনিট|ঘণ্টা|ঘন্টা|দিন|সপ্তাহ|মাস)(?!\S*\s+(?:ধরে|আগে|থেকে))|এই\s+(?:সপ্তাহ|মাস)|অফিস|ডিউটি|স্কুল|সময়ে|সময়\s+(?:আমাকে\s+)?{_BN_CALL}|টাইমে|পর্যন্ত|যখন|না\s+ধরলে|লাঞ্চ|দুপুর|রাতে|রাত্রে",
    "রবিবার|সোমবার|মঙ্গলবার|বুধবার|বৃহস্পতিবার|শুক্রবার|শনিবার|পুজোর|পূজার|ঈদ|দীপাবলি|দিওয়ালি|বিয়ে|ঘুমা|ঘুমো|ঘুমের",
    # Marathi (weekdays are the same as in Hindi)
    r"(?:एक|दोन|तीन|चार|काही|थोडे|थोडा|\d+)\s+(?:मिनिट|तास|दिवस|आठवड|महिन)\S*(?!\S*\s+(?:झाल|आधी|पासून))|या\s+(?:आठवड|महिन)|ऑफिसच्या|ऑफिसमध्ये|ऑफिसात|कामाच्या|वेळेत|वेळी\s|पर्यंत|जेव्हा|दुपारी|रात्री|वाजता|जेवण",
    r"(?:^|\s)सण|दिवाळी|गणपती|गुढीपाडव|लग्न|झोपलो|झोपले|झोपेत|झोपताना",
    # Gujarati
    r"(?:એક|બે|ત્રણ|ચાર|થોડા|થોડી|થોડો|\d+)\s+(?:મિનિટ|કલાક|દિવસ|અઠવાડિ|મહિન)\S*(?!\S*\s+(?:થી|પહેલા))|આ\s+(?:અઠવાડિ|મહિન)|ઓફિસ|નોકરી|ટાઈમે|ટાઇમે|સમયે|સુધી|જ્યારે|બપોર|રાત્રે|રાતે|વાગ્ય|વાગે|લંચ",
    "રવિવાર|સોમવાર|મંગળવાર|બુધવાર|ગુરુવાર|શુક્રવાર|શનિવાર|તહેવાર|દિવાળી|નવરાત્રિ|નવરાત્રી|ઉત્તરાયણ|હોળી|લગ્ન|ઈદ|સૂતો|સૂતી|ઊંઘ",
    # Punjabi
    r"(?:ਇੱਕ|ਇਕ|ਦੋ|ਤਿੰਨ|ਚਾਰ|ਕੁਝ|ਥੋੜੀ|ਥੋੜਾ|\d+)\s+(?:ਮਿੰਟ|ਘੰਟ|ਦਿਨ|ਹਫਤ|ਮਹੀਨ|ਦੇਰ)\S*(?!\S*\s+(?:ਤੋਂ|ਪਹਿਲਾਂ))|ਇਸ\s+(?:ਹਫਤ|ਮਹੀਨ)|ਦਫਤਰ|ਆਫਿਸ|ਔਫਿਸ|ਡਿਊਟੀ|ਕੰਮ\s+(?:ਵੇਲੇ|ਤੇ)|ਵੇਲੇ|ਜਦੋਂ|ਤੱਕ|ਦੁਪਹਿਰ|ਰਾਤ|ਵਜੇ|ਲੰਚ",
    "ਐਤਵਾਰ|ਸੋਮਵਾਰ|ਮੰਗਲਵਾਰ|ਬੁੱਧਵਾਰ|ਵੀਰਵਾਰ|ਸ਼ੁੱਕਰਵਾਰ|ਸ਼ਨੀਵਾਰ|ਤਿਉਹਾਰ|ਦੀਵਾਲੀ|ਵਿਸਾਖੀ|ਲੋਹੜੀ|ਵਿਆਹ|ਸੁੱਤ|ਸੌਂ",
    # Odia
    r"(?:ଗୋଟିଏ|ଗୋଟେ|ଏକ|ଦୁଇ|ତିନି|ଚାରି|କିଛି|\d+)\s+(?:ମିନିଟ|ଘଣ୍ଟା|ଦିନ|ସପ୍ତାହ|ମାସ)(?!\S*\s+(?:ଧରି|ଆଗରୁ|ହେଲା))|ଏହି\s+(?:ସପ୍ତାହ|ମାସ)|ଅଫିସ|ଡ୍ୟୁଟି|ସମୟରେ|ଟାଇମରେ|ପର୍ଯ୍ୟନ୍ତ|ଯେତେବେଳେ|ଦିପହର|ରାତି|ରାତ୍ରି|ଲଞ୍ଚ",
    "ରବିବାର|ସୋମବାର|ମଙ୍ଗଳବାର|ବୁଧବାର|ଗୁରୁବାର|ଶୁକ୍ରବାର|ଶନିବାର|ପୂଜା|ରଥଯାତ୍ରା|ଦୀପାବଳି|ଦିୱାଲି|ବାହାଘର|ଶୋଇ",
    # In English letters
    r"\b(?:is haft|is mahin|ee va+ram|ee nela|intha va+ram|ee va+ra\b|ee aazhcha)",
    r"\boffice\b|\b(?:time|taim)\s*(?:me|mein|lo|la|ki|pe|alli|il)\b",
]
# This moment only, or "I will call you": looked for in everything the caller said.
_MOMENT = [
    r"\b(?:now|today|tonight|tomorrow|later|morning|afternoon|evening|night|busy|driving|meeting|sleeping|travell?ing|hospital)\b",
    r"\b(?:i|we)(?:'ll| will| shall| can)\s+(?:call|phone|ring|contact)\b",
    r"\b(?:call|phone)\s+(?:my|him|her)\b",
    "ఇప్పుడు|ఈరోజు|ఈ రోజు|రేపు|తర్వాత|తరువాత|సాయంత్రం|ఉదయం|పొద్దున|బిజీ|గంట|మీటింగ్|డ్రైవ్",
    "నేనే|నేను (?:మీకు )?(?:మళ్ళీ |మళ్లీ )?(?:కాల్|ఫోన్)",
    "अभी|आज|कल|बाद में|शाम|सुबह|बिजी|मीटिंग|गाडी चला|ड्राइव",
    f"(?:मैं|हम)(?: खुद| ही| आपको)* {_HI_CALL}",
    "இப்ப|இப்போ|இன்னைக்கு|இன்று|நாளை|அப்புறம்|சாயங்காலம்|காலை|பிஸி|மணி|மீட்டிங்",
    f"நானே|நான் (?:உங்களுக்கு )?(?:{_TA_CALL}|கூப்பிட|அழைக்க)",
    "ಈಗ|ಇವತ್ತು|ಇಂದು|ನಾಳೆ|ಆಮೇಲೆ|ಸಂಜೆ|ಬೆಳಗ್ಗೆ|ಬ್ಯುಸಿ|ಗಂಟೆ|ಮೀಟಿಂಗ್|ನಾನೇ|ನಾನು (?:ನಿಮಗೆ )?(?:ಕಾಲ್|ಫೋನ್|ಕರೆ)",
    "ഇപ്പോ|ഇപ്പൊ|ഇന്ന്|നാളെ|പിന്നെ|പിന്നീട്|വൈകുന്നേരം|രാവിലെ|ബിസി|മണി|മീറ്റിംഗ്|മീറ്റിങ്",
    "ഞാൻ (?:തന്നെ )?(?:നിങ്ങളെ )?(?:വിളിക്ക|കോൾ|ഫോൺ)",
    "এখন|আজ|কাল|পরে|বিকেল|সন্ধ্যা|সন্ধে|ব্যস্ত|বিজি|মিটিং|ড্রাইভ|গাড়ি চালা|হাসপাতাল|আমিই",
    f"আমি(?: নিজে| নিজেই| আপনাকে| আপনাদের)* {_BN_CALL}",
    "आत्ता|आता|उद्या|नंतर|संध्याकाळी|सकाळी|गाडी चालव|मीच",
    f"मी(?: स्वतः| स्वतःच| तुम्हाला)* {_MR_CALL}",
    "અત્યારે|હમણાં|હમણા|આજે|કાલે|પછી|સાંજે|સવારે|બિઝી|વ્યસ્ત|મીટિંગ|ગાડી ચલાવ|ડ્રાઇવ|ડ્રાઈવ",
    f"હું(?: પોતે| જ| તમને)* {_GU_CALL}",
    "ਹੁਣ|ਅੱਜ|ਕੱਲ|ਬਾਅਦ|ਸ਼ਾਮ|ਸਵੇਰ|ਬਿਜ਼ੀ|ਬਿਜੀ|ਮੀਟਿੰਗ|ਗੱਡੀ ਚਲਾ|ਡਰਾਈਵ",
    f"ਮੈਂ(?: ਖੁਦ| ਹੀ| ਆਪ| ਤੁਹਾਨੂੰ)* {_PA_CALL}",
    "ଏବେ|ବର୍ତ୍ତମାନ|ଆଜି|କାଲି|ପରେ|ସନ୍ଧ୍ୟା|ସକାଳ|ବ୍ୟସ୍ତ|ବିଜି|ମିଟିଂ|ଗାଡି ଚଳା",
    f"ମୁଁ(?: ନିଜେ| ଆପଣଙ୍କୁ)* {_OD_CALL}",
    r"\b(?:abhi|aaj|kal|baad me|shaam|subah|ippudu|repu|tarvata|saayantram|ippo|ippa|naalaikku"
    r"|naalai|apparam|eega|iga|naale|aamele|ippol|pinne)\b",
]


# "You called today also, don't call": about calls already made, not about a better moment.
_ALREADY = (
    r"\b(?:today|now|yesterday|(?:this )?morning)\s+(?:also|itself|too|only)\b|\bnow or later\b"
    "|(?:आज|कल|अभी|सुबह)\\s+(?:भी|ही)|(?:ఈరోజు|ఈ రోజు|ఇప్పుడు|ఉదయం)\\s+(?:కూడా|కూడ)"
    "|(?:இன்னைக்கு|காலையில)ம்|ಇವತ್ತೂ|ಇವತ್ತು ಕೂಡ|ഇന്നും|ഇന്ന് കൂടി"
    "|আজকেও|আজও|आजही|आज पण|આજે પણ|ਅੱਜ ਵੀ|ଆଜି ବି|ଆଜି ମଧ୍ୟ"
)


# "You keep calling, please stop it": the calls and the "stop" are in two clauses.
_STOP_IT = (
    r"\b(?:(?:you|people|guys|they)\s+(?:always\s+)?(?:keep|are)|why\s+(?:are|do)\s+you(?:\s+keep)?)"
    r"(?:\s+on)?\s+call(?:ing)?\b(?:\s+(?:me|us|here))?[\s,.!?]+(?:(?:please|just|now|so)\s+)*"
    r"stop\s+(?:it|this|that)\b"
)


def _clean(text: str) -> str:
    """One spelling for both the text and the patterns: joiners and the dot below (Hindi, Bengali,
    Punjabi, Gujarati, Odia) go, because speech-to-text writes them or not."""
    text = unicodedata.normalize("NFKC", text)
    return re.sub("[\u200b-\u200d\u093c\u09bc\u0a3c\u0abc\u0b3c]", "", text)


def _compile(parts: list[str]) -> re.Pattern[str]:
    return re.compile(_clean("|".join(f"(?:{p})" for p in parts)))


_FIRM_RE, _REQUEST_RE, _NO_NEED_RE = _compile(_FIRM), _compile(_REQUESTS), _compile(_NO_NEED)
_AGAIN_RE, _STILL_RE = _compile(_AGAIN), _compile(_AGAIN + _STILL)
_FROM_NOW_ON_RE, _LIMIT_RE = _compile(_FROM_NOW_ON), _compile(_LIMIT)
_NOT_NOW_RE, _OTHER_RE = _compile(_LIMIT + _MOMENT), _compile(_OTHER)
_NOT_ASKED_RE = _compile(_NOT_ASKED)
_STOP_IT_RE = _compile([_STOP_IT])
_WHY_RE, _ALREADY_RE = re.compile(_WHY), _compile([_ALREADY])
_CLAUSE = re.compile(r"(?<=[.!?।;])\s+|,\s*|\s+but\s+")


def _again(clause: str) -> bool:
    # "Don't call again and again" may only ask for patience.
    return bool(_AGAIN_RE.search(clause.replace("again and again", "")))


def asks_not_to_be_called(text: str) -> bool:
    text = _clean(text).casefold().replace("\u2019", "'")
    text = re.sub(r"\s+", " ", _ALREADY_RE.sub(" ", text)).strip()
    plain = bool(_STOP_IT_RE.search(text))
    for clause in _CLAUSE.split(text):
        firm = bool(_FIRM_RE.search(clause))
        asked = firm or bool(_REQUEST_RE.search(clause))
        if not asked and not (_NO_NEED_RE.search(clause) and _STILL_RE.search(clause)):
            continue
        if _WHY_RE.search(clause) or _NOT_ASKED_RE.search(clause):
            continue
        if asked and _FROM_NOW_ON_RE.search(clause):
            return True
        if (firm or not asked or _again(clause)) and not _LIMIT_RE.search(clause):
            if not firm or not _OTHER_RE.search(text):
                return True
            continue
        plain = True
    return plain and not _NOT_NOW_RE.search(text) and not _OTHER_RE.search(text)
