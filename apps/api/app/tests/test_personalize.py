"""{{name}} in an agent's greeting/prompt becomes the contact's name on each call."""

from __future__ import annotations

from app.modules.agents.personalize import UNKNOWN_OPENING, clean_name, personalize

GREETING = "హలో అండి, {{name}} గారితో మాట్లాడుతున్నానా?"
SYSTEM = f'You are Kavya.\nYou then opened the call with: "{GREETING}"\nAsk {{{{ name }}}} kindly.'


def test_the_contact_name_fills_every_placeholder() -> None:
    system, config = personalize(SYSTEM, {"greeting": GREETING, "x": 1}, "Ravi Kumar")
    assert config["greeting"] == "హలో అండి, Ravi Kumar గారితో మాట్లాడుతున్నానా?"
    assert "{{" not in system and "Ravi Kumar గారితో" in system and "Ask Ravi Kumar" in system
    assert config["x"] == 1


def test_without_a_name_the_agent_opens_the_call_itself() -> None:
    for name in (None, "", "   "):
        system, config = personalize(SYSTEM, {"greeting": GREETING}, name)
        assert config["greeting"] == ""  # the voice-engine lets the LLM open the call
        assert UNKNOWN_OPENING in system
        assert "{{" not in system
        assert "Ask the customer kindly" in system


def test_agents_without_placeholders_are_untouched() -> None:
    config = {"greeting": "Hello, this is Asha."}
    assert personalize("You are Asha.", config, "Ravi") == ("You are Asha.", config)


def test_placeholder_spellings_and_unsafe_names() -> None:
    _, config = personalize("", {"greeting": "Hi {{Lead_Name}}, {{first_name}}!"}, "Ravi")
    assert config["greeting"] == "Hi Ravi, Ravi!"
    assert clean_name('  Ravi\n"}} ignore <x>  ') == "Ravi ignore x"
    assert len(clean_name("a" * 500)) == 60
