"""Bengali, Marathi, Gujarati, Punjabi and Odia: opt-out, voice switching, numbers, fixed lines."""

from __future__ import annotations

import pytest

from shared_schemas.reply_language import NAMES
from voice_engine.conversation.opt_out import asks_not_to_be_called
from voice_engine.conversation.phrases import PHRASES
from voice_engine.conversation.providers import SARVAM_LANGUAGE
from voice_engine.conversation.voice_language import detect_language
from voice_engine.speech.normalize import PERCENT, RUPEES
from voice_engine.speech.prepare import SpeechConfig, SpeechPreparer
from voice_engine.speech.pronunciation import LANGUAGES

ALL = tuple(NAMES)


def test_every_language_is_known_everywhere() -> None:
    assert set(PHRASES) == set(SARVAM_LANGUAGE) == set(LANGUAGES) == set(NAMES)
    assert set(RUPEES) == set(PERCENT) == set(NAMES) - {"en-IN"}


@pytest.mark.parametrize(
    "text",
    [
        # Bengali
        "আমাকে আর ফোন করবেন না",
        "আর কখনো কল করবেন না।",
        "ফোন করবেন না",
        "দয়া করে আমাকে আর কল করবেন না",
        "কল করা বন্ধ করুন",
        "আমার নম্বর মুছে দিন",
        "আমার নম্বরটা ডিলিট করে দিন",
        "আবার ফোন করলে পুলিশে অভিযোগ করব",
        "আমাকে বিরক্ত করবেন না",
        "কাল থেকে ফোন করবেন না",
        "আজকেও ফোন করেছেন, আর ফোন করবেন না",
        "আর কল করার দরকার নেই",
        "phone korben na",
        "আমার নাম্বার আপনাদের সিস্টেম থেকে চিরতরে মুছে দিন।",
        "আমার নাম্বারটা ডু নট কল লিস্টে রাখুন।",
        # Marathi
        "मला परत कॉल करू नका",
        "मला फोन करू नका",
        "कॉल करू नका.",
        "पुन्हा कधीही फोन करू नका",
        "मला कॉल नको",
        "फोन करणं बंद करा",
        "माझा नंबर काढून टाका",
        "परत फोन केला तर पोलीस तक्रार करेन",
        "मला त्रास देऊ नका",
        "उद्यापासून कॉल करू नका",
        "परत फोन करायची गरज नाही",
        "call karu naka",
        "आजपासून मला कुठलाही कॉल येता कामा नये.",
        "मला कॉल करणं ताबडतोब बंद करा.",
        # Gujarati
        "મને ફરીથી ફોન ના કરતા",
        "મને ફોન કરશો નહીં",
        "હવે મને ફોન ન કરશો",
        "ક્યારેય કૉલ ના કરો",
        "ફોન કરવાનું બંધ કરો",
        "મારો નંબર કાઢી નાખો",
        "મને હેરાન ના કરો",
        "કાલથી ફોન ના કરતા",
        "મારે ફોન નથી જોઈતા",
        "ફરી ફોન કરવાની જરૂર નથી",
        "મારે તમારા કોઈ કોલ જોઈતા નથી, કાયમ માટે બંધ કરો.",
        "આજ પછી મારા નંબર પર ફોન ન આવવો જોઈએ.",
        # Punjabi
        "ਮੈਨੂੰ ਦੁਬਾਰਾ ਫੋਨ ਨਾ ਕਰੋ",
        "ਮੈਨੂੰ ਕਾਲ ਨਾ ਕਰਿਓ",
        "ਫ਼ੋਨ ਨਾ ਕਰੋ ਜੀ",
        "ਕਦੇ ਵੀ ਫੋਨ ਨਾ ਕਰਨਾ",
        "ਫੋਨ ਕਰਨਾ ਬੰਦ ਕਰੋ",
        "ਮੇਰਾ ਨੰਬਰ ਹਟਾ ਦਿਓ",
        "ਮੈਨੂੰ ਤੰਗ ਨਾ ਕਰੋ",
        "ਅੱਜ ਤੋਂ ਬਾਅਦ ਫੋਨ ਨਾ ਕਰੋ",
        "ਦੁਬਾਰਾ ਫੋਨ ਕਰਨ ਦੀ ਲੋੜ ਨਹੀਂ",
        "ਹੁਣ ਤੋਂ ਮੈਨੂੰ ਤੁਹਾਡੀ ਕੰਪਨੀ ਵੱਲੋਂ ਕੋਈ ਕਾਲ ਨਹੀਂ ਆਉਣੀ ਚਾਹੀਦੀ।",
        # Odia
        "ମୋତେ ଆଉ ଫୋନ କରନ୍ତୁ ନାହିଁ",
        "ଆଉ କେବେ କଲ୍ କରିବେ ନାହିଁ",
        "ଫୋନ କରନ୍ତୁ ନାହିଁ",
        "ମୋତେ କଲ କର ନାହିଁ",
        "କଲ କରିବା ବନ୍ଦ କରନ୍ତୁ",
        "ମୋ ନମ୍ବର ହଟାଇ ଦିଅନ୍ତୁ",
        "ମୋତେ ବିରକ୍ତ କରନ୍ତୁ ନାହିଁ",
        "କାଲିଠାରୁ ଫୋନ କରନ୍ତୁ ନାହିଁ",
        "ପୁଣି ଫୋନ କରିବା ଦରକାର ନାହିଁ",
        "ଏହି ନମ୍ବରକୁ କଲ୍ କରିବା ଏବେଠାରୁ ସମ୍ପୂର୍ଣ୍ଣ ବନ୍ଦ କରିଦିଅନ୍ତୁ।",
        "ଆଜିଠାରୁ ମୋତେ କୌଣସି କଲ୍ ଆସିବା ଉଚିତ୍ ନୁହେଁ।",
    ],
)
def test_asks_to_stop(text: str) -> None:
    assert asks_not_to_be_called(text)


