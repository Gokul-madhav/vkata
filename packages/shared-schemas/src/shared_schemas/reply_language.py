"""Which language the agent's next reply is in, decided from what the caller said.

A rule in the prompt alone was not followed reliably ("Who gave you my number?" to a Telugu
agent got a Telugu answer). So the code decides, and each caller message carries one short line
for the model: "(Reply in English.)". The text test (api) and calls (voice-engine) share this.

- The caller's last whole sentence decides: its script, or for English letters its words (real
  English, or Telugu/Hindi typed in English letters).
- "Okay", "thank you", "haan ji", "tomorrow evening" decide nothing: the language in use stays.
- Only the agent's own languages count.
- Hindi and Marathi share one script (Devanagari), so their everyday words tell them apart.
- Nothing here calls a model or the network, and the same conversation always gives the same
  lines, so what the model has already read stays in its prompt cache.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

NAMES = {
    "en-IN": "English",
    "hi-IN": "Hindi",
    "te-IN": "Telugu",
    "ta-IN": "Tamil",
    "kn-IN": "Kannada",
    "ml-IN": "Malayalam",
    "bn-IN": "Bengali",
    "mr-IN": "Marathi",
    "gu-IN": "Gujarati",
    "pa-IN": "Punjabi",
    "od-IN": "Odia",
}
ENGLISH, HINDI, MARATHI = "en-IN", "hi-IN", "mr-IN"
_SCRIPTS = {
    "te-IN": (0x0C00, 0x0C7F),
    "kn-IN": (0x0C80, 0x0CFF),
    "ta-IN": (0x0B80, 0x0BFF),
    "ml-IN": (0x0D00, 0x0D7F),
    "hi-IN": (0x0900, 0x097F),  # Marathi too: see devanagari_language
    "bn-IN": (0x0980, 0x09FF),
    "gu-IN": (0x0A80, 0x0AFF),
    "pa-IN": (0x0A00, 0x0A7F),
    "od-IN": (0x0B00, 0x0B7F),
}


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# Everyday words that only one of the two languages has.
_MARATHI = _words(
    "आहे आहेत आहेस आहोत आहात नाही नाहीत नको नका मला तुम्ही तुमचा तुमची तुमचे तुमचं तुम्हाला माझा माझी माझे "
    "माझं आम्ही आम्हाला आमचा आमची आमचे आपण आपल्या आपला आपली काय कसं कसे कसा कशी कधी कुठे कुठं किती कोण "
    "कोणी कोणता करा करू करतो करते करायचं करायचे करायची करायचा केलं केले केला पाहिजे हवं हवे हवी आणि किंवा "
    "झालं झाले झाली होतं होईल सांगा सांगू येईल येतो येते येऊ उद्या नंतर आत्ता आता इथे तिथे मध्ये साठी बद्दल "
    "म्हणजे बरं छान मी ते हे त्या घ्या द्या बघा शकता शकतो शकते असेल पण दिला दिली दिलं कोणाला"
)
_HINDI = _words(
    "है हैं हूँ हूं था थी थे मुझे मुझको मैं मेरा मेरी मेरे आप आपका आपकी आपके आपको हम हमें हमारा हमारी तुम "
    "क्या कैसे कैसा कैसी कहाँ कहां कब क्यों कितना कितनी कितने कौन किसने नहीं मत चाहिए और लेकिन में से को ने "
    "रहा रही रहे करो करना करें कीजिए करता करती बताइए बताओ बताना यह ये वह वो अभी कल बाद अच्छा सकते सकता "
    "सकती गया गई दिया होगा होगी लगता जी हाँ हां"
)


def devanagari_language(text: str, languages: Sequence[str], current: str | None = None) -> str:
    """Hindi or Marathi, for text in Devanagari. An agent that speaks only one of them reads it
    as that one. When the words don't tell, the language in use stays."""
    spoken = [lang for lang in languages if lang in {HINDI, MARATHI}]
    if len(spoken) < 2:
        return spoken[0] if spoken else HINDI
    words = _WORD.findall(text)
    marathi = sum(w in _MARATHI or "ळ" in w for w in words)
    hindi = sum(w in _HINDI for w in words)
    if marathi != hindi:
        return MARATHI if marathi > hindi else HINDI
    return current if current in spoken else spoken[0]


