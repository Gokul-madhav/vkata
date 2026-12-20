/** The hands-on parts of the landing page: a sample call you steer, a tour of everything
 * inside, the before-every-call rules check, and the plan finder. All of it runs in the
 * browser; nothing is sent anywhere. */
import { ArrowRight, Ban, Bot, Check, PhoneCall, PhoneIncoming, RotateCcw, X } from "lucide-react";
import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode } from "react";
import { Link } from "react-router";

import { cn } from "../../components/kit";
import { GREETINGS, INBOUND_ADDON, INSIDE, PLANS, SCENARIOS, type Interest, type Scenario, type Turn } from "./details";

const H2 = "text-[clamp(2rem,4vw,3rem)] leading-tight font-bold tracking-tight";
const inr = (n: number) => `₹${n.toLocaleString("en-IN")}`;

function Chip({ on, onClick, children }: { on: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" aria-pressed={on} onClick={onClick} className={cn("lp-chip", on && "on")}>
      {children}
    </button>
  );
}

/* ---------- 1. sample call ---------- */

export function CallDemo({ cta }: { cta: string }) {
  const [scenario, setScenario] = useState<Scenario>(SCENARIOS[0]);
  const [lang, setLang] = useState<(typeof GREETINGS)[number]>(GREETINGS[0]);
  const [run, setRun] = useState(0);
  return (
    <section id="demo" className="mx-auto max-w-6xl scroll-mt-16 px-5 py-24">
      <div className="max-w-2xl">
        <h2 className={H2} data-reveal>
          Be the customer for a minute
        </h2>
        <p className="mt-4 text-lg text-[var(--lp-muted)]" data-reveal>
          Pick a business and a language, then ask the agent something. Watch the notes fill in as you talk.
        </p>
      </div>
      <div className="mt-8 flex flex-wrap gap-x-10 gap-y-5" data-reveal>
        <div role="group" aria-label="Business" className="flex flex-wrap gap-2">
          {SCENARIOS.map((s) => (
            <Chip key={s.id} on={s.id === scenario.id} onClick={() => setScenario(s)}>
              {s.label}
            </Chip>
          ))}
        </div>
        <div role="group" aria-label="Greeting language" className="flex flex-wrap gap-2">
          {GREETINGS.map((g) => (
            <Chip key={g.code} on={g.code === lang.code} onClick={() => setLang(g)}>
              <span lang={g.code}>{g.label}</span>
            </Chip>
          ))}
        </div>
      </div>
      {/* a new key starts a fresh call */}
      <DemoCall key={`${scenario.id}-${lang.code}-${run}`} scenario={scenario} lang={lang} cta={cta} onRestart={() => setRun((r) => r + 1)} />
      <p className="mt-4 text-sm text-[var(--lp-muted)]">
        A written sample with made-up businesses. The greeting is in the language you pick; the rest is in English so it&apos;s easy to follow.
      </p>
    </section>
  );
}

const RANK: Record<Interest, number> = { medium: 1, high: 2 };