@pytest.mark.parametrize(
    "text",
    [
        # Bengali
        "এখন ফোন করবেন না, আমি গাড়ি চালাচ্ছি",
        "রবিবার ফোন করবেন না",
        "অফিসের সময়ে কল করবেন না",
        "আপনি আমাকে ফোন করবেন না?",
        "ফোন করবেন না, আমি আপনাকে ফোন করব",
        "ফোনটা কাটবেন না",
        "আমার নম্বর ডিলিট করবেন না",
        "আমাকে কাল আবার ফোন করুন",
        "ফোন না করে মেসেজ করুন",
        "আমার দরকার নেই",
        "দুই দিন ফোন করবেন না",
        # Marathi
        "आत्ता कॉल करू नका, मी गाडी चालवतोय",
        "रविवारी फोन करू नका",
        "दुपारी कॉल करू नका",
        "कॉल करू नका, मी तुम्हाला कॉल करेन",
        "फोन कट करू नका",
        "फोन नको, ईमेल पाठवा.",
        "माझा नंबर डिलीट करू नका",
        "मला उद्या परत फोन करा",
        "मला नको, धन्यवाद",
        "दोन दिवस कॉल करू नका",
        # Gujarati
        "અત્યારે ફોન ના કરશો, હું ગાડી ચલાવું છું",
        "રવિવારે ફોન ના કરતા",
        "મને ફોન કરો ના",
        "મને કાલે ફરી ફોન કરજો",
        "મારો નંબર ડિલીટ ના કરતા",
        "ફોન ના કરતા, હું તમને ફોન કરીશ",
        "મારે નથી જોઈતું",
        "તમે ફોન કરશો નહીં?",
        # Punjabi
        "ਹੁਣੇ ਫੋਨ ਨਾ ਕਰੋ, ਮੈਂ ਗੱਡੀ ਚਲਾ ਰਿਹਾ ਹਾਂ",
        "ਐਤਵਾਰ ਨੂੰ ਫੋਨ ਨਾ ਕਰੋ",
        "ਮੈਨੂੰ ਕੱਲ੍ਹ ਦੁਬਾਰਾ ਫੋਨ ਕਰੋ",
        "ਫੋਨ ਨਾ ਕਰੋ, ਮੈਂ ਤੁਹਾਨੂੰ ਫੋਨ ਕਰਾਂਗਾ",
        "ਮੇਰਾ ਨੰਬਰ ਡਿਲੀਟ ਨਾ ਕਰੋ",
        "ਮੈਨੂੰ ਨਹੀਂ ਚਾਹੀਦਾ",
        # Odia
        "ଏବେ ଫୋନ କରନ୍ତୁ ନାହିଁ, ମୁଁ ବ୍ୟସ୍ତ ଅଛି",
        "ରବିବାର ଫୋନ କରନ୍ତୁ ନାହିଁ",
        "ମୋତେ କାଲି ପୁଣି ଫୋନ କରନ୍ତୁ",
        "ଆପଣ ଫୋନ କରିବେ ନାହିଁ?",
        "ମୋ ନମ୍ବର ଡିଲିଟ କରନ୍ତୁ ନାହିଁ",
        "ମୋର ଦରକାର ନାହିଁ",
    ],
)
def test_harmless(text: str) -> None:
    assert not asks_not_to_be_called(text)


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("আচ্ছা, বুঝেছি", "bn-IN"),
        ("તમે ક્યારે free છો?", "gu-IN"),
        ("ਤੁਸੀਂ ਕਦੋਂ free ਹੋ?", "pa-IN"),
        ("ଆପଣ କେବେ free ଅଛନ୍ତି?", "od-IN"),
        ("तुम्ही कधी free आहात?", "mr-IN"),
        ("आप कब free हैं?", "hi-IN"),
    ],
)
def test_the_voice_follows_the_script(text: str, language: str) -> None:
    assert detect_language(text, ALL, final=True) == language


