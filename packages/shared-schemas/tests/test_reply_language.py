"""The language of the next reply is decided in code (shared_schemas/reply_language.py)."""

from __future__ import annotations

import pytest

from shared_schemas.reply_language import is_caller_text, last_question, reply_language, reply_note

ALL = ("te-IN", "hi-IN", "en-IN")
SOUTH = ("ta-IN", "kn-IN", "ml-IN", "en-IN")


@pytest.mark.parametrize(
    "text",
    [
        "Who gave you my number?",
        "What is the price for cleaning?",
        "I am busy now, please call me at 6 in the evening.",
        "How much?",
        "How much does it cost?",
        "Who is this?",
        "Please call me tomorrow",
        "Okay. Where is your clinic?",
        "Where is the clinic? Okay, thank you.",
        "I\u2019m not interested",
        "My name is రమేష్",
        "Do you have parking",
        "Tell me about the clinic",
        "English please",
        "Can you speak in English",
        "ఇంగ్లీష్ లో మాట్లాడండి",
        "I don't understand Telugu",
    ],
)
def test_a_whole_english_sentence_is_answered_in_english(text: str) -> None:
    assert reply_language(text, ALL, "te-IN") == "en-IN"
    assert reply_language(text, ALL, "hi-IN") == "en-IN"
    # An agent without English keeps its own language.
    assert reply_language(text, ("te-IN",), "te-IN") == "te-IN"


@pytest.mark.parametrize(
    "text",
    [
        "okay", "Okay super", "yes okay", "Thank you", "thank you so much for calling",
        "budget okay", "tomorrow evening", "in the evening", "2 BHK", "50 lakhs", "Yes, tell me",
        "ఓకే", "థాంక్యూ", "ओके थैंक्यू", "हाँ जी", "ठीक है, thank you", "సరే", "...", "",
        "9 am", "one minute", "Site visit", "no", "hmm",
    ],
)  # fmt: skip
@pytest.mark.parametrize("current", ALL)
def test_short_fillers_keep_the_language_in_use(text: str, current: str) -> None:
    assert reply_language(text, ALL, current) == current


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("चेकअप में कितना टाइम लगता है?", "hi-IN"),
        ("मेरा नंबर किसने दिया?", "hi-IN"),
        ("mera number kisne diya", "hi-IN"),
        ("cleaning ka price kitna hai?", "hi-IN"),
        ("kal subah call karna", "hi-IN"),
        ("Hindi mein baat karo", "hi-IN"),
        ("Can we talk in Hindi?", "hi-IN"),
        ("నాకు site visit book చేయాలి", "te-IN"),
        ("OK, clinic ఎక్కడ ఉంది?", "te-IN"),
        ("cleaning ki entha avutundi?", "te-IN"),
        ("naa number meeku evaru icharu", "te-IN"),
        ("repu vastanu", "te-IN"),
        ("Sunday open untunda", "te-IN"),
        ("Telugu lo matladandi please", "te-IN"),
    ],
)
def test_telugu_and_hindi_in_their_script_or_in_english_letters(text: str, language: str) -> None:
    for current in ALL:
        assert reply_language(text, ALL, current) == language


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("விலை எவ்வளவு?", "ta-IN"),
        ("clinic enga irukku", "ta-IN"),
        ("ಬೆಲೆ ಎಷ್ಟು?", "kn-IN"),
        ("nanage appointment beku", "kn-IN"),
        ("വില എത്രയാണ്?", "ml-IN"),
        ("enikku appointment venam", "ml-IN"),
    ],
)
def test_the_other_languages(text: str, language: str) -> None:
    assert reply_language(text, SOUTH, "en-IN") == language
    assert reply_language(text, ALL, "en-IN") == "en-IN"  # not one of the agent's languages


def test_okay_after_english_stays_english_and_hindi_late_in_the_call_switches() -> None:
    current, seen = "te-IN", []
    for text in (
        "హా చెప్పండి",
        "okay, thank you",
        "How much does a check-up cost at your clinic?",
        "okay",
        "चेकअप में कितना टाइम लगता है?",
        "okay",
    ):
        current = reply_language(text, ALL, current)
        seen.append(current)
    assert seen == ["te-IN", "te-IN", "en-IN", "en-IN", "hi-IN", "hi-IN"]


def test_speech_recognition_helps_when_the_words_do_not_tell() -> None:
    # Spoken English that was written in Telugu letters.
    assert reply_language("వాట్ ఈజ్ ద ప్రైస్", ALL, "te-IN", "en-IN") == "en-IN"
    # English letters it can't place, a real sentence.
    assert (
        reply_language("Kukatpally Miyapur dooram bayaluderatam", ALL, "en-IN", "te-IN") == "te-IN"
    )
    # A filler is still a filler, and clear words win over a wrong guess.
    assert reply_language("okay", ALL, "te-IN", "en-IN") == "te-IN"
    assert reply_language("Who gave you my number?", ALL, "te-IN", "te-IN") == "en-IN"
    assert reply_language("okay", ALL, "en-IN", "ta-IN") == "en-IN"


def test_our_own_notes_are_not_the_caller() -> None:
    assert not is_caller_text("(The call has connected.)")
    assert is_caller_text("(The call has connected.)\nhello")
    note = "(System note, not from the caller: the call must end in about 30 seconds.)"
    assert reply_language(note, ALL, "te-IN") == "te-IN"
    assert reply_note("hi-IN").startswith("(Reply in Hindi. ")


# ---------- Bengali, Marathi, Gujarati, Punjabi, Odia ----------

