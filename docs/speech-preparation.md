# Speech preparation and natural conversation (voice-engine)

How the voice-engine makes the AI sound like a person on the phone: the conversation rules the
LLM gets, and the **speech preparation layer** that turns the LLM's written reply into text the
Sarvam voice reads correctly. Code: `apps/voice-engine/voice_engine/speech/` and
`conversation/tools.py`. Tests: `voice_engine/tests/test_speech.py`.

## 1. Where it sits

```
Caller ─► STT ─► LLM (Claude Haiku) ─► [VoiceLanguageSwitcher] ─► Sarvam TTS ─► Caller
                                                                     │
                                       text_transforms ──────────────┘
                                       SpeechPreparer.tts_transform:
                                         validate → clean → normalize → pronounce → format
```

- It is a Pipecat **TTS text transform** registered in `providers.build_tts`
  (`text_transforms=[("*", preparer.tts_transform)]`). No new pipeline step, service or call.
- Pipecat applies transforms **only to the text sent to the TTS**. The `TTSTextFrame`s it emits
  carry the LLM's original text, and the assistant aggregator builds the transcript and the LLM
  context from those. So:
  - **Sarvam hears** "five thousand rupees".
  - **The transcript, the browser test view and the LLM's memory keep** "₹5000".
- Pipecat aggregates LLM tokens into sentences before the TTS, so the transform runs once per
  sentence. Fixed lines (disclosures, greeting, reprompts) go through it too.
- Each call gets its own `SpeechPreparer`. For multilingual agents the session updates
  `preparer.language` whenever the voice switches language.
- If the transform ever raises, the original text is spoken and `speech_failures` is counted. A
  raising Pipecat transform would otherwise silence the turn.

## 2. Natural conversation rules (LLM)

The agent's own prompt (api `prompt.py`, stored per published version) already has "How to speak"
rules. At call time the voice-engine appends `CONVERSATION_GUIDE` (`conversation/tools.py`) when
`HUMAN_LIKE_RESPONSES_ENABLED` is on:

- friendly, professional phone voice with one consistent personality; not an IVR
- reply length follows the caller; no paragraphs; one question at a time
- short, varied acknowledgements; greet only once; don't repeat known information
- when interrupted, answer the caller; don't restart the earlier reply
- no filler sounds ("umm", "ahh", "hmm")
- reply in the caller's language if the agent speaks it, else the call language; never switch
  on its own; mirror Hindi-English / Telugu-English mixing (native script plus English letters)
- never invent caller, product, price or business facts

It is fixed text, so prompt caching still works. It reaches published versions without a
republish, and switching it off reverts every agent at once.

## 3. Steps of the speech preparation layer

| Step | What it does | Module |
|---|---|---|
| Validate | Non-text becomes `""`. Text over 5,000 characters is only cleaned, not rewritten (it is not a sentence) | `prepare.py` |
| Clean (TTS-safe) | Removes markdown (`**`, `*`, `#`, bullets, links → link text), emoji, control and zero-width-space characters, `[bracketed asides]`, repeated `!!`/`??`. Lines without an ending get a full stop. Keeps the zero-width joiners used inside Hindi and Telugu words | `prepare.py` |
| Protect | URLs, emails and identifiers (`TS09AB1234`, `ABCDE1234F`, `8-2-293/82`) become placeholders and come back unchanged at the end | `normalize.py` (`Protected`) |
| Normalize | Language-aware rules, see section 4 | `normalize.py`, `numbers_en.py` |
| Pronounce | Dictionary replacements, see section 5 | `pronunciation.py` |
| Format | A sentence longer than `SPEECH_MAX_SENTENCE_CHARS` (220) is split at **its own** comma or semicolon nearest the middle (`.`, or `।` for Hindi). No words or pauses are added | `prepare.py` |

Not done here: fixed pauses between sentences (that belongs to audio delivery), filler words,
translation or transliteration.

## 4. Normalization rules by language

The **script of each sentence** decides its rules: Devanagari means Hindi, Telugu script means
Telugu, English letters only means English. Digits and symbols alone (e.g. "₹5000.") take the
voice's current language.

