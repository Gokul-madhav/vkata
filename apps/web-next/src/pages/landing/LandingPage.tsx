/** Public landing page (/welcome): a 3D voice globe and phone in the hero, scroll-reveal
 * sections, and a scroll-driven walkthrough of every part of Vakta. */
import {
  ArrowRight,
  BarChart3,
  Bot,
  Check,
  ChevronDown,
  Coins,
  Languages,
  Megaphone,
  MessageCircle,
  Phone,
  PhoneIncoming,
  Play,
  Rocket,
  ShieldCheck,
  Sparkles,
  Wand2,
  Zap,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useRef, useState, type CSSProperties, type PointerEvent, type ReactNode } from "react";
import { Link } from "react-router";

import { useAuth } from "../../auth/AuthProvider";
import { Wordmark, cn } from "../../components/kit";
import { FAQ, FEATURES, PACKS, STEPS } from "./copy";
import { CallDemo, EverythingInside, PlanFinder, RulesCheck } from "./Interactive";
import { VoiceGlobe } from "./VoiceGlobe";
import "./landing.css";

const FEATURE_ICONS: Record<(typeof FEATURES)[number]["icon"], LucideIcon> = {
  languages: Languages,
  shield: ShieldCheck,
  zap: Zap,
  phone: Phone,
  sparkles: Sparkles,
  coins: Coins,
};
const STEP_ICONS: LucideIcon[] = [Wand2, Play, Rocket, Zap, PhoneIncoming, Megaphone, BarChart3, MessageCircle];

/** Adds `in` to every [data-reveal] element under `root` as it scrolls into view. */
function useReveal(root: React.RefObject<HTMLElement | null>) {
  useEffect(() => {
    const el = root.current;
    if (!el) return;
    if (typeof IntersectionObserver === "undefined") {
      el.querySelectorAll("[data-reveal]").forEach((n) => n.classList.add("in"));
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          if (e.isIntersecting) {
            e.target.classList.add("in");
            io.unobserve(e.target);
          }
        }
      },
      { rootMargin: "0px 0px -10% 0px", threshold: 0.12 },
    );
    el.querySelectorAll("[data-reveal]").forEach((n) => io.observe(n));
    return () => io.disconnect();
  }, [root]);
}

const delay = (ms: number) => ({ "--d": `${ms}ms` }) as CSSProperties;

function Wave({ bars = 18 }: { bars?: number }) {
  return (
    <div className="lp-wave" aria-hidden>
      {Array.from({ length: bars }, (_, i) => (
        <i key={i} style={{ animationDelay: `${(i * 97) % 900}ms` }} />
      ))}
    </div>
  );
}

/* ---------- phone screens for the hero and the walkthrough ---------- */

function Bubble({ me, children, d = 0 }: { me?: boolean; children: ReactNode; d?: number }) {
  return (
    <div
      className={cn("lp-bubble max-w-[82%] rounded-2xl px-3 py-2 text-[11.5px] leading-snug", me ? "self-end rounded-br-md bg-[var(--lp-cool)] text-[var(--lp-on)]" : "rounded-bl-md bg-white/10")}
      style={{ animationDelay: `${d}ms` }}
    >
      {children}
    </div>
  );
}

function ScreenTop({ title, sub }: { title: string; sub?: string }) {
  return (
    <div className="px-4 pt-11 pb-3">
      <p className="text-[10px] tracking-[0.18em] text-white/45 uppercase">{sub ?? "vakta"}</p>
      <p className="text-[15px] font-semibold">{title}</p>
    </div>
  );
}

