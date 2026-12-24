/* Browser voice test: turns the microphone into 16-bit frames for the voice engine.
 * A file of its own (not a blob) so the page's security rules can stay strict. */
class Mic extends AudioWorkletProcessor {
  constructor({ processorOptions }) {
    super();
    this.buf = [];
    this.pos = 0;
    this.frame = processorOptions.frame;
    this.ratio = sampleRate / processorOptions.rate;
  }
  process(inputs) {
    const ch = inputs[0][0];
    if (!ch) return true;
    let peak = 0;
    for (; this.pos < ch.length; this.pos += this.ratio) {
      const i = Math.floor(this.pos);
      const a = ch[i];
      const v = a + (ch[Math.min(i + 1, ch.length - 1)] - a) * (this.pos - i);
      this.buf.push(v);
      if (Math.abs(v) > peak) peak = Math.abs(v);
    }
    this.pos -= ch.length;
    while (this.buf.length >= this.frame) {
      const out = new Int16Array(this.frame);
      for (let i = 0; i < this.frame; i++) {
        const s = Math.max(-1, Math.min(1, this.buf[i]));
        out[i] = s < 0 ? s * 32768 : s * 32767;
      }
      this.buf.splice(0, this.frame);
      this.port.postMessage({ pcm: out.buffer, peak }, [out.buffer]);
    }
    return true;
  }
}
registerProcessor("mic", Mic);