function DemoCall({ scenario, lang, cta, onRestart }: { scenario: Scenario; lang: (typeof GREETINGS)[number]; cta: string; onRestart: () => void }) {
  const [asked, setAsked] = useState<Turn[]>([]);
  const [thinking, setThinking] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  const log = useRef<HTMLDivElement>(null);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  useEffect(() => {
    // Keep the newest line in view inside the call, without moving the page.
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [asked, thinking]);

  const ask = (turn: Turn) => {
    setAsked((a) => [...a, turn]);
    setThinking(true);
    timer.current = window.setTimeout(() => setThinking(false), 1100);
  };
  const answered = thinking ? asked.slice(0, -1) : asked;
  const top = answered.reduce<Turn | null>((best, t) => (!best || RANK[t.interest] >= RANK[best.interest] ? t : best), null);
  const done = answered.length === scenario.turns.length;

  return (
    <div className="mt-8 grid gap-5 lg:grid-cols-[1.35fr_1fr]">
      <div className="lp-card flex min-w-0 flex-col overflow-hidden">
        <div className="flex items-center gap-3 border-b border-[var(--lp-line)] px-5 py-4">
          <span className="grid size-11 shrink-0 place-items-center rounded-full bg-gradient-to-br from-[var(--lp-cool)] to-[var(--lp-warm)]">
            <Bot className="size-5 text-[var(--lp-on)]" aria-hidden />
          </span>
          <div className="min-w-0 flex-1">
            <p className="font-semibold">
              {scenario.agent}, {scenario.business}
            </p>
            <p className="text-sm text-[var(--lp-muted)]">{done ? "Call finished" : thinking ? "Listening…" : "On call"}</p>
          </div>
          <div className={cn("lp-wave", (thinking || done) && "lp-quiet")} aria-hidden>
            {Array.from({ length: 16 }, (_, i) => (
              <i key={i} style={{ animationDelay: `${(i * 97) % 900}ms` }} />
            ))}
          </div>
        </div>
        <div ref={log} aria-live="polite" className="flex h-[340px] flex-col gap-3 overflow-y-auto p-5">
          <p lang={lang.code} className="lp-bubble lp-say">
            {lang.text.replace("{agent}", scenario.agent).replace("{business}", scenario.business)}
          </p>
          {asked.map((t, k) => (
            <div key={t.ask} className="contents">
              <p className="lp-bubble lp-say me">{t.ask}</p>
              {thinking && k === asked.length - 1 ? (
                <p className="lp-bubble lp-say lp-dots">
                  <i /> <i /> <i />
                </p>
              ) : (
                <p className="lp-bubble lp-say">{t.reply}</p>
              )}
            </div>
          ))}
        </div>
        <div className="flex min-h-[76px] flex-wrap items-center gap-2 border-t border-[var(--lp-line)] px-5 py-4">
          {done ? (
            <>
              <Link to={cta} className="lp-btn lp-btn-main py-2.5 text-sm">
                Build one for my business <ArrowRight className="size-4" aria-hidden />
              </Link>
              <button type="button" onClick={onRestart} className="lp-btn lp-btn-ghost py-2.5 text-sm">
                <RotateCcw className="size-4" aria-hidden /> Call again
              </button>
            </>
          ) : (
            scenario.turns.map(
              (t) =>
                !asked.includes(t) && (
                  <button key={t.ask} type="button" disabled={thinking} onClick={() => ask(t)} className="lp-chip lp-ask">
                    {t.ask}
                  </button>
                ),
            )
          )}
        </div>
      </div>

      <div className="lp-card flex flex-col p-6">
        <p className="font-semibold">What your team sees</p>
        <div className="mt-6">
          <div className="flex justify-between text-sm">
            <span className="text-[var(--lp-muted)]">Buying interest</span>
            <span className="font-semibold">{top ? { medium: "Medium", high: "High" }[top.interest] : "Not known yet"}</span>
          </div>
          <div className="mt-2 h-2.5 overflow-hidden rounded-full bg-white/10">
            <div className="lp-meter h-full rounded-full" style={{ transform: `scaleX(${top ? RANK[top.interest] / 2 : 0})` }} />
          </div>
        </div>
        <p className="mt-7 text-sm text-[var(--lp-muted)]">Notes from the call</p>
        <ul className="mt-2 mb-6 min-h-[104px] space-y-2">
          {answered.length === 0 && <li className="text-white/60">Ask a question and notes appear here.</li>}
          {answered.map((t) => (
            <li key={t.note} className="lp-bubble flex items-start gap-2">
              <Check className="mt-1 size-4 shrink-0 text-emerald-300" aria-hidden /> {t.note}
            </li>
          ))}
        </ul>
        <div className="mt-auto rounded-2xl bg-white/5 p-4">
          <p className="text-sm text-[var(--lp-muted)]">Follow-up for your team</p>
          <p key={top?.next ?? "none"} className="lp-bubble mt-1 font-semibold">
            {top?.next ?? "Nothing yet"}
          </p>
        </div>
      </div>
    </div>
  );
}

/* ---------- 2. everything inside ---------- */

export function EverythingInside() {
  const [tab, setTab] = useState(0);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const onKey = (e: KeyboardEvent) => {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const n = (tab + step + INSIDE.length) % INSIDE.length;
    setTab(n);
    tabs.current[n]?.focus();
  };
  const area = INSIDE[tab] ?? INSIDE[0];
  return (
    <section id="inside" className="mx-auto max-w-6xl scroll-mt-16 px-5 py-24">
      <h2 className={H2} data-reveal>
        Everything inside Vakta
      </h2>
      <div role="tablist" aria-label="Product areas" onKeyDown={onKey} className="mt-8 flex flex-wrap gap-2" data-reveal>
        {INSIDE.map((a, i) => (
          <button
            key={a.tag}
            ref={(el) => {
              tabs.current[i] = el;
            }}
            type="button"
            role="tab"
            id={`inside-tab-${i}`}
            aria-selected={i === tab}
            aria-controls="inside-panel"
            tabIndex={i === tab ? 0 : -1}
            onClick={() => setTab(i)}
            className={cn("lp-chip", i === tab && "on")}
          >
            {a.tag}
          </button>
        ))}
      </div>
      <div id="inside-panel" role="tabpanel" aria-labelledby={`inside-tab-${tab}`} className="lp-card mt-5 p-6 sm:p-10">
        <div key={tab}>
          <h3 className="lp-bubble text-2xl font-bold">{area.title}</h3>
          <dl className="mt-8 grid gap-x-10 gap-y-7 sm:grid-cols-2 lg:grid-cols-3">
            {area.items.map(([name, text], k) => (
              <div key={name} className="lp-bubble border-t border-[var(--lp-line)] pt-4" style={{ animationDelay: `${k * 60}ms` }}>
                <dt className="font-semibold">{name}</dt>
                <dd className="mt-1 text-[var(--lp-muted)]">{text}</dd>
              </div>
            ))}
          </dl>
        </div>
      </div>
    </section>
  );
}

/* ---------- 3. rules check ---------- */

const clock = (h: number) => `${h % 12 === 0 ? 12 : h % 12}:00 ${h < 12 ? "am" : "pm"}`;

function Toggle({ on, onChange, label, hint }: { on: boolean; onChange: (v: boolean) => void; label: string; hint: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} onClick={() => onChange(!on)} className="flex w-full items-center gap-4 py-4 text-left">
      <span className="flex-1">
        <span className="block font-semibold">{label}</span>
        <span className="block text-sm text-[var(--lp-muted)]">{hint}</span>
      </span>
      <span className={cn("lp-switch", on && "on")} aria-hidden />
    </button>
  );
}

