/** A 3D "voice globe": dots on a sphere, turning and breathing like a voice, drawn on a canvas.
 * No 3D library: each point is rotated and projected with perspective by hand. Pauses when off
 * screen or hidden, and draws one still frame when the visitor prefers reduced motion. */
import { useEffect, useRef } from "react";

const N = 720;
type Rgb = [number, number, number];

/** A landing colour token (--lp-warm, --lp-cool: "#rrggbb") as numbers for the canvas. */
function token(el: Element, name: string, fallback: Rgb): Rgb {
  const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(getComputedStyle(el).getPropertyValue(name).trim());
  return m ? [parseInt(m[1] ?? "", 16), parseInt(m[2] ?? "", 16), parseInt(m[3] ?? "", 16)] : fallback;
}

export function VoiceGlobe({ className }: { className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas || typeof IntersectionObserver === "undefined" || typeof ResizeObserver === "undefined") return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    let WARM: Rgb;
    let COOL: Rgb;
    const readColours = () => {
      WARM = token(canvas, "--lp-warm", [255, 167, 84]);
      COOL = token(canvas, "--lp-cool", [124, 92, 255]);
    };
    readColours();
    const looks = new MutationObserver(readColours);
    looks.observe(document.documentElement, { attributeFilter: ["data-look"] });
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    // Fibonacci sphere
    const pts = Array.from({ length: N }, (_, i) => {
      const y = 1 - (i / (N - 1)) * 2;
      const r = Math.sqrt(1 - y * y);
      const a = i * Math.PI * (3 - Math.sqrt(5));
      return { x: Math.cos(a) * r, y, z: Math.sin(a) * r, seed: (i * 9301 + 49297) % 233280 / 233280 };
    });
    let w = 0;
    let h = 0;
    let raf = 0;
    let visible = true;
    let mx = 0;
    let my = 0;
    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const box = canvas.getBoundingClientRect();
      w = box.width;
      h = box.height;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    const draw = (t: number) => {
      ctx.clearRect(0, 0, w, h);
      const R = Math.min(w, h) * 0.36;
      const cx = w / 2;
      const cy = h / 2;
      const ry = t * 0.00018 + mx * 0.6;
      const rx = -0.35 + my * 0.4;
      const cosY = Math.cos(ry);
      const sinY = Math.sin(ry);
      const cosX = Math.cos(rx);
      const sinX = Math.sin(rx);
      const out: { x: number; y: number; z: number; s: number; k: number }[] = [];
      for (const p of pts) {
        // a voice: travelling waves over the sphere
        const wave = 1 + 0.06 * Math.sin(t * 0.003 + p.y * 7) + 0.04 * Math.sin(t * 0.0047 + p.x * 9 + p.seed * 6);
        let x = p.x * wave;
        let y = p.y * wave;
        let z = p.z * wave;
        const x1 = x * cosY - z * sinY;
        const z1 = x * sinY + z * cosY;
        const y1 = y * cosX - z1 * sinX;
        const z2 = y * sinX + z1 * cosX;
        x = x1;
        y = y1;
        z = z2;
        const persp = 2.6 / (2.6 - z);
        out.push({ x: cx + x * R * persp, y: cy + y * R * persp, z, s: persp, k: (p.y + 1) / 2 });
      }
      out.sort((a, b) => a.z - b.z);
      for (const d of out) {
        const depth = (d.z + 1) / 2; // 0 back .. 1 front
        const c = WARM.map((v, i) => Math.round(v * d.k + (COOL[i] ?? 0) * (1 - d.k)));
        ctx.fillStyle = `rgba(${c[0]},${c[1]},${c[2]},${0.12 + depth * 0.85})`;
        ctx.beginPath();
        ctx.arc(d.x, d.y, (0.6 + depth * 1.9) * d.s, 0, Math.PI * 2);
        ctx.fill();
      }
      // soft core glow
      const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, R * 1.25);
      g.addColorStop(0, `rgba(${COOL.join(",")},0.22)`);
      g.addColorStop(0.55, `rgba(${WARM.join(",")},0.06)`);
      g.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, w, h);
    };
    const loop = (t: number) => {
      draw(t);
      if (visible && !document.hidden) raf = requestAnimationFrame(loop);
    };
    const start = () => {
      cancelAnimationFrame(raf);
      if (reduce) draw(4000);
      else raf = requestAnimationFrame(loop);
    };
    const onMove = (e: PointerEvent) => {
      mx = (e.clientX / window.innerWidth - 0.5) * 2;
      my = (e.clientY / window.innerHeight - 0.5) * 2;
    };
    const io = new IntersectionObserver(([e]) => {
      visible = Boolean(e?.isIntersecting);
      if (visible) start();
    });
    const ro = new ResizeObserver(() => {
      resize();
      if (reduce) draw(4000);
    });
    resize();
    io.observe(canvas);
    ro.observe(canvas);
    window.addEventListener("pointermove", onMove, { passive: true });
    document.addEventListener("visibilitychange", start);
    start();
    return () => {
      looks.disconnect();
      cancelAnimationFrame(raf);
      io.disconnect();
      ro.disconnect();
      window.removeEventListener("pointermove", onMove);
      document.removeEventListener("visibilitychange", start);
    };
  }, []);

  return <canvas ref={ref} aria-hidden className={className} />;
}
