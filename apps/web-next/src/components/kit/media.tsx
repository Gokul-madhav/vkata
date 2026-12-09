import { Download, Pause, Play } from "lucide-react";
import { useEffect, useImperativeHandle, useRef, useState, type Ref } from "react";
import { useTranslation } from "react-i18next";

import { cn } from "./cn";

export function clock(ms: number): string {
  const t = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`;
}

export interface AudioHandle {
  /** Jump to `ms` and play. */
  seek: (ms: number) => void;
}

const SPEEDS = [0.75, 1, 1.25, 1.5, 2];
const BARS = 72;

/** Peaks of the recording for the waveform. Needs the file to be readable by fetch (CORS);
 * when it is not, the player still works with a plain progress bar. */
function useWaveform(src: string): number[] | null {
  const [peaks, setPeaks] = useState<number[] | null>(null);
  useEffect(() => {
    const Ctx = (globalThis as { AudioContext?: typeof AudioContext }).AudioContext;
    if (!Ctx) return;
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch(src);
        if (!res.ok) return;
        const ctx = new Ctx();
        const audio = await ctx.decodeAudioData(await res.arrayBuffer());
        void ctx.close();
        const data = audio.getChannelData(0);
        const step = Math.max(1, Math.floor(data.length / BARS));
        const out: number[] = [];
        for (let i = 0; i < BARS; i++) {
          let max = 0;
          for (let j = i * step; j < Math.min(data.length, (i + 1) * step); j += 16) max = Math.max(max, Math.abs(data[j] ?? 0));
          out.push(max);
        }
        const top = Math.max(0.01, ...out);
        if (!cancelled) setPeaks(out.map((p) => p / top));
      } catch {
        // no waveform: CORS or decode failure
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [src]);
  return peaks;
}

/** Call recording player: play/pause, seek, speed, download, and a waveform when available.
 * Reports the position (ms) so a transcript can follow along. */
export function AudioPlayer({
  src,
  downloadName,
  onTime,
  handle,
}: {
  src: string;
  downloadName?: string;
  onTime?: (ms: number) => void;
  handle?: Ref<AudioHandle>;
}) {
  const { t } = useTranslation();
  const audio = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const [pos, setPos] = useState(0);
  const [dur, setDur] = useState(0);
  const [speed, setSpeed] = useState(1);
  const peaks = useWaveform(src);

  useImperativeHandle(handle, () => ({
    seek(ms: number) {
      const el = audio.current;
      if (!el) return;
      el.currentTime = ms / 1000;
      void el.play();
    },
  }));

  const share = dur > 0 ? pos / dur : 0;
  return (
    <div className="rounded-card border border-line bg-surface-2/50 p-3">
      <audio
        ref={audio}
        src={src}
        preload="metadata"
        onLoadedMetadata={(e) => {
          setDur(e.currentTarget.duration || 0);
          onTime?.(0);
        }}
        onTimeUpdate={(e) => {
          setPos(e.currentTarget.currentTime);
          onTime?.(e.currentTarget.currentTime * 1000);
        }}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
      />
      <div className="flex items-center gap-3">
        <button
          type="button"
          aria-label={playing ? t("media.pause") : t("media.play")}
          className="grid size-10 shrink-0 place-items-center rounded-full bg-accent text-accent-ink shadow-card hover:opacity-90"
          onClick={() => {
            const el = audio.current;
            if (!el) return;
            if (el.paused) void el.play();
            else el.pause();
          }}
        >
          {playing ? <Pause className="size-4" aria-hidden /> : <Play className="size-4 translate-x-px" aria-hidden />}
        </button>
        <div className="min-w-0 flex-1">
          {peaks && (
            <div
              aria-hidden
              className="mb-1 flex h-10 cursor-pointer items-center gap-px"
              onClick={(e) => {
                const box = e.currentTarget.getBoundingClientRect();
                const el = audio.current;
                if (el && dur) el.currentTime = ((e.clientX - box.left) / box.width) * dur;
              }}
            >
              {peaks.map((p, i) => (
                <span
                  key={i}
                  className={cn("flex-1 rounded-full", i / peaks.length <= share ? "bg-accent" : "bg-line")}
                  style={{ height: `${Math.max(8, p * 100)}%` }}
                />
              ))}
            </div>
          )}
          <input
            type="range"
            min={0}
            max={dur || 0}
            step={0.1}
            value={pos}
            aria-label={t("media.position")}
            aria-valuetext={`${clock(pos * 1000)} / ${clock(dur * 1000)}`}
            onChange={(e) => {
              const el = audio.current;
              if (el) el.currentTime = Number(e.target.value);
            }}
            className="w-full accent-[var(--vk-accent)]"
          />
        </div>
        <span className="shrink-0 text-xs text-muted tabular-nums">
          {clock(pos * 1000)} / {clock(dur * 1000)}
        </span>
      </div>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs">
        <label className="inline-flex items-center gap-1.5 text-muted">
          {t("media.speed")}
          <select
            className="h-7 rounded-control border border-line bg-surface px-1.5 text-ink"
            value={speed}
            onChange={(e) => {
              const s = Number(e.target.value);
              setSpeed(s);
              if (audio.current) audio.current.playbackRate = s;
            }}
          >
            {SPEEDS.map((s) => (
              <option key={s} value={s}>
                {s}×
              </option>
            ))}
          </select>
        </label>
        <a href={src} download={downloadName ?? true} className="inline-flex items-center gap-1 font-medium text-accent hover:underline">
          <Download className="size-3.5" aria-hidden />
          {t("media.download")}
        </a>
      </div>
    </div>
  );
}

export interface Segment {
  seq: number;
  speaker: string;
  text: string;
  start_ms: number | null;
  interrupted?: boolean;
}

/** The call as a chat, synced to the recording: the line being heard is highlighted and each
 * line's time plays from there. Lines have ids `seg-<seq>` so evidence quotes can jump to them. */
export function TranscriptView({
  segments,
  playMs,
  onSeek,
  speakerLabel,
}: {
  segments: Segment[];
  /** Current playback position, or null when no recording is playing. */
  playMs: number | null;
  onSeek?: (ms: number) => void;
  speakerLabel: (speaker: string) => string;
}) {
  const { t } = useTranslation();
  const playing =
    playMs === null
      ? null
      : segments.reduce<number | null>((cur, s) => (s.start_ms !== null && s.start_ms <= playMs ? s.seq : cur), null);
  return (
    <ol className="flex flex-col gap-3 text-sm">
      {segments.map((s) => {
        const agent = s.speaker === "agent";
        return (
          <li
            key={s.seq}
            id={`seg-${s.seq}`}
            aria-current={s.seq === playing ? "true" : undefined}
            className={cn(
              "flex gap-3 rounded-card p-1 transition-shadow",
              !agent && "flex-row-reverse text-right",
              s.seq === playing && "ring-2 ring-accent",
            )}
          >
            <span className="flex w-16 shrink-0 flex-col gap-0.5 text-xs font-semibold text-muted">
              {speakerLabel(s.speaker)}
              {s.start_ms !== null && (
                <button
                  type="button"
                  className="font-normal tabular-nums hover:underline disabled:no-underline disabled:opacity-60"
                  disabled={!onSeek}
                  title={onSeek ? t("media.playFrom") : t("media.openFirst")}
                  onClick={() => s.start_ms !== null && onSeek?.(s.start_ms)}
                >
                  {clock(s.start_ms)}
                </button>
              )}
            </span>
            <p
              className={cn(
                "max-w-[80%] rounded-2xl px-3.5 py-2 text-left",
                agent ? "rounded-tl-sm bg-surface-2" : "rounded-tr-sm bg-accent-soft",
              )}
            >
              {s.text}
              {s.interrupted && <span className="ml-2 text-xs text-muted">({t("media.interrupted")})</span>}
            </p>
          </li>
        );
      })}
    </ol>
  );
}

/** Scroll to a transcript line and flash it (evidence quotes link here). */
export function jumpToSegment(seq: number) {
  const el = document.getElementById(`seg-${seq}`);
  el?.scrollIntoView({ behavior: "smooth", block: "center" });
  el?.classList.add("ring-2", "ring-hot-dot");
  window.setTimeout(() => el?.classList.remove("ring-2", "ring-hot-dot"), 2000);
}
