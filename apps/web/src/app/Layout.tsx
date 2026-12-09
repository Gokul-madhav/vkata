import { useState } from "react";
import { Link, NavLink, Outlet, ScrollRestoration, useLocation, useNavigate } from "react-router";

import { resendVerification } from "../api/auth";
import { errorLines } from "../api/client";
import { useAuth } from "../auth/AuthProvider";
import { Icon, type IconName } from "../components/ui/Icon";
import { useTheme, type ThemeChoice } from "./theme";

interface NavItem {
  to: string;
  label: string;
  icon: IconName;
  end?: boolean;
  /** Set for screens a later phase builds: shown with a "Phase N" tag. */
  soon?: string;
}

/** Every screen of the product, built or not; unbuilt ones say which phase brings them. */
const NAV: { group: string; items: NavItem[] }[] = [
  {
    group: "",
    items: [
      { to: "/", label: "Home", icon: "home", end: true },
      { to: "/analytics", label: "Analytics", icon: "chart" },
    ],
  },
  {
    group: "Build",
    items: [
      { to: "/agents", label: "AI agents", icon: "bot" },
      { to: "/knowledge", label: "Knowledge base", icon: "book" },
    ],
  },
  {
    group: "Calling",
    items: [
      { to: "/contacts", label: "Contacts", icon: "users" },
      { to: "/campaigns", label: "Campaigns", icon: "megaphone" },
      { to: "/calls", label: "Calls", icon: "phone" },
      { to: "/followups", label: "Follow-ups", icon: "inbox" },
    ],
  },
  {
    group: "Settings",
    items: [
      { to: "/settings/team", label: "Team", icon: "team" },
      { to: "/settings/org", label: "Organization", icon: "building" },
      { to: "/settings/compliance", label: "Compliance", icon: "shield" },
      { to: "/integrations", label: "Integrations", icon: "plug" },
      { to: "/billing", label: "Billing & usage", icon: "card" },
    ],
  },
  {
    group: "Project",
    items: [
      { to: "/phases", label: "Test by phase", icon: "checklist" },
      { to: "/status", label: "System status", icon: "activity" },
    ],
  },
];

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? (parts[parts.length - 1]?.[0] ?? "") : "")).toUpperCase() || "?";
}

function Brand() {
  return (
    <Link to="/" className="flex items-center gap-2.5 rounded-lg focus-visible:outline-2 focus-visible:outline-accent">
      <span className="grid size-8 place-items-center rounded-lg bg-accent text-sm font-bold text-accent-ink shadow-sm">
        v
      </span>
      <span className="leading-tight">
        <span className="block text-[15px] font-semibold tracking-tight">vkata</span>
        <span className="block text-[11px] text-muted">AI calling platform</span>
      </span>
    </Link>
  );
}

function OrgSwitcher() {
  const { me, org, selectOrg } = useAuth();
  const navigate = useNavigate();
  if (!me || !org) return null;
  return (
    <div className="px-3">
      <label htmlFor="org-switcher" className="sr-only">
        Organization
      </label>
      <div className="relative">
        <span
          aria-hidden
          className="pointer-events-none absolute top-1/2 left-2.5 grid size-6 -translate-y-1/2 place-items-center rounded-md bg-surface-2 text-[11px] font-semibold text-muted"
        >
          {initials(org.organization_name)}
        </span>
        <select
          id="org-switcher"
          value={org.organization_id}
          onChange={(e) => {
            if (e.target.value === "__new") navigate("/onboarding");
            else {
              selectOrg(e.target.value);
              navigate("/");
            }
          }}
          className="h-10 w-full cursor-pointer rounded-lg border border-line bg-surface pr-2 pl-10 text-sm font-medium shadow-xs hover:bg-surface-2"
        >
          {me.memberships.map((m) => (
            <option key={m.organization_id} value={m.organization_id}>
              {m.organization_name} ({m.role})
            </option>
          ))}
          <option value="__new">+ New organization…</option>
        </select>
      </div>
    </div>
  );
}

const THEMES: { value: ThemeChoice; label: string; icon: IconName }[] = [
  { value: "system", label: "System", icon: "monitor" },
  { value: "light", label: "Light", icon: "sun" },
  { value: "dark", label: "Dark", icon: "moon" },
];

function ThemeSwitch() {
  const { theme, setTheme } = useTheme();
  return (
    <div role="radiogroup" aria-label="Theme" className="flex rounded-lg bg-surface-2 p-0.5 text-xs">
      {THEMES.map((t) => (
        <button
          key={t.value}
          type="button"
          role="radio"
          aria-checked={theme === t.value}
          title={`${t.label} theme`}
          onClick={() => setTheme(t.value)}
          className={`flex flex-1 items-center justify-center gap-1.5 rounded-md px-2 py-1 font-medium transition ${
            theme === t.value ? "bg-surface text-ink shadow-xs" : "text-muted hover:text-ink"
          }`}
        >
          <Icon name={t.icon} className="size-3.5" />
          {t.label}
        </button>
      ))}
    </div>
  );
}

