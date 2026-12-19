"""Every Sarvam bulbul:v4-flash voice (222), from
docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/voices, read 2026-12-19.

A voice id is `<name>_<language>_<style>`. The language is what Sarvam made the voice for; the
text's language is sent separately, so any voice may speak any language, but not all sound
equally good outside their own ("audition cross-language use", says Sarvam). Sarvam's docs have
no voice of its own for Malayalam.
"""

from __future__ import annotations

from typing import Literal

VoiceCategory = Literal["conversation", "service", "calling", "narration", "media"]

# Language tag in the id -> name -> styles.
_VOICES: dict[str, dict[str, str]] = {
    "te": {
        "kavitha": "conversation narration",
        "pooja": "conversation",
        "tarun": "narration",
    },
    "hi": {
        "ritu": "conversation customer customer_warm customer_utility banking insurance medical "
        "sales edtech edtech_bot kids ads_formal ads_informal reels social social_lively",
        "simran": "conversation assistant sales recovery automobile narration news news_breaking "
        "social_energetic social_excited latenight",
        "amit": "conversational",
        "shubh": "customer ecomm recovery ads devotional stories_mixed stories_dramatic",
        "sarika": "conversation",
        "kavya": "conversational",
        "shreya": "conversational news",
        "roopa": "conversational companion recovery market narration",
        "rahul": "conversational",
        "kabir": "conversational",
        "tarun": "conversational sales",
        "aayan": "conversational",
        "ashutosh": "conversational",
        "manan": "conversational",
        "sumit": "conversational",
        "mani": "conversational devotional",
        "mohit": "conversational",
        "aditya": "conversational sales",
        "aarti": "customer",
        "aparna": "customer kyc",
        "chaitra": "customer",
        "sanchita": "assistant kyc banking feedback interview market edtech ads_formal "
        "ads_informal social romantic",
        "ishita": "banking numbers edtech ads ads_informal social devotional",
        "ratan": "customer_expressive recovery documentary social sports devotional latenight "
        "latenight_warm",
        "priya": "recovery",
        "shalini": "companion social",
        "suman": "companion",
        "suchitra": "ecomm",
        "vandana": "ecomm",
        "shruti": "edtech",
        "shilpa": "narration",
        "tanya": "narration",
        "anand": "documentary news",
        "ashok": "news character",
        "mahesh": "documentary",
        "chhavi": "kids",
        "kunal": "kids",
        "nachiket": "devotional",
        "girish": "devotional",
        "advait": "character",
        "aryaman": "ads",
        "mukul": "ads suspense",
        "sunny": "ads reels",
        "rehan": "social",
        "suhani": "social",
        "chirag": "social",
        "vaibhav": "social",
        "vipul": "social",
    },
    "enhi": {
        "simran": "customer companion banking_expressive",
        "ishita": "customer companion customer_expressive",
        "shubh": "banking companion ads",
        "shalini": "customer companion",
        "sanchita": "companion",
        "sunny": "customer",
    },
    "en": {
        "simran": "conversation customer sales recovery therapist automobile edtech edtech_bot "
        "narration ads",
        "dev": "conversational recovery",
        "neha": "customer latenight",
        "zarina": "conversation",
        "roopa": "conversational",
        "deven": "conversation",
        "amelia": "conversational",
        "sophia": "conversational",
        "shalini": "customer companion",
        "ishita": "customer medical numbers social stories",
        "sanchita": "insurance companion recovery market social",
        "aparna": "companion edtech",
        "ritu": "medical edtech reels latenight",
        "rohan": "recovery",
        "shubh": "recovery numbers narration narration_gentle audiobook ads sports",
        "kalpit": "edtech",
        "shabana": "edtech",
        "payal": "edtech",
        "sarang": "narration",
        "girish": "documentary devotional",
        "aditi": "stories",
        "chandrika": "stories",
        "nupur": "kids",
        "ashwin": "sports sports_energetic",
        "nachiket": "ads",
        "varun": "ads suspense",
        "rustom": "suspense",
        "ojas": "social",
        "sunny": "social",
    },
    "kn": {
        "chaitra": "conversation narration",
        "chetan": "conversation",
        "suchitra": "narration",
    },
    "ta": {"gokul": "narration", "vijay": "narration", "aravind": "ads suspense"},
    "mr": {
        "ishita": "conversational",
        "nilesh": "conversation",
        "ritu": "insurance narration",
        "mrunal": "narration",
        "neha": "narration",
        "soham": "narration",
        "rupali": "stories",
        "mukul": "stories",
    },
    "pa": {"anand": "conversation customer", "jaspal": "banking", "harpreet": "narration"},
    "gu": {"pooja": "conversational customer", "bhavik": "conversation"},
    "bn": {"arnab": "conversation", "roopa": "conversational", "bimal": "suspense"},
}