EVERY = ("en-IN", "hi-IN", "mr-IN", "bn-IN", "gu-IN", "pa-IN", "od-IN", "te-IN", "ta-IN")


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("এর দাম কত?", "bn-IN"),
        ("আমি কাল বিকেলে আসতে পারি।", "bn-IN"),
        ("clinic কোথায়?", "bn-IN"),
        ("amar ekta appointment lagbe", "bn-IN"),
        ("याची किंमत किती आहे?", "mr-IN"),
        ("मला उद्या वेळ आहे", "mr-IN"),
        ("तुम्ही कुठे आहात?", "mr-IN"),
        ("mala udya yeil ka", "mr-IN"),
        ("इसकी कीमत कितनी है?", "hi-IN"),
        ("मुझे कल का टाइम चाहिए", "hi-IN"),
        ("mujhe kal ka time chahiye", "hi-IN"),
        ("આનો ભાવ કેટલો છે?", "gu-IN"),
        ("mane kale time joie che", "gu-IN"),
        ("ਇਸਦੀ ਕੀਮਤ ਕਿੰਨੀ ਹੈ?", "pa-IN"),
        ("tusi kithe ho", "pa-IN"),
        ("ଏହାର ଦାମ କେତେ?", "od-IN"),
        ("मराठीत बोला", "mr-IN"),
        ("বাংলায় কথা বলুন", "bn-IN"),
        ("Can you speak in Bengali?", "bn-IN"),
        ("ਪੰਜਾਬੀ ਵਿੱਚ ਗੱਲ ਕਰੋ", "pa-IN"),
        ("इंग्रजीत बोला", "en-IN"),
        ("What is the price?", "en-IN"),
    ],
)
@pytest.mark.parametrize("current", ["en-IN", "te-IN"])
def test_the_newer_languages_are_told_apart(text: str, language: str, current: str) -> None:
    assert reply_language(text, EVERY, current) == language


@pytest.mark.parametrize("text", ["ठीक", "हो", "ঠিক আছে", "હા", "ਹਾਂ ਜੀ", "ହଁ", "ধন্যবাদ।"])
@pytest.mark.parametrize("current", ["mr-IN", "bn-IN", "en-IN"])
def test_short_answers_in_the_newer_languages_change_nothing(text: str, current: str) -> None:
    assert reply_language(text, EVERY, current) == current


def test_hindi_and_marathi_share_a_script() -> None:
    # No telling word: what was heard decides, then the language in use.
    assert reply_language("टू बीएचके फ्लॅट", EVERY, "mr-IN") == "mr-IN"
    assert reply_language("टू बीएचके फ्लॅट", EVERY, "hi-IN") == "hi-IN"
    assert reply_language("टू बीएचके फ्लॅट", EVERY, "en-IN", "mr-IN") == "mr-IN"
    # An agent with only one of them reads the script as that one, as before.
    assert reply_language("याची किंमत किती आहे?", ("hi-IN", "en-IN"), "en-IN") == "hi-IN"
    assert reply_language("टू बीएचके", ("mr-IN", "en-IN"), "en-IN") == "mr-IN"


def test_an_agent_without_the_newer_languages_is_not_affected() -> None:
    # "karna" is in the Punjabi list too: a Hindi agent must still hear Hindi.
    assert reply_language("kal subah call karna", ALL, "en-IN") == "hi-IN"
    assert reply_language("এর দাম কত?", ALL, "te-IN") == "te-IN"


def test_sarvams_second_code_for_odia() -> None:
    assert reply_language("mu asantakali asibi", EVERY, "en-IN", "or-IN") == "od-IN"


def test_every_language_has_a_note() -> None:
    assert reply_note("od-IN").startswith("(Reply in Odia. ")


def test_the_note_names_the_question_just_asked() -> None:
    said = "Nice pick! Which time suits you: 6 to 7 am (morning) or 5 to 6 pm? Take your time."
    asked = "Which time suits you: 6 to 7 am morning or 5 to 6 pm?"
    assert last_question(said) == asked
    note = reply_note("en-IN", said)
    assert f'You just asked "{asked}"' in note and "unless they did not hear" in note
    assert not is_caller_text(note)  # still one line in brackets: never taken for the caller
    assert "You just asked" not in reply_note("en-IN", "Thanks, have a great day!")
    assert last_question("सही है। आपका budget कितना है?") == "आपका budget कितना है?"
    assert last_question("Nice. Is 4.5 lakh okay?") == "Is 4.5 lakh okay?"
    assert last_question("Sure. Shall we say 7 a.m.?") == "Shall we say 7 a.m.?"


def test_the_note_never_laughs_at_an_annoyed_caller() -> None:
    assert "annoyed" in reply_note("te-IN") and "never laugh" in reply_note("te-IN")


@pytest.mark.parametrize(
    "said",
    [
        "Are you an AI?",
        "is this a recording?",
        "am I talking to a robot? are you a robot",
        "ఎవరు మీరు? AI నా?",
        "మీరు రోబోనా?",
        "क्या आप रोबोट हैं?",
        "meeru AI aa?",
    ],
)
def test_a_caller_who_asks_gets_an_honest_answer(said: str) -> None:
    assert "say honestly" in reply_note("te-IN", "", said)


@pytest.mark.parametrize(
    "said",
    [
        "నేను వెబ్సైట్లో AI ఆటోమేషన్ కోసం చూస్తున్నాను",
        "I want an AI course",
        "నేను రేపు కడతాను",
        "robot project cost?",
    ],
)
def test_the_word_ai_alone_changes_nothing(said: str) -> None:
    assert reply_note("te-IN", "", said) == reply_note("te-IN")
