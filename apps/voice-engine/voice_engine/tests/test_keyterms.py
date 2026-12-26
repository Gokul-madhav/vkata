"""Key terms that help speech-to-text hear place and project names."""

from __future__ import annotations

from voice_engine.conversation.keyterms import MAX_TERMS, WHO_IS_CALLING, stt_keyterms

INFO = (
    "Real estate projects in Kokapet, Gachibowli, Kukatpally, KPHB, Nagole and Ameerpet.\n"
    "Projects are very near to the metro.\n"
    "Flats available: 1 BHK, 2 BHK, 3 BHK and 4 BHK.\n"
    "Common questions:\n"
    "Q: Which locations do you have? A: Kokapet and Ameerpet."
)


def test_names_in_the_business_info_become_key_terms() -> None:
    terms = stt_keyterms({"business_info": INFO})
    for name in ("Kokapet", "Gachibowli", "Kukatpally", "KPHB", "Nagole", "Ameerpet", "BHK"):
        assert name in terms
    # sentence-start words are grammar, not names
    for word in ("Real", "Projects", "Flats", "Common", "Q", "Which", "A"):
        assert word not in terms
    assert terms.count("Kokapet") == 1


def test_capture_choices_come_first_and_the_list_is_bounded() -> None:
    cfg = {
        "capture_fields": [{"choices": ["Ameerpet", "  Nagole  "]}, {"choices": None}, "bad"],
        "business_info": "We build in " + ", ".join(f"Place{i}" for i in range(80)),
    }
    terms = stt_keyterms(cfg)
    assert terms[len(WHO_IS_CALLING) :][:2] == ["Ameerpet", "Nagole"]
    assert len(terms) == MAX_TERMS
    assert stt_keyterms({}) == list(WHO_IS_CALLING)
