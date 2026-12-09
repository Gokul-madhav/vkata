import { useEffect, useState } from "react";

import { getLiveTicket, type LiveSnapshot } from "../api/campaigns";
import { API_BASE_URL } from "../api/client";

export type LiveState = "connecting" | "live" | "reconnecting" | "closed";

/** Subscribes to a campaign's live snapshots. Each (re)connect gets a fresh single-use
 *  ticket; on a drop it retries with backoff (2 s, 4 s ... 30 s). */
export function useCampaignLive(campaignId: string, enabled: boolean) {
  const [snapshot, setSnapshot] = useState<LiveSnapshot | null>(null);
  const [state, setState] = useState<LiveState>("connecting");

  useEffect(() => {
    if (!enabled || typeof WebSocket === "undefined") return;
    let ws: WebSocket | null = null;
    let stopped = false;
    let attempt = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const connect = async () => {
      try {
        const t = await getLiveTicket(campaignId);
        if (stopped) return;
        const base = API_BASE_URL.replace(/^http/, "ws");
        ws = new WebSocket(`${base}${t.ws_path}?ticket=${encodeURIComponent(t.ticket)}`);
        ws.onopen = () => {
          attempt = 0;
          setState("live");
        };
        ws.onmessage = (e: MessageEvent<string>) => {
          const data = JSON.parse(e.data) as LiveSnapshot;
          if (data.type === "snapshot") setSnapshot(data);
        };
        ws.onclose = (e) => {
          if (stopped || e.code === 4403) {
            setState("closed");
            return;
          }
          retry();
        };
      } catch {
        retry();
      }
    };
    const retry = () => {
      if (stopped) return;
      setState("reconnecting");
      attempt += 1;
      timer = setTimeout(() => void connect(), Math.min(30000, 1000 * 2 ** attempt));
    };
    void connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      ws?.close();
    };
  }, [campaignId, enabled]);

  return { snapshot, state: enabled && typeof WebSocket !== "undefined" ? state : ("closed" as LiveState) };
}
