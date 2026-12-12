import { useEffect, useState, useSyncExternalStore } from "react";

/** Short preview recordings served by the web app (see each folder's README). */
export const voiceSampleUrl = (id: string) => `/voice-samples/${id}.mp3`;
export const ambientSampleUrl = (code: string) => `/ambient-samples/${code}.mp3`;

const checks = new Map<string, Promise<boolean>>();
/** A missing file is served as the app page (SPA fallback), so check the type, not the status. */
function hasAudio(url: string): Promise<boolean> {
  let check = checks.get(url);
  if (!check) {
    check = fetch(url, { method: "HEAD" })
      .then((r) => r.ok && (r.headers.get("content-type") ?? "").startsWith("audio/"))
      .catch(() => false);
    checks.set(url, check);
  }
  return check;
}

/** One preview plays at a time across the whole page. */
const player = {
  audio: null as HTMLAudioElement | null,
  url: "",
  listeners: new Set<() => void>(),
};
const notify = () => player.listeners.forEach((l) => l());
const subscribe = (l: () => void) => {
  player.listeners.add(l);
  return () => player.listeners.delete(l);
};
const playingUrl = () =>
  player.audio && !player.audio.paused && !player.audio.ended ? player.url : "";

export function playOrStop(url: string) {
  const same = playingUrl() === url;
  player.audio?.pause();
  if (same) return;
  const a = new Audio(url);
  a.onplay = notify;
  a.onpause = notify;
  a.onended = notify;
  player.audio = a;
  player.url = url;
  void a.play();
}

export const stopPreview = () => player.audio?.pause();

/** Whether the file exists (null while checking) and whether it is playing now. */
export function usePreview(url: string): { available: boolean | null; playing: boolean } {
  const [available, setAvailable] = useState<{ url: string; ok: boolean } | null>(null);
  useEffect(() => {
    let live = true;
    void hasAudio(url).then((ok) => live && setAvailable({ url, ok }));
    return () => {
      live = false;
    };
  }, [url]);
  const playing = useSyncExternalStore(subscribe, playingUrl) === url;
  return { available: available?.url === url ? available.ok : null, playing };
}