# Said in every language, so they are no sign of a change.
_FILLERS = _words(
    "ok okay okey yes yeah yep ya no nope hello hi hey bye thanks thank thankyou super good fine "
    "sure great nice right correct alright cool perfect hmm hm mm oh ah sorry please sir madam "
    "maam bro boss ji haan han haa ha hanji haanji nahi accha acha achha theek thik sare sari "
    "avunu kaadu ledu andi seri aama illa howdu "
    "ఓకే థాంక్స్ థాంక్యూ థాంక్ యూ హలో హాయ్ బై సరే సారీ అవును అవునండి హా హాఁ ఆ కాదు లేదు అండి "
    "సరేనండి సూపర్ ప్లీజ్ "
    "ओके थैंक्स थैंक्यू थैंक यू हेलो हैलो हाय बाय सॉरी हाँ हां जी हाँजी नहीं ना अच्छा ठीक है सुपर "
    "प्लीज़ प्लीज धन्यवाद "
    "ஓகே தேங்க்ஸ் தேங்க்யூ ஹலோ பை சரி ஆமா இல்ல சாரி நன்றி "
    "ಓಕೆ ಥ್ಯಾಂಕ್ಸ್ ಥ್ಯಾಂಕ್ಯೂ ಹಲೋ ಬೈ ಸರಿ ಹೌದು ಇಲ್ಲ ಸಾರಿ "
    "ഓക്കെ ഓകെ താങ്ക്സ് താങ്ക്യൂ ഹലോ ബൈ ശരി അതെ ഇല്ല സോറി "
    "ওকে থ্যাংকস থ্যাংক ইউ ধন্যবাদ হ্যালো হাই বাই সরি হ্যাঁ হ্যা না ঠিক আছে আচ্ছা সুপার প্লিজ "
    "हो होय नाही बरं बर ठीके नमस्कार नमस्ते "
    "ઓકે થેંક્સ થેન્ક યુ આભાર હેલો હાય બાય સોરી હા ના ઠીક છે સારું સુપર પ્લીઝ "
    "ਓਕੇ ਥੈਂਕਸ ਥੈਂਕ ਯੂ ਧੰਨਵਾਦ ਹੈਲੋ ਹਾਏ ਬਾਏ ਸੌਰੀ ਸੋਰੀ ਹਾਂ ਜੀ ਨਹੀਂ ਠੀਕ ਹੈ ਅੱਛਾ ਪਲੀਜ਼ "
    "ଓକେ ଥ୍ୟାଙ୍କସ ଧନ୍ୟବାଦ ହେଲୋ ହାଏ ବାଏ ସରି ହଁ ନା ନାହିଁ ଠିକ ଅଛି ଆଚ୍ଛା ପ୍ଲିଜ"
)
_FILLER_PHRASES = re.compile(
    r"\b(?:thank(?:s| you)(?: so much| very much| a lot)?(?: for (?:calling|the call|your call))?"
    r"|tell me(?=\W*$)|go ahead|(?:just )?(?:one|a|1) (?:minute|second|moment|min|sec)|no problem"
    r"|that'?s (?:ok|okay|fine|all|right|good)|it'?s (?:ok|okay|fine)|i see|you too|not now"
    r"|good (?:morning|afternoon|evening|night))\b"
)

# Words that make an English sentence. Nouns, days, numbers and small words like "in the" are not
# here: "tomorrow evening" or "site visit" are said in every language.
_ENGLISH = _words(
    "i i'm im i've i'll i'd you your you're yours we we're our us he she they them their it it's "
    "its my me mine this that these those there who who's what what's whats when where which why "
    "how is are am was were be been do does did don't dont doesn't didn't can can't cannot could "
    "will won't would should shall may have has had haven't want wants need needs know give gave "
    "get got tell told send call come visit book like looking interested think say said speak "
    "talk help explain understand cost costs charge charges open close change cancel stop take "
    "make see any some not already"
)
_QUESTION = _words("who who's what what's whats when where which why how can do does is are will")

