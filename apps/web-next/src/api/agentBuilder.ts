import type { Agent, AgentConfig, LanguageCode } from "./agents";
import type { DayHours } from "./calendar";
import { apiRequest } from "./client";

export type BuildMode = "bulk" | "instant" | "inbound";
export type UiLanguage = "en" | "te" | "hi";

export interface Brief {
  brief: string;
  language: LanguageCode;
  natural_spoken: boolean;
  mode: BuildMode;
  ui_language: UiLanguage;
}

export interface BuilderQuestions {
  agent_name: string;
  role: string;
  business_placeholder: string;
  next_step_options: string[];
  collect_options: string[];
  objection: string;
  objection_options: string[];
  never_say_options: string[];
}

export interface BuildAnswers {
  business: string;
  next_step: string;
  collect: string[];
  collect_more: string;
  objection: string;
  objection_response: string;
  never_say: string[];
  never_say_more: string;
}

export interface Proposal {
  name: string | null;
  config: Partial<AgentConfig>;
  changed: string[];
  before: Record<string, unknown>;
  base_revision: number;
}

export interface AssistReply {
  reply: string;
  proposal: Proposal | null;
}

export const getBuilderQuestions = (body: Brief, signal?: AbortSignal) =>
  apiRequest<BuilderQuestions>("POST", "/api/v1/agent-builder/questions", { body, signal });

export const buildAgent = (body: Brief & { answers: BuildAnswers }) =>
  apiRequest<{ agent: Agent; model: string; calendar_hours?: DayHours[] | null }>("POST", "/api/v1/agent-builder/build", { body });

export const askAssistant = (
  agentId: string,
  body: { message: string; history: { role: "user" | "assistant"; content: string }[]; ui_language: UiLanguage },
) => apiRequest<AssistReply>("POST", `/api/v1/agents/${agentId}/assistant`, { body });