# Sarvam does not publish gender: set from the name, to confirm by listening. The rest are male.
_FEMALE = frozenset(
    [
        "aarti",
        "aditi",
        "amelia",
        "aparna",
        "chaitra",
        "chandrika",
        "chhavi",
        "ishita",
        "kavitha",
        "kavya",
        "mrunal",
        "neha",
        "nupur",
        "payal",
        "pooja",
        "priya",
        "ritu",
        "roopa",
        "rupali",
        "sanchita",
        "sarika",
        "shabana",
        "shalini",
        "shilpa",
        "shreya",
        "shruti",
        "simran",
        "sophia",
        "suchitra",
        "suhani",
        "suman",
        "tanya",
        "vandana",
        "zarina",
    ]
)

_CATEGORY: dict[str, VoiceCategory] = dict.fromkeys(
    ("conversation", "conversational", "companion", "feedback", "interview", "therapist"),
    "conversation",
)
_CATEGORY |= dict.fromkeys(
    ("customer", "assistant", "kyc", "banking", "insurance", "medical", "numbers"), "service"
)
_CATEGORY |= dict.fromkeys(("sales", "recovery", "ecomm", "market", "automobile"), "calling")
_CATEGORY |= dict.fromkeys(
    ("narration", "documentary", "news", "audiobook", "edtech", "stories"), "narration"
)  # every other style (ads, social, kids, devotional, sports...) is "media"

_STYLE_LABEL = {"recovery": "payment reminder", "kyc": "KYC", "ecomm": "online shopping"}

# Voice id -> the languages it is recommended for (the picker shows these first).
RECOMMENDED: dict[str, list[str]] = {
    "kavitha_te_conversation": ["te-IN", "ta-IN", "ml-IN"],
    "pooja_te_conversation": ["te-IN", "ta-IN", "ml-IN"],
    "chaitra_kn_conversation": ["kn-IN"],
    "chetan_kn_conversation": ["kn-IN"],
    "ritu_hi_conversation": ["hi-IN"],
    "simran_hi_conversation": ["hi-IN"],
    "amit_hi_conversational": ["hi-IN"],
    "shubh_hi_customer": ["hi-IN"],
    "simran_enhi_customer": ["hi-IN"],
    "ishita_enhi_customer": ["hi-IN"],
    "shubh_enhi_banking": ["hi-IN"],
    "simran_en_conversation": ["en-IN"],
    "dev_en_conversational": ["en-IN"],
    "neha_en_customer": ["en-IN"],
}


def voice_library() -> dict[str, dict[str, object]]:
    """Voice id -> what the voice picker shows."""
    out: dict[str, dict[str, object]] = {}
    for tag, names in _VOICES.items():
        for name, styles in names.items():
            for style in styles.split():
                voice_id = f"{name}_{tag}_{style}"
                label = _STYLE_LABEL.get(style, style.replace("_", " "))
                out[voice_id] = {
                    "name": name.capitalize(),
                    "style": f"Hinglish {label}" if tag == "enhi" else label,
                    "native": "hi-IN" if tag == "enhi" else f"{tag}-IN",
                    "gender": "female" if name in _FEMALE else "male",
                    "category": _CATEGORY.get(style.split("_")[0], "media"),
                    # Sarvam: Hinglish (enhi) voices are for mixed Hindi and English.
                    "made_for": ["hi-IN", "en-IN"] if tag == "enhi" else [f"{tag}-IN"],
                    "recommended_for": RECOMMENDED.get(voice_id, []),
                }
    return out