# Typed in English letters. Words that are also English ("me", "to", "is", "do") are left out.
_ROMAN = {
    "te-IN": _words(
        "naku naaku nenu meeru meru miru meeku miku mee naa nuvvu memu maaku enti emiti emi "
        "ela ekkada eppudu evaru entha enta enduku kavali kaavali kavala vaddu undi unda unnayi "
        "unnaya untundi untaya cheppandi cheppu chepandi cheyandi cheyali chestaru chesthara "
        "chestara ivvandi icharu ichcharu istara isthara ivvala repu ninna ikkada akkada inka "
        "ippudu tarvata taruvata kuda kooda gurinchi matladandi matladali matladu ayya "
        "vastanu vasthanu vastaru raavali ravali ravachu avutundi avuthundi chala konchem "
        "avasaram untunda untara untaru unnara unnaru vivaralu dhara telusu teliyadu ledandi "
        "kosam lo ki undaa"
    ),
    "hi-IN": _words(
        "mujhe mujhko mera meri mere aap aapka aapki aapke aapko tum hum hame humein hamara kya "
        "kyu kyun kaise kaisa kitna kitne kitni kab kahan kaha kaun kisne kisko kis hai hain hoon "
        "hun tha thi raha rahi rahe chahiye chahie karo karna karke karte kariye kijiye karein "
        "karta karti bolo boliye bataiye batao bata baat mein ka ki ke ko se aur lekin abhi baad "
        "nahin mat diya dijiye dena lena liya aana aaunga jana wala wali kuch bahut kal aaj sakte "
        "sakta sakti milega hoga hogi lagta lagega samajh yeh woh isme"
    ),
    "ta-IN": _words(
        "enakku ennoda naan neenga unga enna eppo enga evlo yaaru vendum venum vendam irukku "
        "irukka sollunga pannunga epdi eppadi inga naalaikku konjam panna mudiyuma"
    ),
    "kn-IN": _words(
        "nanage nanna naanu neevu nimma yenu enu yaavaga elli eshtu yaaru beku beda ide ideya "
        "heli maadi hege illi naale swalpa bagge"
    ),
    "ml-IN": _words(
        "enikku ente njan ningal ningalude enthu enthaanu eppol evide ethra aaranu venam venda "
        "undo undu parayu parayoo cheyyu engane ivide naale kurachu"
    ),
    "bn-IN": _words(
        "amar amake ami apni apnar apnake tumi tomar koto kothay kokhon keno kemon ache achhe "
        "nei bolun bolo korun korte korbo chai lagbe dorkar hobe parbo parben ekhon ekta kichu "
        "jonno theke ki kintu bhalo ke diyeche"
    ),
    "mr-IN": _words(
        "mala mazha mazhi maza majha majhi tumhi tumhala tumcha tumchi aahe ahe aahet ahet kiti "
        "kuthe kadhi kay kaay kasa kashi pahije pahije havay havi nako naka sanga karaycha "
        "karaychi udya ani kon aamhi amhi yeil"
    ),
    "gu-IN": _words(
        "mane maru mari maro tame tamaru tamari tamaro tamne ketla ketlu ketli kyare kya kem che "
        "chhe nathi joie joiye joiae karvu karvi hoy shu su aapo kaho aavti ane hu"
    ),
    "pa-IN": _words(
        "mainu menu mainnu tuhada tuhadi tuhade tuhanu tusi tussi sanu kinna kinne kinni kithe "
        "kiddan kivein kadon da di de nu vich chahida chahidi dasso karna hega haiga ki"
    ),
    "od-IN": _words(
        "mote mora mu apana apananka apananku tume kete keuthi kebe kemiti kana kahinki achhi "
        "darkar kuhantu karantu heba pariba au pain mun"
    ),
}
# Languages whose typed words overlap with Hindi's: they count only for an agent that speaks them.
_COUNT_IF_SPOKEN = frozenset({"bn-IN", "mr-IN", "gu-IN", "pa-IN", "od-IN"})