| Written | English sentence | Hindi / Telugu sentence |
|---|---|---|
| `₹5000`, `Rs. 4,999/-`, `5000 rs`, `रु. 500`, `రూ. 500` | five thousand rupees (`₹1,50,000` → one lakh fifty thousand rupees; `₹99.50` → … and fifty paise; `₹45 lakh` → forty-five lakh rupees) | `5000 रुपये` / `5000 రూపాయలు` (digits kept) |
| `$20.50` | twenty dollars and fifty cents | unchanged |
| `12.5%` | twelve point five percent | `12.5 प्रतिशत` / `12.5 శాతం` |
| `10:30 AM`, `5 p.m.`, `14:00`, `9:05` | ten thirty AM, five PM, two PM, nine oh five | unchanged |
| `08/12/2026` (day first), `2026-12-08`, `15th Jan, 2027`, `March 5` | eighth December twenty twenty-six, … fifteenth January twenty twenty-seven, March fifth | unchanged |
| `98765 43210`, `+91…`, `040-23456789`, `1800 123 4567` | digit by digit in groups ("nine eight seven six five, four three two one zero"; "plus nine one, …") | digit by digit (`9 8 7 6 5, 4 3 2 1 0`) |
| `OTP 4321`, `PIN`, `code`, `ID`, `order`, `booking`, `account` + 3–6 digits; any 6+ digit run (pincodes) | digit by digit | digit by digit |
| `2nd`, `21st` | second, twenty-first | same (English word, as callers mix it) |
| `3 km`, `2 hrs`, `1200 sq ft` | three kilometres, two hours, one thousand two hundred square feet | unchanged |
| `2-3` | two to three | unchanged |
| plain numbers `25,000`, `2.5`, `in 1998` | twenty-five thousand, two point five, nineteen ninety-eight (year style only after in/since/by/from…) | unchanged |
| `Dr.`, `Mr.`, `Mrs.`, `No. 5`, `approx.`, `etc.`, `e.g.`, `i.e.`, `Pvt. Ltd.`, `Govt.`, `Rd.`, `Opp.` | Doctor, Mister, Missus, number 5, approximately, et cetera, for example, that is, Private Limited, Government, Road, Opposite | same |
| `&`, `#5` | and, number five | unchanged |

**Numbers in Hindi and Telugu (changed 2026-12-09):** left as digits, Sarvam reads them in the
voice's language ("ఒకటి రెండు"), which callers found unnatural: in India numbers are mostly said
in English inside Telugu or Hindi. So by default (`SPEECH_NUMBERS_IN_ENGLISH=true`) amounts, times,
dates, phone numbers and plain numbers become English words, and only the unit word stays native:
"₹25,000" -> "twenty-five thousand రూపాయలు", "10:30" -> "ten thirty", a
mobile number -> "nine eight seven six five, ...". A digit glued to a native suffix ("5వ", "3रा")
is a native word and is left for Sarvam. `SPEECH_NUMBERS_IN_ENGLISH=false` restores digits read
in the voice's language. Hindi and Telugu words are never changed.

**Numbers beside native words (changed 2026-12-23):** "three గంటలకు" sounded wrong on a real call.
A whole number up to 100 right before a native word is now left as digits, which Sarvam reads
natively: "3 గంటలకు" -> "మూడు గంటలకు", "10%" -> "పది శాతం". If the AI itself wrote "three గంటలకు",
it is turned back into "3". Forms Sarvam reads badly are spelt out in `speech/numbers_native.py`:
"3:30 గంటలకు" -> "మూడున్నర గంటలకు", "1.5 కోట్లు" -> "ఒకటిన్నర కోట్లు", "1 గంటకు" -> "ఒంటి గంటకు",
"4 మంది" -> "నలుగురు", "2-3 రోజులు" -> "2 నుంచి 3 రోజులు" (and the Hindi halves, "साढ़े तीन बजे").
Beside English words ("three BHK", "three PM") and above 100, numbers stay English.

## 5. Pronunciation dictionary

- **Format:** Sarvam's own pronunciation-dictionary JSON, so the same file can be uploaded to
  Sarvam later without conversion:

  ```json
  {"pronunciations": {"en-IN": {"GST": "G S T"}, "hi-IN": {}, "te-IN": {}}}
  ```

- **Layers (later wins per word):** built-in `speech/pronunciations.json` (common acronyms: EMI,
  GST, UPI, KYC, OTP, BHK, NRI, ATM, …), then the deployment file in
  `PRONUNCIATION_DICTIONARY_PATH`. `PronunciationDictionary.merge()` is the hook for per-org
  dictionaries later (see limitations).
- **Matching:** whole words only and case-sensitive ("EMI" matches; "EMIs", "REMIT" and "emi" do
  not). A word inside a longer Hindi or Telugu word is not matched. The reply language's block
  applies first, then the `en-IN` block, because Hindi and Telugu replies carry English words.
  URLs and emails are never rewritten.
- **Limits:** languages `en-IN`, `hi-IN`, `te-IN`; at most 1,000 entries per language locally
  (Sarvam allows 100 per block if uploaded); words up to 100 characters, spoken forms up to 200.
  A broken file is logged (`pronunciation dictionary not loaded`) and skipped: calls continue
  with the built-in dictionary.
