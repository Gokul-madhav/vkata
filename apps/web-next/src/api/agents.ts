import { apiRequest } from "./client";
import type { Page } from "./orgs";

export type LanguageCode =
  | "en-IN" | "hi-IN" | "te-IN" | "ta-IN" | "kn-IN" | "ml-IN"
  | "bn-IN" | "mr-IN" | "gu-IN" | "pa-IN" | "od-IN";

export interface ProviderChoice {
  provider: string;
  model: string;
}

export interface Objection {
  objection: string;
  response: string;
}

export interface CallStep {
  label: string;
  instructions: string;
  move_on_when: string;
}

export type CaptureKind = "text" | "number" | "yes_no" | "choice" | "date";

export interface CaptureField {
  key: string;
  label: string;
  hint: string;
  kind: CaptureKind;
  choices: string[];
  required: boolean;
}

export type AmbientSound =
  | "none"
  | "office"
  | "call_centre"
  | "cafe"
  | "quiet_room"
  | "retail"
  | "traffic"
  | "nature";

export interface AgentConfig {
  description: string;
  personality: string;
  communication_style: string;
  primary_objective: string;
  system_instructions: string;
  languages: LanguageCode[];
  voices: Partial<Record<LanguageCode, string>>;
  speaking_speed: number;
  audio_format: "mulaw_8k" | "l16_16k";
  ambient_sound: AmbientSound;
  ambient_volume: number;
  greeting: string;
  /** Said instead of `greeting` when someone calls the agent's number. Empty = a short default. */
  inbound_greeting?: string;
  conversation_rules: string[];
  business_info: string;
  objection_handling: Objection[];
  closing_instructions: string;
  call_flow: CallStep[];
  capture_fields: CaptureField[];
  end_call_conditions: string[];
  handoff: { enabled: boolean; rules: string; transfer_number: string | null };
  max_call_duration_s: number;
  silence_timeout_s: number;
  silence_reprompts: number;
  ai_disclosure_line: string;
  recording_disclosure_line: string;
  providers: { stt: ProviderChoice; llm: ProviderChoice; tts: ProviderChoice };
}

export interface VersionSummary {
  id: string;
  version_no: number;
  name: string;
  languages: string[];
  llm_model: string;
  prompt_template_version: string;
  note: string | null;
  published_at: string;
  published_by: string | null;
}

export interface AgentVersion extends VersionSummary {
  agent_id: string;
  config: AgentConfig;
  system_prompt: string;
}

export interface AgentSummary {
  id: string;
  name: string;
  description: string;
  languages: LanguageCode[];
  status: "draft" | "published";
  has_unpublished_changes: boolean;
  current_version_no: number | null;
  created_at: string;
  updated_at: string;
}

export interface Agent extends AgentSummary {
  config: AgentConfig;
  draft_revision: number;
  current_version: VersionSummary | null;
  publish_problems: string[];
  /** The agent says other opening hours than the booking calendar. Times "10:00-20:00", "" = closed. */
  hours_differ?: { days: number[]; agent: string; calendar: string }[];
}

export interface CatalogModel {
  provider: string;
  model: string;
  label: string;
}

export type VoiceCategory = "conversation" | "service" | "calling" | "narration" | "media";

export interface VoiceDetail {
  name: string;
  style: string;
  /** From the voice's name: Sarvam does not publish it. */
  gender: "female" | "male";
  /** The tab the voice shows under in the voice picker. */
  category: VoiceCategory;
  /** The languages it is recommended for: shown first when the agent speaks one of them. */
  recommended_for: LanguageCode[];
  /** The language Sarvam made the voice for (may be one agents don't speak, e.g. mr-IN). */
  native: string;
  /** The languages it was made for (Hinglish voices: Hindi and English). It may be used for any. */
  made_for: string[];
}

