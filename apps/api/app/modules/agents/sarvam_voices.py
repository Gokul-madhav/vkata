"""Every Sarvam bulbul:v4-flash voice (261), from
docs.sarvam.ai/api-reference/text-to-speech/convert, read 2026-12-24.

A voice id is `<name>_<language>_<style>`. The language is what Sarvam made the voice for; the
text's language is sent separately, so any voice may speak any language, but not all sound
equally good outside their own ("audition cross-language use", says Sarvam). Odia voices carry
the tag "or", while the language itself is sent as "od-IN".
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
        "bindu": "customer",
        "srinath": "customer",
        "sravani": "companion",
        "charan": "companion",
        "lavanya": "narration",
        "mounika": "narration",
        "raviteja": "narration",
        "venkat": "narration",
        "chiranjeevi": "stories",
        "harika": "stories_dramatic",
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
        "darshan": "customer",
        "sahana": "customer",
        "spoorthi": "customer",
        "manjunath": "ivr",
        "yashas": "sales",
        "hamsa": "narration",
        "prajwal": "narration",
    },
    "ta": {
        "nila": "customer",
        "thenmozhi": "customer",
        "arun": "customer",
        "ilango": "customer",
        "gokul": "narration",
        "vijay": "narration",
        "meenakshi": "narration",
        "senthil": "documentary",
        "aravind": "ads suspense",
    },
    "ml": {
        "nimisha": "companion",
        "anagha": "companion",
        "midhun": "companion",
        "sreejith": "customer",
    },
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
    "or": {
        "ipsita": "customer",
        "snigdha": "customer",
        "subhashree": "customer",
        "ashis": "customer",
        "manas": "customer",
        "rashmita": "companion",
        "niranjan": "companion",
        "jyotirmayee": "edtech",
        "debasish": "narration",
        "prasanta": "documentary",
        "barsha": "stories",
        "soumya": "stories",
    },
}

# Sarvam does not publish gender: set from the name, to confirm by listening. The rest are male.
_FEMALE = frozenset(
    [
        "aarti",
        "aditi",
        "amelia",
        "anagha",
        "aparna",
        "barsha",
        "bindu",
        "chaitra",
        "chandrika",
        "chhavi",
        "hamsa",
        "harika",
        "ipsita",
        "ishita",
        "jyotirmayee",
        "kavitha",
        "kavya",
        "lavanya",
        "meenakshi",
        "mounika",
        "mrunal",
        "neha",
        "nila",
        "nimisha",
        "nupur",
        "payal",
        "pooja",
        "priya",
        "rashmita",
        "ritu",
        "roopa",
        "rupali",
        "sahana",
        "sanchita",
        "sarika",
        "shabana",
        "shalini",
        "shilpa",
        "shreya",
        "shruti",
        "simran",
        "snigdha",
        "sophia",
        "soumya",
        "spoorthi",
        "sravani",
        "subhashree",
        "suchitra",
        "suhani",
        "suman",
        "tanya",
        "thenmozhi",
        "vandana",
        "zarina",
    ]
)

_CATEGORY: dict[str, VoiceCategory] = dict.fromkeys(
    ("conversation", "conversational", "companion", "feedback", "interview", "therapist"),
    "conversation",
)
_CATEGORY |= dict.fromkeys(
    ("customer", "assistant", "kyc", "banking", "insurance", "medical", "numbers", "ivr"), "service"
)
_CATEGORY |= dict.fromkeys(("sales", "recovery", "ecomm", "market", "automobile"), "calling")
_CATEGORY |= dict.fromkeys(
    ("narration", "documentary", "news", "audiobook", "edtech", "stories"), "narration"
)  # every other style (ads, social, kids, devotional, sports...) is "media"

_STYLE_LABEL = {
    "recovery": "payment reminder",
    "kyc": "KYC",
    "ivr": "phone menu",
    "ecomm": "online shopping",
}

# Voice id -> the languages it is recommended for (the picker shows these first).
RECOMMENDED: dict[str, list[str]] = {
    "bindu_te_customer": ["te-IN"],  # lower and livelier on the phone (measured 2026-12-29)
    "kavitha_te_conversation": ["te-IN"],
    "pooja_te_conversation": ["te-IN"],
    "nila_ta_customer": ["ta-IN"],
    "thenmozhi_ta_customer": ["ta-IN"],
    "arun_ta_customer": ["ta-IN"],
    "nimisha_ml_companion": ["ml-IN"],
    "anagha_ml_companion": ["ml-IN"],
    "sreejith_ml_customer": ["ml-IN"],
    "roopa_bn_conversational": ["bn-IN"],
    "arnab_bn_conversation": ["bn-IN"],
    "ishita_mr_conversational": ["mr-IN"],
    "nilesh_mr_conversation": ["mr-IN"],
    "pooja_gu_conversational": ["gu-IN"],
    "bhavik_gu_conversation": ["gu-IN"],
    "anand_pa_conversation": ["pa-IN"],
    "anand_pa_customer": ["pa-IN"],
    "ipsita_or_customer": ["od-IN"],
    "snigdha_or_customer": ["od-IN"],
    "ashis_or_customer": ["od-IN"],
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


# The tag in a voice id -> our language code, where it is not simply "<tag>-IN".
_TAG_LANGUAGE = {"enhi": "hi-IN", "or": "od-IN"}


def voice_library() -> dict[str, dict[str, object]]:
    """Voice id -> what the voice picker shows."""
    out: dict[str, dict[str, object]] = {}
    for tag, names in _VOICES.items():
        language = _TAG_LANGUAGE.get(tag, f"{tag}-IN")
        for name, styles in names.items():
            for style in styles.split():
                voice_id = f"{name}_{tag}_{style}"
                label = _STYLE_LABEL.get(style, style.replace("_", " "))
                out[voice_id] = {
                    "name": name.capitalize(),
                    "style": f"Hinglish {label}" if tag == "enhi" else label,
                    "native": language,
                    "gender": "female" if name in _FEMALE else "male",
                    "category": _CATEGORY.get(style.split("_")[0], "media"),
                    # Sarvam: Hinglish (enhi) voices are for mixed Hindi and English.
                    "made_for": ["hi-IN", "en-IN"] if tag == "enhi" else [language],
                    "recommended_for": RECOMMENDED.get(voice_id, []),
                }
    return out