function CallScreen() {
  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-col items-center gap-2 px-4 pt-14 pb-4 text-center">
        <span className="relative grid size-16 place-items-center rounded-full bg-gradient-to-br from-[var(--lp-cool)] to-[var(--lp-warm)]">
          <span className="lp-ring" />
          <Bot className="size-7 text-[var(--lp-on)]" aria-hidden />
        </span>
        <p className="text-[15px] font-semibold">Priya · Sunrise Bakery</p>
        <p className="text-[11px] text-emerald-300">● On call · 01:24</p>
        <Wave />
      </div>
      <div className="flex flex-1 flex-col gap-2 px-3">
        <Bubble d={200}>Namaste! You asked about a birthday cake on our website. Is now a good time?</Bubble>
        <Bubble me d={1400}>Yes, for Saturday. Eggless, 1 kg.</Bubble>
        <Bubble d={2600}>Lovely! Chocolate or pineapple? We also deliver free within 5 km. 🎂</Bubble>
      </div>
      <div className="m-3 flex justify-center gap-3 rounded-2xl bg-white/5 py-3">
        <span className="rounded-full bg-white/10 px-3 py-1 text-[10px]">తెలుగు</span>
        <span className="rounded-full bg-white/10 px-3 py-1 text-[10px]">हिंदी</span>
        <span className="rounded-full bg-[var(--lp-cool)] px-3 py-1 text-[10px] text-[var(--lp-on)]">English</span>
      </div>
    </div>
  );
}

