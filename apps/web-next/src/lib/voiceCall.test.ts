import { describe, expect, it } from "vitest";

import { parseEvent, pcm16ToFloat } from "./voiceCall";

describe("voice call wire format", () => {
  it("decodes PCM16 little-endian to floats", () => {
    const pcm = new Int16Array([0, 16384, -32768, 32767]);
    const out = pcm16ToFloat(pcm.buffer);
    expect(Array.from(out)).toEqual([0, 0.5, -1, 32767 / 32768]);
  });

  it("reads JSON events and ignores anything else", () => {
    expect(
      parseEvent('{"type":"agent","text":"Hi","interrupted":false}'),
    ).toEqual({ type: "agent", text: "Hi", interrupted: false });
    expect(parseEvent('{"type":"clear"}')).toEqual({ type: "clear" });
    expect(parseEvent("not json")).toBeNull();
    expect(parseEvent('{"text":"no type"}')).toBeNull();
  });
});