function UserBox() {
  const { me, logout } = useAuth();
  const navigate = useNavigate();
  if (!me) return null;
  return (
    <div className="flex items-center gap-2.5 px-3 py-3">
      <span
        aria-hidden
        className="grid size-8 shrink-0 place-items-center rounded-full bg-accent/15 text-xs font-semibold text-accent"
      >
        {initials(me.user.full_name)}
      </span>
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium">{me.user.full_name}</p>
        <p className="truncate text-xs text-muted">{me.user.email}</p>
      </div>
      <button
        type="button"
        title="Sign out"
        onClick={() => void logout().then(() => navigate("/login", { replace: true }))}
        className="flex shrink-0 items-center gap-1 rounded-md px-2 py-1.5 text-xs font-medium text-muted hover:bg-surface-2 hover:text-ink"
      >
        <Icon name="logout" className="size-3.5" />
        Sign out
      </button>
    </div>
  );
}

function VerifyBanner() {
  const { me } = useAuth();
  const [state, setState] = useState<"idle" | "sending" | "sent" | string>("idle");
  if (!me || me.user.email_verified) return null;
  async function resend() {
    setState("sending");
    try {
      await resendVerification();
      setState("sent");
    } catch (e) {
      setState(errorLines(e)[0] ?? "Could not send");
    }
  }
  return (
    <div role="status" className="border-b border-warn/30 bg-warn-bg px-4 py-2.5 text-sm text-warn md:px-8">
      Please confirm your email address ({me.user.email}). Some actions, like inviting people, need it.{" "}
      {state === "sent" ? (
        <strong>Sent. Check your inbox.</strong>
      ) : (
        <button
          type="button"
          onClick={() => void resend()}
          disabled={state === "sending"}
          className="font-semibold underline"
        >
          {state === "sending" ? "Sending…" : "Resend email"}
        </button>
      )}
      {state !== "idle" && state !== "sending" && state !== "sent" && <span className="ml-2">{state}</span>}
    </div>
  );
}

function Nav({ onNavigate }: { onNavigate: () => void }) {
  return (
    <nav aria-label="Main" className="flex flex-col gap-4 px-3 py-4">
      {NAV.map((section) => (
        <div key={section.group || "top"} className="flex flex-col gap-0.5">
          {section.group && (
            <p className="px-2.5 pb-1 text-[11px] font-semibold tracking-wider text-muted/80 uppercase">
              {section.group}
            </p>
          )}
          {section.items.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              onClick={onNavigate}
              className={({ isActive }) =>
                `group relative flex items-center gap-2.5 rounded-lg px-2.5 py-[7px] text-sm font-medium transition ${
                  isActive
                    ? "bg-accent/10 text-accent"
                    : item.soon
                      ? "text-muted/70 hover:bg-surface-2 hover:text-ink"
                      : "text-muted hover:bg-surface-2 hover:text-ink"
                }`
              }
            >
              <Icon name={item.icon} className="size-[18px]" />
              <span className="flex-1 truncate">{item.label}</span>
              {item.soon && (
                <span
                  className="rounded border border-line px-1.5 text-[10px] font-semibold"
                  title={`Not built yet: arrives in Phase ${item.soon}`}
                >
                  P{item.soon}
                </span>
              )}
            </NavLink>
          ))}
        </div>
      ))}
    </nav>
  );
}

export function Layout() {
  const location = useLocation();
  // The mobile drawer remembers the page it was opened on, so it closes itself when the page changes.
  const [openOn, setOpenOn] = useState<string | null>(null);
  const open = openOn === location.pathname;
  const setOpen = (next: boolean | ((o: boolean) => boolean)) => {
    const value = typeof next === "function" ? next(open) : next;
    setOpenOn(value ? location.pathname : null);
  };

  return (
    <div className="min-h-dvh lg:pl-64">
      <ScrollRestoration />
      {/* Mobile top bar */}
      <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-line bg-surface/95 px-4 backdrop-blur lg:hidden">
        <Brand />
        <button
          type="button"
          aria-expanded={open}
          aria-controls="sidebar"
          aria-label={open ? "Close menu" : "Open menu"}
          onClick={() => setOpen((o) => !o)}
          className="grid size-9 place-items-center rounded-lg border border-line text-muted hover:bg-surface-2 hover:text-ink"
        >
          <Icon name={open ? "x" : "menu"} className="size-5" />
        </button>
      </header>

      {open && (
        <div aria-hidden className="fixed inset-0 z-30 bg-black/30 lg:hidden" onClick={() => setOpen(false)} />
      )}

      <aside
        id="sidebar"
        className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-line bg-surface transition-transform lg:translate-x-0 ${
          open ? "translate-x-0 shadow-xl" : "-translate-x-full max-lg:invisible"
        }`}
      >
        <div className="flex h-16 shrink-0 items-center px-5">
          <Brand />
        </div>
        <OrgSwitcher />
        <div className="min-h-0 flex-1 overflow-y-auto">
          <Nav onNavigate={() => setOpen(false)} />
        </div>
        <div className="shrink-0 border-t border-line">
          <div className="px-3 pt-3">
            <ThemeSwitch />
          </div>
          <UserBox />
        </div>
      </aside>

      <div className="min-w-0">
        <VerifyBanner />
        <main className="mx-auto w-full max-w-7xl px-4 py-6 sm:px-6 lg:px-10 lg:py-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