export function RulesCheck() {
  const [kyc, setKyc] = useState(true);
  const [consent, setConsent] = useState(true);
  const [optOut, setOptOut] = useState(false);
  const [hour, setHour] = useState(11);
  const checks = [
    { ok: kyc, yes: "Business is approved", no: "Business isn't approved yet" },
    { ok: consent, yes: "This person agreed to be called", no: "No consent from this person" },
    { ok: !optOut, yes: "Not on the do-not-call list", no: "This person asked not to be called" },
    { ok: hour >= 9 && hour < 21, yes: "Inside calling hours (9 am to 9 pm)", no: "Outside calling hours (9 am to 9 pm)" },
  ];
  const go = checks.every((c) => c.ok);
  return (
    <section id="rules" className="scroll-mt-16 border-y border-[var(--lp-line)] bg-white/[0.02]">
      <div className="mx-auto grid max-w-6xl items-center gap-12 px-5 py-24 lg:grid-cols-2">
        <div>
          <h2 className={H2} data-reveal>
            Try to make it break the rules
          </h2>
          <p className="mt-4 text-lg text-[var(--lp-muted)]" data-reveal>
            India has strict rules for automated calls. Vakta checks them before every campaign and lead call. Change anything below and see what happens.
          </p>
          {/* phones: the result card is below the switches, so keep the answer in view */}
          <p aria-hidden className={cn("lp-verdict sticky top-20 z-10 mt-6 flex items-center gap-2 rounded-full border px-5 py-3 font-semibold backdrop-blur-xl lg:hidden", !go && "stop")}>
            {go ? <PhoneCall className="size-4 text-[var(--v-c)]" /> : <Ban className="size-4 text-[var(--v-c)]" />}
            {go ? "Calling now" : "Call blocked"}
          </p>
          <div className="mt-6 divide-y divide-[var(--lp-line)]">
            <Toggle on={kyc} onChange={setKyc} label="Business approved" hint="Your KYC has been checked" />
            <Toggle on={consent} onChange={setConsent} label="Person gave consent" hint="For example, by ticking the box on your lead page" />
            <Toggle on={optOut} onChange={setOptOut} label="Person said “don't call me”" hint="The agent saves this when someone says it on a call" />
            <label className="block py-4">
              <span className="flex justify-between font-semibold">
                Time of the call <span className="text-[var(--lp-warm)]">{clock(hour)}</span>
              </span>
              <input
                type="range"
                min={0}
                max={23}
                value={hour}
                aria-valuetext={clock(hour)}
                onChange={(e) => setHour(Number(e.target.value))}
                className="lp-range mt-4"
                style={{ "--v": `${(hour / 23) * 100}%` } as CSSProperties}
              />
            </label>
          </div>
        </div>
        <div className={cn("lp-card lp-verdict p-8", !go && "stop")}>
          <div role="status">
            <div key={String(go)} className="lp-bubble flex items-center gap-5">
              <span className="relative grid size-16 shrink-0 place-items-center rounded-full bg-[var(--v-c)] text-[#0b0716]">
                {go && <span className="lp-ring" aria-hidden />}
                {go ? <PhoneCall className="size-7" aria-hidden /> : <Ban className="size-7" aria-hidden />}
              </span>
              <div>
                <p className="text-2xl font-bold">{go ? "Calling now" : "Call blocked"}</p>
                <p className="text-[var(--lp-muted)]">{go ? "Every check passed." : "The phone never rings."}</p>
              </div>
            </div>
          </div>
          <ul className="mt-8 space-y-4">
            {checks.map((c) => (
              <li key={c.yes} className={cn("flex items-start gap-3", !c.ok && "font-semibold")}>
                {c.ok ? <Check className="mt-0.5 size-5 shrink-0 text-emerald-300" aria-hidden /> : <X className="mt-0.5 size-5 shrink-0 text-[#ff8f86]" aria-hidden />}
                {c.ok ? c.yes : c.no}
              </li>
            ))}
          </ul>
          <p className="mt-8 border-t border-[var(--lp-line)] pt-5 text-sm text-[var(--lp-muted)]">
            Your calling number and its telecom (DLT) registration are checked too.
          </p>
        </div>
      </div>
    </section>
  );
}