function StepScreen({ i }: { i: number }) {
  switch (i) {
    case 0:
      return (
        <>
          <ScreenTop title="Build your agent" sub="ai builder" />
          <div className="flex flex-col gap-2 px-3">
            <Bubble me>I run a bakery in Hyderabad. Call people who ask about cakes and take their order details.</Bubble>
            <Bubble d={500}>Got it! Building &quot;Sunrise Bakery&quot; in Telugu + English…</Bubble>
            <div className="mt-2 space-y-2 rounded-2xl bg-white/5 p-3 text-[11px]">
              {["Script and greeting", "Cake menu & prices", "Delivery questions", "Order details to collect"].map((s, k) => (
                <p key={s} className="lp-bubble flex items-center gap-2" style={{ animationDelay: `${800 + k * 350}ms` }}>
                  <Check className="size-3.5 text-emerald-300" aria-hidden /> {s}
                </p>
              ))}
            </div>
          </div>
        </>
      );
    case 1:
      return (
        <>
          <ScreenTop title="Test console" sub="talking to your agent" />
          <div className="mx-3 flex flex-col items-center gap-2 rounded-2xl bg-white/5 py-4">
            <Wave bars={22} />
            <p className="text-[11px] text-white/60">Listening…</p>
          </div>
          <div className="mt-3 flex flex-col gap-2 px-3">
            <Bubble me>Do you have sugar-free cakes?</Bubble>
            <Bubble d={600}>Yes! We make sugar-free and eggless cakes. Shall I note your order?</Bubble>
            <div className="lp-bubble mt-1 rounded-xl border border-dashed border-[var(--lp-warm)]/50 px-3 py-2 text-[10.5px] text-[#ffd3a8]" style={{ animationDelay: "1100ms" }}>
              ✎ &quot;Be a bit shorter&quot; → updated
            </div>
          </div>
        </>
      );
    case 2:
      return (
        <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
          <span className="relative grid size-20 place-items-center rounded-full bg-emerald-500/90">
            <span className="lp-ring" />
            <Phone className="size-8 text-white" aria-hidden />
          </span>
          <p className="text-[15px] font-semibold">Incoming call…</p>
          <p className="text-[11px] text-white/60">Sunrise Bakery agent</p>
          <span className="mt-4 rounded-full bg-[var(--lp-cool)] px-4 py-1.5 text-[11px] font-semibold text-[var(--lp-on)]">● Live</span>
        </div>
      );
    case 3:
      return (
        <>
          <div className="relative h-28 bg-gradient-to-br from-[var(--lp-warm)] to-[var(--lp-cool)] px-4 pt-11 text-[var(--lp-on)]">
            <p className="text-[13px] font-bold">Sunrise Bakery</p>
            <p className="text-[10px] opacity-85">Fresh cakes, delivered today</p>
          </div>
          <div className="-mt-4 mx-3 space-y-2 rounded-2xl bg-white p-3 text-[#1b1530] shadow-xl">
            <p className="text-[12px] font-semibold">Get a call back</p>
            <div className="h-6 rounded-md bg-black/5 px-2 text-[10px] leading-6 text-black/50">Anita</div>
            <div className="h-6 rounded-md bg-black/5 px-2 text-[10px] leading-6 text-black/50">98xxxxxx21</div>
            <div className="rounded-md bg-[var(--lp-cool)] py-1.5 text-center text-[10.5px] font-semibold text-[var(--lp-on)]">Call me</div>
          </div>
          <div className="lp-bubble mx-3 mt-3 flex items-center gap-2 rounded-xl bg-white/10 px-3 py-2 text-[11px]" style={{ animationDelay: "600ms" }}>
            <Zap className="size-4 text-[var(--lp-warm)]" aria-hidden /> New lead · calling in <b>4:58</b>
          </div>
        </>
      );
    case 4:
      return (
        <>
          <ScreenTop title="Incoming calls" sub="answered 24×7" />
          <div className="flex flex-col gap-2 px-3">
            {[
              ["+91 98•••• 4410", "Asked for prices · callback booked", "11:42 pm"],
              ["+91 70•••• 1185", "Delivery area question", "9:10 pm"],
              ["+91 99•••• 7023", "Order for Saturday", "6:05 pm"],
            ].map(([n, w, at], k) => (
              <div key={n} className="lp-bubble flex items-center gap-2 rounded-xl bg-white/5 px-3 py-2" style={{ animationDelay: `${k * 300}ms` }}>
                <PhoneIncoming className="size-4 text-emerald-300" aria-hidden />
                <div className="min-w-0 flex-1">
                  <p className="text-[11px] font-semibold">{n}</p>
                  <p className="truncate text-[10px] text-white/55">{w}</p>
                </div>
                <span className="text-[9.5px] text-white/45">{at}</span>
              </div>
            ))}
          </div>
        </>
      );
    case 5:
      return (
        <>
          <ScreenTop title="Site visit reminders" sub="campaign · running" />
          <div className="space-y-3 px-3">
            {[
              ["Called", 72, "var(--lp-cool)"],
              ["Answered", 54, "var(--lp-mid)"],
              ["Interested", 23, "var(--lp-warm)"],
            ].map(([l, v, c], k) => (
              <div key={String(l)} className="text-[11px]">
                <p className="mb-1 flex justify-between">
                  {l} <b>{v}%</b>
                </p>
                <div className="h-2 rounded-full bg-white/10">
                  <div className="lp-bubble h-2 rounded-full" style={{ width: `${Number(v)}%`, background: String(c), animationDelay: `${k * 250}ms` }} />
                </div>
              </div>
            ))}
            <div className="grid grid-cols-2 gap-2 pt-1 text-[10px]">
              <span className="rounded-lg bg-white/5 px-2 py-1.5">✓ Consent checked</span>
              <span className="rounded-lg bg-white/5 px-2 py-1.5">✓ Do-not-call list</span>
              <span className="rounded-lg bg-white/5 px-2 py-1.5">✓ 9 am – 9 pm</span>
              <span className="rounded-lg bg-white/5 px-2 py-1.5">↻ Retries on</span>
            </div>
          </div>
        </>
      );
    case 6:
      return (
        <>
          <ScreenTop title="This week" sub="results" />
          <div className="mx-3 flex h-28 items-end gap-2 rounded-2xl bg-white/5 p-3">
            {[40, 62, 48, 80, 70, 92, 66].map((h, k) => (
              <div key={k} className="lp-bubble flex-1 rounded-t-md bg-gradient-to-t from-[var(--lp-cool)] to-[var(--lp-warm)]" style={{ height: `${h}%`, animationDelay: `${k * 90}ms` }} />
            ))}
          </div>
          <div className="mt-3 flex flex-wrap gap-1.5 px-3 text-[10px]">
            <span className="rounded-full bg-emerald-400/15 px-2 py-1 text-emerald-300">Interested</span>
            <span className="rounded-full bg-amber-400/15 px-2 py-1 text-amber-200">Call back later</span>
            <span className="rounded-full bg-white/10 px-2 py-1">No answer</span>
          </div>
          <div className="mx-3 mt-3 rounded-xl bg-white/5 p-2.5 text-[10.5px] text-white/75">&quot;Wants 2 kg eggless cake on Saturday, will pay on delivery.&quot;</div>
        </>
      );
    default:
      return (
        <>
          <ScreenTop title="Vakta assistant" sub="always here" />
          <div className="flex flex-col gap-2 px-3">
            <Bubble me>What should I do next?</Bubble>
            <Bubble d={600}>
              Nice progress! 🎉 Your agent is live. Switch on <b>Take leads</b> and share your page on WhatsApp.
            </Bubble>
            <div className="lp-bubble self-start rounded-full bg-[var(--lp-cool)] px-3 py-1 text-[10.5px] font-semibold text-[var(--lp-on)]" style={{ animationDelay: "1200ms" }}>
              Switch on Take leads
            </div>
          </div>
        </>
      );
  }
}

