import { useSearchParams } from "react-router";

import type { CallFilters } from "../api/calls";

export const FILTER_KEYS = [
  "date_from",
  "date_to",
  "campaign_id",
  "agent_id",
  "status",
  "outcome",
  "intent",
  "sentiment",
] as const;

/** The call filters live in the URL (?date_from=...), so a filtered view can be shared. */
export function useCallFilters(): [CallFilters, (key: string, value: string) => void, () => void] {
  const [params, setParams] = useSearchParams();
  const filters: CallFilters = {};
  for (const k of FILTER_KEYS) {
    const v = params.get(k);
    if (v) filters[k] = v;
  }
  const set = (key: string, value: string) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value) next.set(key, value);
        else next.delete(key);
        next.delete("page");
        return next;
      },
      { replace: true },
    );
  const clear = () =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const k of FILTER_KEYS) next.delete(k);
        next.delete("page");
        return next;
      },
      { replace: true },
    );
  return [filters, set, clear];
}

