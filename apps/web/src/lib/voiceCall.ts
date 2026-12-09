/**
 * Browser voice test client (Phase 6): microphone -> 16 kHz PCM16 over a WebSocket to the
 * voice-engine's /ws/browser-test, agent audio (PCM16) played back as it arrives, JSON events
 * for the transcript. Same wire format as the Phase 0.5 spike page.
 */

export const SAMPLE_RATE = 16000;
const FRAME = 320; // 20 ms at 16 kHz

export type VoiceEvent =
  | { type: "user"; text: string }
  | { type: "agent"; text: string; interrupted?: boolean }
  | { type: "latency"; turn: number; ms: number }
  | { type: "tool"; name: string; ok?: boolean; found?: number }
  | { type: "ending"; reason: string }
  | {
      type: "ended";
      reason: string;
      usage?: Record<string, number>;
      actions?: string[];
    }
  | { type: "error"; text: string }
  | { type: "clear" };

export interface VoiceCallHandlers {
  onEvent: (event: VoiceEvent) => void;
  onLevel?: (mic: number, agent: number) => void;
  onClose: (code: number) => void;
}

const WORKLET = `
class Mic extends AudioWorkletProcessor {
  constructor() { super(); this.buf = []; this.pos = 0; this.ratio = sampleRate / ${SAMPLE_RATE}; }
  process(inputs) {
    const ch = inputs[0][0]; if (!ch) return true;
    let peak = 0;
    for (; this.pos < ch.length; this.pos += this.ratio) {
      const i = Math.floor(this.pos), f = this.pos - i, a = ch[i], b = ch[Math.min(i + 1, ch.length - 1)];
      const v = a + (b - a) * f; this.buf.push(v); if (Math.abs(v) > peak) peak = Math.abs(v);
    }
    this.pos -= ch.length;
    while (this.buf.length >= ${FRAME}) {
      const out = new Int16Array(${FRAME});
      for (let i = 0; i < ${FRAME}; i++) { const s = Math.max(-1, Math.min(1, this.buf[i])); out[i] = s < 0 ? s * 32768 : s * 32767; }
      this.buf.splice(0, ${FRAME});
      this.port.postMessage({ pcm: out.buffer, peak }, [out.buffer]);
    }
    return true;
  }
}
registerProcessor("mic", Mic);`;

/** PCM16 little-endian -> float samples. */
export function pcm16ToFloat(buffer: ArrayBuffer): Float32Array<ArrayBuffer> {
  const pcm = new Int16Array(buffer);
  const out = new Float32Array(pcm.length);
  pcm.forEach((v, i) => {
    out[i] = v / 32768;
  });
  return out;
}

export function parseEvent(data: string): VoiceEvent | null {
  try {
    const value: unknown = JSON.parse(data);
    if (value && typeof value === "object" && "type" in value)
      return value as VoiceEvent;
  } catch {
    /* not JSON */
  }
  return null;
}

export class VoiceCall {
  private ws: WebSocket | null = null;
  private ctx: AudioContext | null = null;
  private mic: MediaStream | null = null;
  private sources: AudioBufferSourceNode[] = [];
  private nextTime = 0;

  /**
   * @param headphones false = speakers: the mic is muted while the agent plays and 0.5 s after,
   *   so the room echo of its voice isn't heard as the caller (a lesson from the spike).
   */
  constructor(
    private readonly handlers: VoiceCallHandlers,
    private readonly headphones = false,
  ) {}

  async start(wsUrl: string, ticket: string): Promise<void> {
    this.mic = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1,
      },
    });
    const ctx = new AudioContext();
    this.ctx = ctx;
    await ctx.audioWorklet.addModule(
      URL.createObjectURL(
        new Blob([WORKLET], { type: "application/javascript" }),
      ),
    );
    const node = new AudioWorkletNode(ctx, "mic");
    ctx.createMediaStreamSource(this.mic).connect(node);
    const silent = new Int16Array(FRAME).buffer;

    const ws = new WebSocket(
      `${wsUrl}/ws/browser-test?ticket=${encodeURIComponent(ticket)}`,
    );
    ws.binaryType = "arraybuffer";
    this.ws = ws;
    node.port.onmessage = (
      e: MessageEvent<{ pcm: ArrayBuffer; peak: number }>,
    ) => {
      if (ws.readyState !== WebSocket.OPEN) return;
      const gated = !this.headphones && ctx.currentTime < this.nextTime + 0.5;
      ws.send(gated ? silent : e.data.pcm);
      this.handlers.onLevel?.(
        gated ? 0 : e.data.peak,
        this.agentPlaying() ? 1 : 0,
      );
    };
    ws.onmessage = (e: MessageEvent<ArrayBuffer | string>) => {
      if (typeof e.data !== "string") {
        this.play(e.data);
        return;
      }
      const event = parseEvent(e.data);
      if (!event) return;
      if (event.type === "clear") this.clearPlayback();
      this.handlers.onEvent(event);
    };
    ws.onclose = (e) => {
      // Let the goodbye finish playing before tearing down.
      const wait =
        this.agentPlaying() && this.ctx
          ? (this.nextTime - this.ctx.currentTime) * 1000
          : 0;
      window.setTimeout(() => {
        this.stop();
        this.handlers.onClose(e.code);
      }, wait + 200);
    };
  }

  private agentPlaying(): boolean {
    return !!this.ctx && this.nextTime > this.ctx.currentTime + 0.03;
  }

  private play(buffer: ArrayBuffer): void {
    const ctx = this.ctx;
    if (!ctx) return;
    const samples = pcm16ToFloat(buffer);
    if (!samples.length) return;
    const audio = ctx.createBuffer(1, samples.length, SAMPLE_RATE);
    audio.copyToChannel(samples, 0);
    const src = ctx.createBufferSource();
    src.buffer = audio;
    src.connect(ctx.destination);
    const at = Math.max(ctx.currentTime + 0.02, this.nextTime);
    src.start(at);
    this.nextTime = at + audio.duration;
    this.sources.push(src);
    src.onended = () => {
      this.sources = this.sources.filter((s) => s !== src);
    };
  }

  private clearPlayback(): void {
    for (const s of this.sources) {
      try {
        s.stop();
      } catch {
        /* already stopped */
      }
    }
    this.sources = [];
    this.nextTime = 0;
  }

  /** Hang up from the page. */
  stop(): void {
    const ws = this.ws;
    this.ws = null;
    if (ws) {
      ws.onclose = null;
      if (
        ws.readyState === WebSocket.OPEN ||
        ws.readyState === WebSocket.CONNECTING
      )
        ws.close(1000);
    }
    this.clearPlayback();
    this.mic?.getTracks().forEach((t) => t.stop());
    this.mic = null;
    void this.ctx?.close();
    this.ctx = null;
  }
}