function PhoneFrame({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={cn("lp-phone", className)}>
      <div className="lp-screen">
        <div className="lp-notch" />
        {children}
      </div>
    </div>
  );
}

/* ---------- sections ---------- */

function Nav({ signedIn }: { signedIn: boolean }) {
  const [solid, setSolid] = useState(false);
  useEffect(() => {
    const on = () => setSolid(window.scrollY > 24);
    on();
    window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);
  return (
    <header className={cn("lp-nav", solid && "solid")}>
      <nav className="mx-auto flex max-w-6xl items-center gap-6 px-5 py-4" aria-label="Main">
        <Link to="/welcome" className="text-xl">
          <Wordmark className="text-white" />
        </Link>
        <div className="ml-6 hidden gap-6 text-sm text-[var(--lp-muted)] md:flex">
          <a href="#demo" className="hover:text-white">Try it</a>
          <a href="#how" className="hover:text-white">How it works</a>
          <a href="#features" className="hover:text-white">Features</a>
          <a href="#pricing" className="hover:text-white">Pricing</a>
          <a href="#faq" className="hover:text-white">FAQ</a>
        </div>
        <div className="ml-auto flex items-center gap-2">
          {signedIn ? (
            <Link to="/" className="lp-btn lp-btn-main py-2 text-sm">
              Open Vakta <ArrowRight className="size-4" aria-hidden />
            </Link>
          ) : (
            <>
              <Link to="/login" className="hidden px-3 text-sm text-[var(--lp-muted)] hover:text-white sm:inline">
                Sign in
              </Link>
              <Link to="/register" className="lp-btn lp-btn-main py-2 text-sm">
                Start free <ArrowRight className="size-4" aria-hidden />
              </Link>
            </>
          )}
        </div>
      </nav>
    </header>
  );
}

function Hero({ cta }: { cta: string }) {
  const stage = useRef<HTMLDivElement>(null);
  const onMove = (e: PointerEvent<HTMLElement>) => {
    const el = stage.current;
    if (!el) return;
    const r = e.currentTarget.getBoundingClientRect();
    el.style.setProperty("--tx", String((e.clientX - r.left) / r.width - 0.5));
    el.style.setProperty("--ty", String((e.clientY - r.top) / r.height - 0.5));
  };
  return (
    <section className="lp-hero" onPointerMove={onMove}>
      <div className="lp-aurora" aria-hidden />
      <div className="lp-grid-floor" aria-hidden />
      <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-5 pt-10 pb-24 lg:grid-cols-[1.05fr_1fr] lg:pt-16">
        <div>
          <p className="lp-pill" data-reveal>
            <span className="size-2 rounded-full bg-[var(--lp-warm)]" /> AI voice agents for Indian businesses
          </p>
          <h1 className="mt-6 text-[clamp(2.4rem,5.4vw,4.3rem)] leading-[1.03] font-bold tracking-tight" data-reveal style={delay(80)}>
            Every lead called back.
            <br />
            Every call <span className="lp-grad">answered.</span>
          </h1>
          <p className="mt-6 max-w-xl text-lg text-[var(--lp-muted)]" data-reveal style={delay(160)}>
            Vakta builds a friendly voice agent for your business in a minute. It calls new leads in about 5 minutes, can answer your phone day and night, and speaks six Indian languages.
          </p>
          <div className="mt-8 flex flex-wrap gap-3" data-reveal style={delay(240)}>
            <Link to={cta} className="lp-btn lp-btn-main">
              Build my agent free <ArrowRight className="size-4" aria-hidden />
            </Link>
            <a href="#demo" className="lp-btn lp-btn-ghost">
              <Play className="size-4" aria-hidden /> Try a sample call
            </a>
          </div>
          <ul className="mt-8 flex flex-wrap gap-x-6 gap-y-2 text-sm text-[var(--lp-muted)]" data-reveal style={delay(320)}>
            {["No code needed", "100 free minutes a month", "Consent checks built in"].map((s) => (
              <li key={s} className="flex items-center gap-1.5">
                <Check className="size-4 text-[var(--lp-warm)]" aria-hidden /> {s}
              </li>
            ))}
          </ul>
        </div>

        <div ref={stage} className="lp-stage mx-auto grid h-[600px] w-full max-w-[520px] place-items-center" data-reveal="zoom" style={delay(150)}>
          <VoiceGlobe className="lp-globe" />
          <div className="lp-phone-wrap">
            <PhoneFrame>
              <CallScreen />
            </PhoneFrame>
            <div className="lp-float top-16 -left-24 hidden sm:block" style={{ transform: "translateZ(80px)" }}>
              <div className="lp-card flex items-center gap-3 px-4 py-3 text-sm">
                <span className="grid size-9 place-items-center rounded-xl bg-[var(--lp-warm)]/20 text-[var(--lp-warm)]">
                  <Zap className="size-5" aria-hidden />
                </span>
                <div>
                  <p className="font-semibold">New lead from your page</p>
                  <p className="text-xs text-[var(--lp-muted)]">Calling in 5 minutes</p>
                </div>
              </div>
            </div>
            <div className="lp-float -right-20 bottom-24 hidden sm:block" style={{ transform: "translateZ(120px)", animationDelay: "-3s" }}>
              <div className="lp-card flex items-center gap-3 px-4 py-3 text-sm">
                <span className="grid size-9 place-items-center rounded-xl bg-emerald-400/15 text-emerald-300">
                  <ShieldCheck className="size-5" aria-hidden />
                </span>
                <div>
                  <p className="font-semibold">Consent ✓ · Hours ✓</p>
                  <p className="text-xs text-[var(--lp-muted)]">Checked before dialling</p>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
      <a href="#demo" aria-label="Scroll down" className="absolute bottom-6 left-1/2 -translate-x-1/2 animate-bounce text-[var(--lp-muted)]">
        <ChevronDown className="size-6" aria-hidden />
      </a>
    </section>
  );
}

function Highlights() {
  const items = [
    ["6", "Indian languages, and mixed speech"],
    ["~5 min", "from new lead to phone call"],
    ["24×7", "answering on your number, as an add-on"],
    ["1 credit", "= 1 minute of calls"],
  ];
  return (
    <section className="border-y border-[var(--lp-line)] bg-white/[0.02]">
      <div className="mx-auto grid max-w-6xl grid-cols-2 gap-6 px-5 py-10 md:grid-cols-4">
        {items.map(([n, l], k) => (
          <div key={l} data-reveal style={delay(k * 90)}>
            <p className="lp-grad text-3xl font-bold md:text-4xl">{n}</p>
            <p className="mt-1 text-sm text-[var(--lp-muted)]">{l}</p>
          </div>
        ))}
      </div>
    </section>
  );
}

function Walkthrough({ cta }: { cta: string }) {
  const [active, setActive] = useState(0);
  const refs = useRef<(HTMLDivElement | null)[]>([]);
  useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) if (e.isIntersecting) setActive(Number((e.target as HTMLElement).dataset.step));
      },
      { rootMargin: "-45% 0px -50% 0px" },
    );
    refs.current.forEach((r) => r && io.observe(r));
    return () => io.disconnect();
  }, []);
  return (
    <section id="how" className="relative scroll-mt-16">
      <div className="mx-auto max-w-6xl px-5 pt-24 text-center">
        <p className="lp-pill" data-reveal>
          Walkthrough
        </p>
        <h2 className="mt-4 text-[clamp(2rem,4vw,3rem)] font-bold tracking-tight" data-reveal style={delay(80)}>
          From idea to <span className="lp-grad">ringing phones</span>, step by step
        </h2>
        <p className="mx-auto mt-4 max-w-2xl text-[var(--lp-muted)]" data-reveal style={delay(160)}>
          Scroll to walk through everything Vakta does for you.
        </p>
      </div>
      <div className="mx-auto grid max-w-6xl gap-10 px-5 lg:grid-cols-[1fr_1.1fr]">
        <div className="hidden lg:block">
          <div className="sticky top-24 flex h-[calc(100vh-7rem)] items-center justify-center">
            <div className="relative" style={{ perspective: "1200px" }}>
              <div className="pointer-events-none absolute -inset-16 rounded-full bg-[radial-gradient(circle,color-mix(in_srgb,var(--lp-cool)_35%,transparent),transparent_65%)] blur-2xl" aria-hidden />
              <PhoneFrame className="[transform:rotateY(12deg)_rotateX(4deg)]">
                {STEPS.map((_, i) => (
                  <div key={i} className={cn("lp-device-screen absolute inset-0", i === active && "on")} aria-hidden={i !== active}>
                    {i === active && <StepScreen i={i} />}
                  </div>
                ))}
              </PhoneFrame>
            </div>
          </div>
        </div>
        <div className="relative pb-24">
          <div className="absolute top-0 bottom-24 left-[19px] w-px bg-[var(--lp-line)]" aria-hidden>
            <div className="lp-rail h-full w-px" style={{ transform: `scaleY(${(active + 1) / STEPS.length})` }} />
          </div>
          {STEPS.map((s, i) => {
            const Icon = STEP_ICONS[i] ?? Sparkles;
            return (
              <div
                key={s.tag}
                ref={(el) => {
                  refs.current[i] = el;
                }}
                data-step={i}
                className={cn("lp-step relative flex min-h-[78vh] flex-col justify-center pl-14", i === active && "on")}
              >
                <button
                  type="button"
                  aria-label={`Go to step ${i + 1}: ${s.tag}`}
                  onClick={() => refs.current[i]?.scrollIntoView({ block: "center" })}
                  className={cn(
                    "absolute top-1/2 left-0 grid size-10 -translate-y-1/2 place-items-center rounded-full border transition-all duration-500",
                    i <= active ? "border-transparent bg-gradient-to-br from-[var(--lp-cool)] to-[var(--lp-warm)] text-[var(--lp-on)] shadow-[0_0_30px_color-mix(in_srgb,var(--lp-warm)_35%,transparent)]" : "border-[var(--lp-line)] bg-[var(--lp-bg)] text-[var(--lp-muted)]",
                  )}
                >
                  <Icon className="size-5" aria-hidden />
                </button>
                <p className="text-xs font-semibold tracking-[0.2em] text-[var(--lp-warm)] uppercase">
                  {String(i + 1).padStart(2, "0")} · {s.tag}
                </p>
                <h3 className="mt-3 text-[clamp(1.6rem,3vw,2.3rem)] leading-tight font-bold">{s.title}</h3>
                <p className="mt-4 max-w-lg text-[17px] leading-relaxed text-[var(--lp-muted)]">{s.body}</p>
                <div className="mt-8 lg:hidden">
                  <PhoneFrame className="mx-auto scale-90">
                    <StepScreen i={i} />
                  </PhoneFrame>
                </div>
              </div>
            );
          })}
          <div className="pl-14">
            <Link to={cta} className="lp-btn lp-btn-main">
              Start with step 1 <ArrowRight className="size-4" aria-hidden />
            </Link>
          </div>
        </div>
      </div>
    </section>
  );
}