_NAME_WORDS = {
    "en-IN": "english|inglish|ఇంగ్లీష్|ఇంగ్లీషు|ఇంగ్లిష్|अंग्रेज़ी|अंग्रेजी|इंग्लिश|ஆங்கில\\w*|இங்கிலீஷ்"
    "|ಇಂಗ್ಲಿಷ್|ಇಂಗ್ಲೀಷ್|ഇംഗ്ലീഷ്",
    "hi-IN": "hindi|హిందీ|హిందీలో|हिंदी|हिन्दी|ஹிந்தி\\w*|இந்தி\\w*|ಹಿಂದಿ\\w*|ഹിന്ദി\\w*",
    "te-IN": "telugu|తెలుగు|తెలుగులో|तेलुगु|तेलुगू|தெலுங்கு\\w*|ತೆಲುಗು\\w*|തെലുങ്ക\\w*",
    "ta-IN": "tamil|తమిళం|తమిళంలో|तमिल|தமிழ்\\w*|தமிழ\\w*|ತಮಿಳು\\w*|തമിഴ\\w*",
    "kn-IN": "kannada|కన్నడ|కన్నడలో|कन्नड़|कन्नड|கன்னட\\w*|ಕನ್ನಡ\\w*|കന്നഡ\\w*",
    "ml-IN": "malayalam|మలయాళం|మలయాళంలో|मलयालम|மலையாள\\w*|ಮಲಯಾಳ\\w*|മലയാള\\w*",
    "bn-IN": "bengali|bangla|బెంగాలీ\\S*|बंगाली\\S*|बांग्ला|বাংলা\\S*|বাঙ্গলা\\S*|বেঙ্গলি\\S*",
    "mr-IN": "marathi|మరాఠీ\\S*|मराठी\\S*",
    "gu-IN": "gujarati|gujrati|గుజరాతీ\\S*|गुजराती\\S*|ગુજરાતી\\S*",
    "pa-IN": "punjabi|panjabi|పంజాబీ\\S*|पंजाबी\\S*|ਪੰਜਾਬੀ\\S*",
    "od-IN": "odia|oriya|ఒడియా\\S*|ओडिया\\S*|उड़िया\\S*|ଓଡ଼ିଆ\\S*|ଓଡିଆ\\S*",
}
# English and Hindi as people name them in the newer languages.
_NAME_WORDS[ENGLISH] += (
    "|ইংরেজি\\S*|ইংরাজি\\S*|ইংলিশ\\S*|इंग्रजी\\S*|इंग्लिश\\S*|અંગ્રેજી\\S*|ઇંગ્લિશ\\S*|ਅੰਗਰੇਜ਼ੀ\\S*"
    "|ਅੰਗਰੇਜ਼ੀ\\S*|ਇੰਗਲਿਸ਼\\S*|ਇੰਗਲਿਸ਼\\S*|ଇଂରାଜୀ\\S*|ଇଂଲିଶ\\S*"
)
_NAME_WORDS[HINDI] += "|হিন্দি\\S*|हिंदीत\\S*|हिन्दीत\\S*|હિન્દી\\S*|હિંદી\\S*|ਹਿੰਦੀ\\S*|ହିନ୍ଦୀ\\S*"
_ASK = re.compile(
    r"\b(?:speak|talk|say|tell|explain|continue|answer|reply|please|switch|change|matlad\w*|"
    r"chepp?\w*|baat|bolo|boliye|bol|bataiye|batao|pesu\w*|maatadi|mathadi|samsari\w*)\b"
    r"|మాట్లాడ|చెప్ప|बात|बोल|बता|பேசு|சொல்லு|ಮಾತಾಡಿ|ಮಾತನಾಡಿ|ಹೇಳಿ|സംസാരി|പറയ"
    r"|\b(?:bolun|kotha|sanga|vaat|gal|kuhantu|katha)\b"
    r"|বলুন|বলো|বলেন|বলবেন|কথা|सांग|બોલ|વાત|કહો|ਬੋਲ|ਗੱਲ|ਦੱਸ|କୁହ|କଥା"
)
_REFUSED = re.compile(
    r"\b(?:don'?t|do not|can'?t|cannot|not|no|nahi|nahin|raadu|radu|teliyadu)\b"
    r"|రాదు|తెలియదు|వద్దు|नहीं|मत|தெரியா|வேண்டாம்|ಬರಲ್ಲ|ಬೇಡ|അറിയില്ല|വേണ്ട"
    r"|(?<!\S)না(?!\S)|नाही|नको|નથી|નહીં|નહિ|ਨਹੀਂ|ନାହିଁ|ନାହି"
)
_SENTENCES = re.compile(r"[.?!।\n]+")
# The caller's words in letters of any script, with the vowel signs that \w leaves out.
# The danda (।, ॥) ends a sentence and is not a letter.
_WORD = re.compile(r"[a-z]+(?:'[a-z]+)?|[\u0900-\u0963\u0966-\u0dff\u200c\u200d]+|\d+")
_NOTE_LINES = re.compile(r"^\(.*\)$", re.MULTILINE)  # "(The call has connected.)": not the caller


