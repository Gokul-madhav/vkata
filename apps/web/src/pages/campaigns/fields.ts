import type { Campaign, CampaignFields } from "../../api/campaigns";

export const DEFAULT_FIELDS: CampaignFields = {
  name: "",
  description: "",
  agent_id: "",
  phone_number_id: null,
  call_category: "service",
  content_category: null,
  audience: { all: false, tags: [] },
  timezone: "Asia/Kolkata",
  window_start: "10:00",
  window_end: "19:00",
  weekdays: [0, 1, 2, 3, 4, 5],
  max_concurrent: 2,
  max_attempts: 2,
  retry_interval_min: 60,
  retry_on: ["no_answer", "busy"],
  priority: 0,
};

export function fieldsOf(c: Campaign): CampaignFields {
  return {
    name: c.name,
    description: c.description,
    agent_id: c.agent_id,
    phone_number_id: c.phone_number_id,
    call_category: c.call_category,
    content_category: c.content_category,
    audience: c.audience,
    timezone: c.timezone,
    window_start: c.window_start.slice(0, 5),
    window_end: c.window_end.slice(0, 5),
    weekdays: c.weekdays,
    max_concurrent: c.max_concurrent,
    max_attempts: c.max_attempts,
    retry_interval_min: c.retry_interval_min,
    retry_on: c.retry_on,
    priority: c.priority,
  };
}