/* ---------- 4. plan finder ---------- */

const WORK_DAYS = 26;

function Slider({ label, value, shown, min, max, step, onChange }: { label: string; value: number; shown: string; min: number; max: number; step: number; onChange: (n: number) => void }) {
  return (
    <label className="block">
      <span className="flex justify-between gap-4">
        {label} <b>{shown}</b>
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        aria-valuetext={shown}
        onChange={(e) => onChange(Number(e.target.value))}
        className="lp-range mt-4"
        style={{ "--v": `${((value - min) / (max - min)) * 100}%` } as CSSProperties}
      />
    </label>
  );
}

export function PlanFinder({ cta }: { cta: string }) {
  const [calls, setCalls] = useState(15);
  const [mins, setMins] = useState(2);
  const [inbound, setInbound] = useState(false);
  const need = calls * mins * WORK_DAYS;
  const fit = PLANS.find((p) => p.minutes >= need) ?? PLANS[2];
  const extra = Math.max(0, need - fit.minutes);
  return (
    <div className="mt-12 text-left">
      <div className="lp-card grid gap-8 p-6 sm:p-8 md:grid-cols-[1.3fr_1fr]" data-reveal>
        <div className="space-y-7">
          <Slider label="Calls a day" value={calls} shown={String(calls)} min={1} max={100} step={1} onChange={setCalls} />
          <Slider label="Average call length" value={mins} shown={`${mins} min`} min={1} max={6} step={0.5} onChange={setMins} />
          <button type="button" role="switch" aria-checked={inbound} onClick={() => setInbound(!inbound)} className="flex w-full items-center gap-3 text-left">
            <PhoneIncoming className="size-5 shrink-0 text-[var(--lp-warm)]" aria-hidden />
            <span className="flex-1">
              Answer my incoming calls too{" "}
              <span className="text-[var(--lp-muted)]">
                ({inr(INBOUND_ADDON.rupees)} for {INBOUND_ADDON.days} days)
              </span>
            </span>
            <span className={cn("lp-switch", inbound && "on")} aria-hidden />
          </button>
        </div>
        <div className="flex flex-col justify-center md:border-l md:border-[var(--lp-line)] md:pl-8" aria-live="polite">
          <p className="text-[var(--lp-muted)]">
            About <b className="text-white">{need.toLocaleString("en-IN")} minutes</b> a month, over {WORK_DAYS} days
          </p>
          <p className="mt-3 text-4xl font-bold">
            {inr(fit.rupees + (inbound ? INBOUND_ADDON.rupees : 0))}
            <span className="text-base font-normal text-[var(--lp-muted)]"> a month</span>
          </p>
          <p className="mt-2">{`${fit.name} plan${inbound ? " + Incoming calls" : ""}`}</p>
          {extra > 0 && <p className="mt-2 text-sm text-[var(--lp-muted)]">{`Plus credit packs for the other ${extra.toLocaleString("en-IN")} minutes.`}</p>}
        </div>
      </div>
      <div className="mt-8 grid gap-5 md:grid-cols-3">
        {PLANS.map((p) => (
          <div key={p.code} className={cn("lp-card lp-plan flex flex-col p-7", p.code === fit.code && "fit")}>
            <p className="flex h-7 items-center justify-between text-lg font-semibold">
              {p.name}
              {p.code === fit.code && <span className="rounded-full bg-[var(--lp-warm)] px-3 py-1 text-xs text-[#1b1005]">Fits you</span>}
            </p>
            <p className="mt-3 text-4xl font-bold">{p.rupees ? inr(p.rupees) : "Free"}</p>
            <p className="mt-1 text-sm text-[var(--lp-muted)]">{p.rupees ? "a month" : "to get started"}</p>
            <ul className="mt-6 mb-7 space-y-2 text-sm">
              {[p.rupees ? `${p.minutes.toLocaleString("en-IN")} minutes a month` : `${p.minutes} free credits, one time`, `${p.calls} calls at the same time`, `${p.agents} ${p.agents === 1 ? "agent" : "agents"}`, `${p.seats} team members`].map((s) => (
                <li key={s} className="flex items-center gap-2">
                  <Check className="size-4 text-[var(--lp-warm)]" aria-hidden /> {s}
                </li>
              ))}
            </ul>
            <Link to={cta} className={cn("lp-btn mt-auto w-full justify-center", p.code === fit.code ? "lp-btn-main" : "lp-btn-ghost")}>
              Start free
            </Link>
          </div>
        ))}
      </div>
    </div>
  );
}
