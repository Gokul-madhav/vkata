import type { AgentConfig, Catalog } from "../api/agents";

/** What the wizard starts from. Mirrors the api's defaults; the disclosure lines and end-call
 *  conditions are suggestions the user edits, never hidden behaviour. */
export function newAgentConfig(catalog: Catalog): AgentConfig {
  const first = (options: Catalog["stt"], role: string) => {
    const option = options[0];
    if (!option) throw new Error(`The model catalog has no ${role} option`);
    return { provider: option.provider, model: option.model };
  };
  const stt = first(catalog.stt, "speech-to-text");
  const llm = first(catalog.llm, "conversation model");
  const tts = first(catalog.tts, "text-to-speech");
  return {
    description: "",
    personality: "",
    communication_style: "",
    primary_objective: "",
    system_instructions: "",
    languages: ["en-IN"],
    voices: { "en-IN": catalog.voices[tts.model]?.["en-IN"]?.[0] },
    speaking_speed: 1,
    audio_format: "mulaw_8k",
    ambient_sound: "none",
    ambient_volume: 0.3,
    greeting: "",
    inbound_greeting: "",
    conversation_rules: [],
    business_info: "",
    objection_handling: [],
    closing_instructions: "",
    call_flow: [],
    capture_fields: [],
    end_call_conditions: ["The caller asks not to be called again.", "The caller says they are not interested."],
    handoff: { enabled: false, rules: "", transfer_number: null },
    max_call_duration_s: 300,
    silence_timeout_s: 8,
    silence_reprompts: 1,
    ai_disclosure_line: "Hello, this is an AI assistant calling.",
    recording_disclosure_line: "This call may be recorded for quality and training.",
    providers: {
      stt,
      llm,
      tts,
    },
  };
}

/** Voices for languages that have none (the api does the same on save). */
export function withVoices(config: AgentConfig, catalog: Catalog): AgentConfig {
  const available = catalog.voices[config.providers.tts.model] ?? {};
  const voices: AgentConfig["voices"] = {};
  for (const lang of config.languages) voices[lang] = config.voices[lang] ?? available[lang]?.[0];
  return { ...config, voices };
}

/** A line that was added but left empty is not saved. */
export function withoutBlankLines(c: AgentConfig): AgentConfig {
  const filled = (x: string) => Boolean(x.trim());
  return {
    ...c,
    conversation_rules: c.conversation_rules.filter(filled),
    end_call_conditions: c.end_call_conditions.filter(filled),
    objection_handling: c.objection_handling.filter((o) => filled(o.objection) || filled(o.response)),
  };
}