function Features() {
  const tilt = (e: PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.setProperty("--ry", `${((e.clientX - r.left) / r.width - 0.5) * 14}deg`);
    e.currentTarget.style.setProperty("--rx", `${-((e.clientY - r.top) / r.height - 0.5) * 14}deg`);
  };
  const reset = (e: PointerEvent<HTMLDivElement>) => {
    e.currentTarget.style.setProperty("--rx", "0deg");
    e.currentTarget.style.setProperty("--ry", "0deg");
  };
  return (
    <section id="features" className="mx-auto max-w-6xl scroll-mt-16 px-5 py-24">
      <div className="text-center">
        <p className="lp-pill" data-reveal>
          Features
        </p>
        <h2 className="mt-4 text-[clamp(2rem,4vw,3rem)] font-bold tracking-tight" data-reveal style={delay(80)}>
          Warm on the phone. <span className="lp-grad">Serious about rules.</span>
        </h2>
      </div>
      <div className="mt-14 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
        {FEATURES.map((f, k) => {
          const Icon = FEATURE_ICONS[f.icon];
          return (
            <div key={f.title} data-reveal style={delay((k % 3) * 110)}>
              <div className="lp-card lp-tilt h-full p-6" onPointerMove={tilt} onPointerLeave={reset}>
                <span className="lp-tilt-pop grid size-12 place-items-center rounded-2xl bg-gradient-to-br from-[var(--lp-cool)]/30 to-[var(--lp-warm)]/25 text-[#ffd3a8]">
                  <Icon className="size-6" aria-hidden />
                </span>
                <h3 className="lp-tilt-pop mt-5 text-lg font-semibold">{f.title}</h3>
                <p className="mt-2 text-[var(--lp-muted)]">{f.body}</p>
              </div>
            </div>
          );
        })}
      </div>
      <div className="lp-marquee mt-16 overflow-hidden" aria-hidden>
        <div className="flex w-max gap-3">
          {[0, 1].map((r) =>
            ["Bakeries", "Clinics", "Coaching centres", "Real estate", "Car service", "Salons", "Insurance", "Restaurants", "Gyms", "Home services"].map((w) => (
              <span key={`${r}${w}`} className="lp-pill text-sm">
                {w}
              </span>
            )),
          )}
        </div>
      </div>
    </section>
  );
}