- **Sarvam's server-side dictionary** (`dict_id` in the TTS config; works with bulbul:v3 and
  v4-flash on REST, HTTP stream and WebSocket; 10 dictionaries per account, 100 entries per
  language) is **not used yet**. Pipecat 1.17's `SarvamTTSService` does not send `dict_id` in its
  websocket config, and adding it means overriding a private method. The local dictionary does the
  same word-for-word replacement with no network call. Switching later is a file upload plus a
  small `SarvamTTSService` subclass.

## 6. Settings (environment)

| Key | Default | Meaning |
|---|---|---|
| `HUMAN_LIKE_RESPONSES_ENABLED` | `true` | Append the natural-conversation rules to the system prompt at call time |
| `SPEECH_PREPROCESSING_ENABLED` | `true` | Master switch of the layer. `false`: the TTS gets the LLM text exactly as before |
| `SPEECH_NORMALIZATION_ENABLED` | `true` | Numbers, money, dates, times, units, abbreviations (section 4) |
| `SPEECH_NUMBERS_IN_ENGLISH` | `true` | Hindi/Telugu speech says numbers in English words; `false` = Sarvam reads digits in the call's language |
| `PRONUNCIATION_DICTIONARY_ENABLED` | `true` | Apply the dictionary (section 5) |
| `PRONUNCIATION_DICTIONARY_PATH` | empty | Extra dictionary file on top of the built-in one |
| `SPEECH_MAX_SENTENCE_CHARS` | `220` | Split longer sentences at their own comma (`0` = never) |

Cleaning (markdown, emoji) always runs while the layer is on. Speaker, pace, model and language
settings of the TTS are unchanged.

## 7. Logs and measurements

No reply text is ever logged.

- **Per sentence (DEBUG `speech prepared`):** `original_chars`, `prepared_chars`, `language`,
  `transformations`, `prep_ms`, `text_type`.
- **Per TTS generation (DEBUG, `speech/observe.py`):** `tts generation started`, then
  `tts generation completed` with `tts_ms`.
- **Per call (INFO `session finished`):** `tts_generations`, `speech_pieces`, `speech_changed`,
  `speech_transformations`, `speech_failures`, `speech_prep_p50_ms`, `speech_prep_p95_ms`.
- **Measured (tools container, 4,000 sentences of mixed English/Hindi/Telugu):** p50 0.074 ms,
  p95 0.16 ms, max 0.64 ms per sentence. No LLM or network calls.

## 8. Testing

```
make test-py                                   # everything
docker compose --profile tools run --rm tools pytest apps/voice-engine/voice_engine/tests/test_speech.py -q
```

`test_speech.py` covers:

- English rules; Telugu, Hindi and mixed sentences (every native word kept, in order); digits
  kept exactly
- names, URLs and identifiers left unchanged; abbreviations; the pronunciation dictionary
- empty, invalid and very long input; long-sentence splitting; feature switches; a failing rule
  falling back to the original text; a p50/p95 budget
- **integration:** the real `SarvamTTSService` from `build_tts`, with its websocket mocked. Sarvam
  receives the prepared text, while the `TTSTextFrame`s (what the transcript is made from) keep the
  original. Without the layer, Sarvam gets the text unchanged.

## 9. Rollback

Each part can be switched off on its own. There is no data or schema change, so nothing needs
migrating back.

1. Set `SPEECH_PREPROCESSING_ENABLED=false` (and/or `HUMAN_LIKE_RESPONSES_ENABLED=false`) in the
   voice-engine environment.
2. Restart or redeploy the voice-engine. New calls pick it up; live calls keep their settings
   until they end.
3. For a narrower rollback, switch off only `SPEECH_NORMALIZATION_ENABLED` or
   `PRONUNCIATION_DICTIONARY_ENABLED`.

## 10. Known limitations

- **Hindi and Telugu dates, times and numbers** are left to Sarvam's preprocessing. That has not
  been checked by ear for every format (e.g. `08/12/2026` inside a Telugu sentence).
- **Numeric dates are read day first** (Indian convention). `12/08` is 12 August.
- **Six or more digits without commas are read digit by digit** (pincodes, IDs). An amount written
  `150000` without a ₹ sign or commas would be read as digits.
- **The built-in dictionary has no Hindi or Telugu entries yet.** Entries need native-speaker
  listening tests before being added.
- **Per-organization or per-agent dictionaries** need a config field. The api's `AgentConfig`
  forbids unknown fields, so that is an api schema and UI change. The voice-engine side
  (`merge`) is ready.
- **The text console (api `test-chat`) does not get `CONVERSATION_GUIDE`.** It is voice-only, like
  the tool guide.