export interface Catalog {
  languages: { code: LanguageCode; label: string }[];
  audio_formats: { code: AgentConfig["audio_format"]; label: string }[];
  ambient_sounds?: { code: AmbientSound; label: string }[];
  stt: CatalogModel[];
  llm: CatalogModel[];
  tts: CatalogModel[];
  voices: Record<string, Partial<Record<LanguageCode, string[]>>>;
  /** tts model -> voice id -> who the voice is and which languages it speaks. */
  voice_details?: Record<string, Record<string, VoiceDetail>>;
  test_chat_providers: string[];
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface RetrievedChunk {
  chunk_id: string;
  document_id: string;
  document_title: string;
  seq: number;
  content: string;
  score: number;
  used: boolean;
}

export interface TestChatResponse {
  reply: string;
  stop_reason: string | null;
  model: string;
  prompt_template_version: string;
  version_no: number | null;
  retrieved: RetrievedChunk[];
  retrieval_error: string | null;
  usage: { input_tokens: number; output_tokens: number; cache_read_tokens: number };
  /** Credits this reply used. */
  credits?: number;
  latency_ms: number;
}

export type DocStatus = "uploaded" | "processing" | "ready" | "failed";

export interface KnowledgeDoc {
  id: string;
  agent_id: string;
  kind: "file" | "faq";
  title: string;
  filename: string | null;
  mime: string | null;
  size_bytes: number | null;
  faq_question: string | null;
  faq_answer: string | null;
  status: DocStatus;
  error: string | null;
  chunk_count: number;
  processed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface SearchHit {
  chunk_id: string;
  document_id: string;
  document_title: string;
  seq: number;
  content: string;
  score: number;
}

const A = "/api/v1/agents";

export const getCatalog = () => apiRequest<Catalog>("GET", `${A}/catalog`);
export const listAgents = () => apiRequest<Page<AgentSummary>>("GET", `${A}?limit=200`);
export const getAgent = (id: string) => apiRequest<Agent>("GET", `${A}/${id}`);
export const createAgent = (name: string, config: Partial<AgentConfig>) =>
  apiRequest<Agent>("POST", A, { body: { name, config } });
export const updateAgent = (
  id: string,
  changes: { name?: string; config?: Partial<AgentConfig>; expected_revision?: number },
) => apiRequest<Agent>("PATCH", `${A}/${id}`, { body: changes });
export const deleteAgent = (id: string) => apiRequest<undefined>("DELETE", `${A}/${id}`);
export const publishAgent = (id: string, note: string) =>
  apiRequest<AgentVersion>("POST", `${A}/${id}/publish`, { body: { note: note || null } });
export const getPromptPreview = (id: string) =>
  apiRequest<{ system_prompt: string; prompt_template_version: string }>("GET", `${A}/${id}/prompt`);
export const listVersions = (id: string) => apiRequest<Page<VersionSummary>>("GET", `${A}/${id}/versions`);
export const getVersion = (id: string, versionId: string) =>
  apiRequest<AgentVersion>("GET", `${A}/${id}/versions/${versionId}`);
export const restoreVersion = (id: string, versionId: string) =>
  apiRequest<Agent>("POST", `${A}/${id}/versions/${versionId}/restore`);
export const testChat = (id: string, messages: ChatMessage[], versionId: string | null) =>
  apiRequest<TestChatResponse>("POST", `${A}/${id}/test/chat`, { body: { messages, version_id: versionId } });

const K = (agentId: string) => `${A}/${agentId}/knowledge`;
export const listKnowledge = (agentId: string) => apiRequest<Page<KnowledgeDoc>>("GET", `${K(agentId)}?limit=200`);
export const uploadKnowledge = (agentId: string, file: File) => {
  const form = new FormData();
  form.append("file", file);
  return apiRequest<KnowledgeDoc>("POST", `${K(agentId)}/uploads`, { body: form });
};
export const createFaq = (agentId: string, question: string, answer: string) =>
  apiRequest<KnowledgeDoc>("POST", `${K(agentId)}/faqs`, { body: { question, answer } });
export const reprocessKnowledge = (agentId: string, docId: string) =>
  apiRequest<KnowledgeDoc>("POST", `${K(agentId)}/${docId}/reprocess`);
export const deleteKnowledge = (agentId: string, docId: string) =>
  apiRequest<undefined>("DELETE", `${K(agentId)}/${docId}`);
export const searchKnowledge = (agentId: string, query: string) =>
  apiRequest<{ items: SearchHit[] }>("POST", `${K(agentId)}/search`, { body: { query, k: 5 } });

export const LANGUAGE_LABELS: Record<LanguageCode, string> = {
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
};

export interface VoiceTestSession {
  ws_url: string;
  ticket: string;
  expires_in_s: number;
}
/** A single-use ticket for a browser voice test (Phase 6). */
export const startVoiceTest = (id: string, versionId: string | null) =>
  apiRequest<VoiceTestSession>("POST", `${A}/${id}/test/voice-session`, { body: { version_id: versionId } });
