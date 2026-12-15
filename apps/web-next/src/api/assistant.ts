import { apiRequest } from "./client";

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface ChatAction {
  type: "navigate" | "confirm";
  label: string;
  to: string | null;
  action: "publish_agent" | "take_leads_on" | "take_leads_off" | "pause_campaign" | "resume_campaign" | null;
  id: string | null;
}

export interface ChatReply {
  reply: string;
  actions: ChatAction[];
}

export const askAssistant = (messages: ChatTurn[], page: string) =>
  apiRequest<ChatReply>("POST", "/api/v1/assistant/chat", { body: { messages, page } });