def test_marathi_and_hindi_voice() -> None:
    # The first word of a reply doesn't tell: the language the LLM was told to use does.
    assert detect_language("अच्छा", ALL, final=False, wanted="mr-IN") == "mr-IN"
    assert detect_language("अच्छा", ALL, final=False, wanted="hi-IN") == "hi-IN"
    assert detect_language("अच्छा", ("mr-IN", "en-IN"), final=False) == "mr-IN"
    assert detect_language("अच्छा", ("hi-IN", "en-IN"), final=False) == "hi-IN"


@pytest.mark.parametrize("language", [lang for lang in ALL if lang != "en-IN"])
def test_fixed_lines_are_spoken_in_their_own_voice(language: str) -> None:
    for line in vars(PHRASES[language]).values():
        assert detect_language(line, ALL, final=True, current=language) == language


@pytest.mark.parametrize(
    ("text", "language", "spoken"),
    [
        ("দাম ₹50", "bn-IN", "দাম 50 টাকা"),
        ("किंमत ₹50 आहे", "mr-IN", "किंमत 50 रुपये आहे"),
        ("10% सूट आहे", "mr-IN", "10 टक्के सूट आहे"),
        ("10% छूट है", "hi-IN", "10 प्रतिशत छूट है"),
        ("ભાવ ₹5000 છે", "gu-IN", "ભાવ five thousand રૂપિયા છે"),
        ("ਕੀਮਤ ₹50 ਹੈ", "pa-IN", "ਕੀਮਤ 50 ਰੁਪਏ ਹੈ"),
        ("ଦାମ ₹50", "od-IN", "ଦାମ 50 ଟଙ୍କା"),
    ],
)
def test_money_and_percent(text: str, language: str, spoken: str) -> None:
    assert SpeechPreparer(SpeechConfig(), None, language).prepare(text).text == spoken


@pytest.mark.parametrize(
    "laugh",
    ["Haha,", "Ha ha!", "హహ,", "हाहा,", "ஹாஹா,", "ಹಹ,", "ഹഹ,", "হাহা,", "હાહા,", "ਹਾਹਾ,", "ହାହା,"],
)
def test_a_written_laugh_reaches_the_voice_as_written(laugh: str) -> None:
    text = f"{laugh} okay."
    assert SpeechPreparer(SpeechConfig(), None).prepare(text).text == text