def _script(word: str) -> str | None:
    code = ord(word[0])
    return next((lang for lang, (lo, hi) in _SCRIPTS.items() if lo <= code <= hi), None)


def _asked_for(sentence: str, languages: Sequence[str]) -> str | None:
    """ "English please", "తెలుగులో మాట్లాడండి": the language the caller asks for by name."""
    if not _ASK.search(sentence) or _REFUSED.search(sentence):
        return None
    named = [
        lang for lang in languages if re.search(rf"(?<!\w)(?:{_NAME_WORDS[lang]})(?!\w)", sentence)
    ]
    return named[0] if len(named) == 1 else None


def _sentence_language(
    sentence: str, languages: Sequence[str], heard: str | None, current: str
) -> str | None:
    """The language of one sentence, or None when it says nothing about it."""
    if asked := _asked_for(sentence, languages):
        return asked
    words = [w for w in _WORD.findall(_FILLER_PHRASES.sub(" ", sentence)) if w not in _FILLERS]
    if not words:
        return None
    latin = [w for w in words if w[0].isascii() and not w[0].isdigit()]
    english = sum(w in _ENGLISH for w in latin)
    # Votes per Indian language: its script counts whoever wrote it, and so do its words typed in
    # English letters.
    votes = dict.fromkeys(_SCRIPTS, 0)
    for word in words:
        if script := _script(word):
            votes[script] += 1
    in_script = any(votes.values())
    votes[MARATHI] = 0
    if votes[HINDI]:
        # The speech recognition's own ear decides when the words don't.
        usual = heard if heard in {HINDI, MARATHI} else current
        votes[devanagari_language(sentence, languages, usual)] = votes.pop(HINDI)
        votes.setdefault(HINDI, 0)
    for lang, known in _ROMAN.items():
        if lang in languages or lang not in _COUNT_IF_SPOKEN:
            votes[lang] += sum(w in known for w in latin)
    best = max(votes, key=lambda lang: votes[lang])
    whole_english = english >= 1 and (
        len(latin) >= 3 or (len(latin) == 2 and latin[0] in _QUESTION)
    )
    if votes[best] and not (whole_english and english >= 2 and english > votes[best]):
        # Speech recognition may write spoken English in Telugu letters; it knows what it heard.
        if in_script and heard == ENGLISH and ENGLISH in languages and len(words) >= 3:
            return ENGLISH
        return best if best in languages else None
    if whole_english:
        return ENGLISH if ENGLISH in languages else None
    # Not clear from the words: believe the speech recognition when there is a real sentence.
    return heard if heard in languages and len(words) >= 3 else None


def reply_language(
    text: str, languages: Sequence[str], current: str, heard: str | None = None
) -> str:
    """The language to answer `text` in. `heard` is what the speech recognition reported."""
    known = [lang for lang in languages if lang in NAMES]
    if heard == "or-IN":  # Sarvam's other code for Odia
        heard = "od-IN"
    clean = _NOTE_LINES.sub(" ", text).lower().replace("\u2019", "'")
    for sentence in reversed(_SENTENCES.split(clean)):
        if found := _sentence_language(sentence, known, heard, current):
            return found
    return current