function Pricing({ cta }: { cta: string }) {
  return (
    <section id="pricing" className="relative scroll-mt-16 py-24">
      <div className="pointer-events-none absolute inset-x-0 top-1/3 h-96 bg-[radial-gradient(50%_50%_at_50%_50%,color-mix(in_srgb,var(--lp-cool)_18%,transparent),transparent)]" aria-hidden />
      <div className="relative mx-auto max-w-5xl px-5 text-center">
        <p className="lp-pill" data-reveal>
          Pricing
        </p>
        <h2 className="mt-4 text-[clamp(2rem,4vw,3rem)] font-bold tracking-tight" data-reveal style={delay(80)}>
          Simple credits. <span className="lp-grad">1 credit = 1 minute.</span>
        </h2>
        <p className="mx-auto mt-4 max-w-xl text-[var(--lp-muted)]" data-reveal style={delay(160)}>
          Start free with 100 minutes a month. Move the sliders to see which plan covers your calls.
        </p>
        <PlanFinder cta={cta} />
        <h3 className="mt-20 text-2xl font-bold" data-reveal>
          Need more minutes? Add a credit pack
        </h3>
        <p className="mt-2 text-[var(--lp-muted)]" data-reveal>
          Pay with UPI, card or net banking through Razorpay.
        </p>
        <div className="mt-10 grid gap-5 md:grid-cols-3">
          {PACKS.map((p, k) => {
            const popular = "popular" in p && p.popular;
            return (
              <div key={p.credits} data-reveal style={delay(k * 120)}>
                <div className={cn("lp-card relative h-full p-7 text-left", popular && "border-[var(--lp-warm)]/50 shadow-[0_30px_80px_-30px_color-mix(in_srgb,var(--lp-warm)_45%,transparent)]")}>
                  {popular && <span className="absolute -top-3 left-6 rounded-full bg-gradient-to-r from-[var(--lp-cool)] to-[var(--lp-warm)] px-3 py-1 text-xs font-semibold text-[var(--lp-on)]">Most popular</span>}
                  <p className="text-sm text-[var(--lp-muted)]">{p.credits.toLocaleString("en-IN")} credits</p>
                  <p className="mt-2 text-4xl font-bold">₹{p.rupees.toLocaleString("en-IN")}</p>
                  <p className="mt-1 text-sm text-[var(--lp-muted)]">₹{(p.rupees / p.credits).toFixed(2)} per minute of calls</p>
                  <ul className="mt-6 space-y-2 text-sm">
                    {["All agents and languages", "For calls or lead pages", "Added to this month right away"].map((s) => (
                      <li key={s} className="flex items-center gap-2">
                        <Check className="size-4 text-[var(--lp-warm)]" aria-hidden /> {s}
                      </li>
                    ))}
                  </ul>
                  <Link to={cta} className={cn("lp-btn mt-7 w-full justify-center", popular ? "lp-btn-main" : "lp-btn-ghost")}>
                    Get started
                  </Link>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}

function Faq() {
  const [open, setOpen] = useState<number | null>(0);
  return (
    <section id="faq" className="mx-auto max-w-3xl scroll-mt-16 px-5 py-24">
      <h2 className="text-center text-[clamp(2rem,4vw,3rem)] font-bold tracking-tight" data-reveal>
        Questions, answered
      </h2>
      <div className="mt-10 space-y-3">
        {FAQ.map((f, i) => (
          <div key={f.q} className="lp-card overflow-hidden" data-reveal style={delay(i * 70)}>
            <button type="button" aria-expanded={open === i} onClick={() => setOpen(open === i ? null : i)} className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left font-semibold">
              {f.q}
              <ChevronDown className={cn("size-5 shrink-0 transition-transform", open === i && "rotate-180")} aria-hidden />
            </button>
            <div className={cn("grid transition-all duration-500", open === i ? "grid-rows-[1fr]" : "grid-rows-[0fr]")}>
              <p className="overflow-hidden px-5 text-[var(--lp-muted)]">
                <span className="block pb-4">{f.a}</span>
              </p>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

function FinalCta({ cta }: { cta: string }) {
  return (
    <section className="px-5 pb-24">
      <div className="relative mx-auto max-w-6xl overflow-hidden rounded-[32px] border border-[var(--lp-line)] bg-gradient-to-br from-[var(--lp-cta-1,#2a1950)] via-[var(--lp-cta-2,#1a1033)] to-[var(--lp-cta-3,#3a2310)] px-6 py-16 text-center" data-reveal="zoom">
        <VoiceGlobe className="pointer-events-none absolute -right-24 -bottom-40 size-[420px] opacity-60" />
        <h2 className="relative text-[clamp(2rem,4vw,3.2rem)] font-bold tracking-tight">Your first agent is a minute away.</h2>
        <p className="relative mx-auto mt-4 max-w-xl text-[var(--lp-muted)]">Describe your business, hear it talk, and switch it on. The Vakta assistant helps at every step.</p>
        <Link to={cta} className="lp-btn lp-btn-main relative mt-8">
          Build my agent free <ArrowRight className="size-4" aria-hidden />
        </Link>
      </div>
    </section>
  );
}

export function LandingPage() {
  const { status } = useAuth();
  const signedIn = status === "authenticated";
  const cta = signedIn ? "/" : "/register";
  const root = useRef<HTMLDivElement>(null);
  const bar = useRef<HTMLDivElement>(null);
  useReveal(root);
  useEffect(() => {
    document.title = "Vakta · AI voice agents that call back every lead";
    let raf = 0;
    const on = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        const max = document.documentElement.scrollHeight - window.innerHeight;
        bar.current?.style.setProperty("--p", String(max > 0 ? window.scrollY / max : 0));
      });
    };
    on();
    window.addEventListener("scroll", on, { passive: true });
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("scroll", on);
    };
  }, []);
  return (
    <div ref={root} className="lp min-h-screen">
      <div ref={bar} className="lp-progress" aria-hidden />
      <Nav signedIn={signedIn} />
      <main>
        <Hero cta={cta} />
        <Highlights />
        <CallDemo cta={cta} />
        <Walkthrough cta={cta} />
        <Features />
        <EverythingInside />
        <RulesCheck />
        <Pricing cta={cta} />
        <Faq />
        <FinalCta cta={cta} />
      </main>
      <footer className="border-t border-[var(--lp-line)] px-5 py-10">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 text-sm text-[var(--lp-muted)]">
          <Wordmark className="text-base text-white" />
          <p>Made in India for Indian businesses.</p>
          <div className="flex gap-5">
            <Link to="/login" className="hover:text-white">Sign in</Link>
            <a href="#pricing" className="hover:text-white">Pricing</a>
          </div>
        </div>
      </footer>
    </div>
  );
}