def is_caller_text(text: str) -> bool:
    """False for our own notes in a user message, like "(The call has connected.)"."""
    return bool(_NOTE_LINES.sub("", text).strip())


# Said beside every caller message: rules far above are forgotten during a call, this is not.
STYLE = (
    "One or two short, correct sentences, at most about 20 words, warm and calm. If their words "
    "make no sense here, don't say you understood: ask them to say it again. If they tell you a "
    "problem, a soft kind word first: never thank them for it or say it back. Say thanks only "
    "at the goodbye. Say dates and months in the reply's own language. Don't list or ask "
    "again what you already listed or asked. If they just made a choice, first a short compliment "
    "on their taste in new words, with no claim about the place or product. If they clearly joked, "
    "laugh a little. If they are annoyed, scolding or busy, never laugh or praise: a short sorry "
    "and help. If "
    "they want to stop, only a kind goodbye."
)
# A full stop inside "4.5 lakh" or "7 a.m." does not end the sentence.
_QUESTION_ASKED = re.compile(r"(?:[^.!?।\n]|\.(?!\s))*\?")


def last_question(agent_said: str) -> str:
    """The last question in what the agent said, safe to quote in a note ("" when none)."""
    found = _QUESTION_ASKED.findall(agent_said)
    return " ".join(re.sub(r"[()\"]", " ", found[-1]).split())[-160:] if found else ""


# "Are you an AI / a robot / a recording?" in the ways callers say it. The word alone is not enough:
# "AI course" or "robot project" may be what the business sells.
_MACHINE = (
    r"(?:\ba\.?i\.?\b|\b(?:ro)?bots?\b|\bmachine\b|\bcomputer\b|\brecord(?:ing|ed)\b"
    r"|\bautomated\b|\breal (?:person|human)\b|\bhuman\b|ఏఐ|ఎఐ|రోబో\w*|బాట్|మెషిన్|మిషన్|కంప్యూటర్|రికార్డింగ్"
    r"|एआई|ए आई|रोबोट|बॉट|मशीन|कंप्यूटर|रिकॉर्डिंग|ஏஐ|ரோபோ\w*|இயந்திரம்|ಎಐ|ರೋಬೋ\w*|എഐ|റോബോ\w*"
    r"|এআই|রোবট|એઆઈ|રોબોટ|ਏਆਈ|ਰੋਬੋਟ|ଏଆଇ|ରୋବଟ)"
)
_YOU = (
    r"(?:\b(?:you|u|this|it|meeru|miru|nuvvu|aap|tum|neenga|neevu|ningal|apni|tumhi|tame|tusi)\b"
    r"|మీరు|నువ్వు|మీరేనా|ఇది|आप|तुम|ये|यह|तुम्ही|நீங்க\w*|இது|ನೀವು|ಇದು|നിങ്ങൾ|ഇത്|আপনি|তুমি|তમે|તમે|ਤੁਸੀਂ|ଆପଣ)"
)
_ASKS_IF_AI = re.compile(
    rf"{_YOU}(?:\W+\w+){{0,3}}?\W+{_MACHINE}|{_MACHINE}(?:\W+\w+){{0,2}}?\W+{_YOU}"
    rf"|^\W*(?:\w+\W+){{0,2}}{_MACHINE}\s*(?:\w{{1,3}})?\s*\?",
    re.IGNORECASE,
)
HONEST = (
    " They ask if you are a machine or a person: first say honestly, in one warm sentence, that "
    "you are an AI assistant with the team, then offer to help."
)


def asks_if_ai(text: str) -> bool:
    """True when the caller asks whether they are talking to an AI, a robot or a recording."""
    return bool(_ASKS_IF_AI.search(text))


def reply_note(language: str, agent_said: str = "", caller_said: str = "") -> str:
    """The note beside a caller message. `agent_said`: the agent's reply just before it."""
    asked = last_question(agent_said)
    again = (
        f' You just asked "{asked}": don\'t ask that or its list again now, unless they did not '
        "hear or understand it."
        if asked
        else ""
    )
    honest = HONEST if asks_if_ai(caller_said) else ""
    return f"(Reply in {NAMES[language]}. {STYLE}{again}{honest})"
