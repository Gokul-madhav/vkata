import { useQuery } from "@tanstack/react-query";
import {
  ArrowUpRight,
  CircleHelp,
  LogOut,
  Menu,
  Monitor,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Sun,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";

import { getBilling } from "../api/billing";
import { useAuth } from "../auth/AuthProvider";
import { CommandPalette, IconButton, Select, Wordmark, cn, type Command } from "../components/kit";
import { LANGUAGES } from "../i18n";
import { NAV, NAV_ITEMS, oldAppUrl } from "./nav";
import { useIsWidePage } from "./pageWidth";
import { useTheme, type ThemeChoice } from "./theme";

const COLLAPSE_KEY = "vakta-sidebar";

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(COLLAPSE_KEY) === "collapsed";
  } catch {
    return false;
  }
}

const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);

function OrgSwitcher({ collapsed }: { collapsed: boolean }) {
  const { t } = useTranslation();
  const { me, org, selectOrg } = useAuth();
  const navigate = useNavigate();
  if (!me || !org) return null;
  if (collapsed) {
    return (
      <div
        title={org.organization_name}
        className="mx-auto grid size-9 place-items-center rounded-control bg-surface-2 text-xs font-semibold text-muted"
      >
        {org.organization_name.slice(0, 2).toUpperCase()}
      </div>
    );
  }
  return (
    <div className="px-3">
      <label htmlFor="org-switcher" className="sr-only">
        {t("org.label")}
      </label>
      <Select
        id="org-switcher"
        value={org.organization_id}
        onChange={(e) => {
          if (e.target.value === "__new") navigate("/onboarding");
          else {
            selectOrg(e.target.value);
            navigate("/");
          }
        }}
        className="font-medium"
      >
        {me.memberships.map((m) => (
          <option key={m.organization_id} value={m.organization_id}>
            {m.organization_name}
          </option>
        ))}
        <option value="__new">+ {t("org.new")}</option>
      </Select>
    </div>
  );
}

/** Minutes used this month against the plan (real data from GET /billing). */
function UsageCard() {
  const { t } = useTranslation();
  const billing = useQuery({ queryKey: ["billing"], queryFn: getBilling, staleTime: 60_000 });
  if (!billing.data) return null;
  const { minutes, plan, blocked } = billing.data;
  const share = minutes.limit > 0 ? Math.min(1, minutes.used / minutes.limit) : 0;
  return (
    <Link
      to="/billing"
      className="mx-3 block rounded-card border border-line bg-surface p-3 text-xs hover:bg-surface-2"
    >
      <div className="flex items-center justify-between">
        <span className="font-semibold text-ink">{t("usage.title")}</span>
        <span className="text-muted">{t("usage.plan", { plan: plan.name })}</span>
      </div>
      <div
        className="mt-2 h-1.5 overflow-hidden rounded-full bg-surface-2"
        role="progressbar"
        aria-label={t("usage.title")}
        aria-valuemin={0}
        aria-valuemax={minutes.limit}
        aria-valuenow={Math.round(minutes.used)}
      >
        <div
          className={cn("h-full rounded-full", share >= 0.9 ? "bg-bad" : share >= 0.75 ? "bg-hot-dot" : "bg-accent")}
          style={{ width: `${share * 100}%` }}
        />
      </div>
      <div className="mt-1.5 text-muted">
        {t("usage.of", { used: Math.round(minutes.used * 10) / 10, limit: minutes.limit })}
      </div>
      {blocked && <div className="mt-1 font-semibold text-bad">{t("usage.paused")}</div>}
    </Link>
  );
}

function Sidebar({ collapsed, onNavigate }: { collapsed: boolean; onNavigate?: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="flex h-full flex-col gap-4 py-4">
      <div className={cn("flex items-center", collapsed ? "justify-center" : "px-5")}>
        <Link to="/" onClick={onNavigate} className="rounded-control">
          <Wordmark compact={collapsed} className={collapsed ? "text-2xl" : "text-[26px]"} />
        </Link>
      </div>
      <OrgSwitcher collapsed={collapsed} />
      <nav aria-label={t("nav.main")} className="flex-1 space-y-4 overflow-y-auto px-3">
        {NAV.map((g) => (
          <div key={g.label}>
            {!collapsed && (
              <div className="px-2 pb-1 text-[11px] font-semibold tracking-wider text-muted uppercase">{t(g.label)}</div>
            )}
            <ul className="space-y-0.5">
              {g.items.map((item) => {
                const Icon = item.icon;
                const label = t(item.label);
                return (
                  <li key={item.to}>
                    <NavLink
                      to={item.to}
                      end={item.to === "/"}
                      onClick={onNavigate}
                      title={collapsed ? label : undefined}
                      className={({ isActive }) =>
                        cn(
                          "flex items-center gap-2.5 rounded-control px-2 py-1.5 text-sm transition-colors",
                          collapsed && "justify-center",
                          isActive ? "bg-accent-soft font-semibold text-accent" : "text-ink hover:bg-surface-2",
                        )
                      }
                    >
                      <Icon className="size-4 shrink-0" strokeWidth={1.75} aria-hidden />
                      {collapsed ? <span className="sr-only">{label}</span> : <span className="flex-1">{label}</span>}
                    </NavLink>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>
      {!collapsed && <UsageCard />}
    </div>
  );
}

const THEME_ICON: Record<ThemeChoice, typeof Sun> = { system: Monitor, light: Sun, dark: Moon };

export function Shell() {
  const { t, i18n } = useTranslation();
  const { me, logout } = useAuth();
  const { theme, setTheme } = useTheme();
  const navigate = useNavigate();
  const location = useLocation();
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const widePage = useIsWidePage();

  const toggleCollapsed = useCallback(() => {
    setCollapsed((c) => {
      try {
        localStorage.setItem(COLLAPSE_KEY, c ? "open" : "collapsed");
      } catch {
        // storage blocked
      }
      return !c;
    });
  }, []);

  // ⌘K / Ctrl+K opens the command palette from anywhere.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const nextTheme: ThemeChoice = theme === "system" ? "light" : theme === "light" ? "dark" : "system";
  const ThemeIcon = THEME_ICON[theme];

  const commands = useMemo<Command[]>(() => {
    const go = t("palette.goTo");
    const act = t("palette.actions");
    const pages: Command[] = NAV_ITEMS.map((item) => {
      const Icon = item.icon;
      return {
        id: `go-${item.to}`,
        label: t(item.label),
        keywords: item.to,
        group: go,
        icon: <Icon className="size-4" aria-hidden />,
        run: () => navigate(item.to),
      };
    });
    const actions: Command[] = [
      {
        id: "theme",
        label: t("palette.toggleTheme"),
        group: act,
        icon: <Moon className="size-4" aria-hidden />,
        run: () => setTheme(theme === "dark" ? "light" : "dark"),
      },
      ...LANGUAGES.filter((l) => l.code !== i18n.language).map((l) => ({
        id: `lang-${l.code}`,
        label: `${t("top.language")}: ${l.label}`,
        keywords: l.code,
        group: act,
        run: () => void i18n.changeLanguage(l.code),
      })),
      {
        id: "old",
        label: t("palette.openOld"),
        group: act,
        icon: <ArrowUpRight className="size-4" aria-hidden />,
        run: () => window.open(oldAppUrl(location.pathname), "_blank", "noopener"),
      },
    ];
    return [...pages, ...actions];
  }, [t, i18n, navigate, setTheme, theme, location.pathname]);

  return (
    <div className="min-h-dvh bg-bg">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-control focus:bg-surface focus:px-3 focus:py-2"
      >
        Skip to content
      </a>

      {/* Desktop sidebar */}
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-30 hidden border-r border-line bg-surface transition-[width] duration-200 ease-calm lg:block",
          collapsed ? "w-16" : "w-64",
        )}
      >
        <Sidebar collapsed={collapsed} />
      </aside>

      {/* Mobile sidebar */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            type="button"
            aria-label={t("common.close")}
            className="absolute inset-0 bg-black/40"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="absolute inset-y-0 left-0 w-72 border-r border-line bg-surface">
            <IconButton label={t("common.close")} onClick={() => setMobileOpen(false)} className="absolute top-3 right-3">
              <X className="size-4" aria-hidden />
            </IconButton>
            <Sidebar collapsed={false} onNavigate={() => setMobileOpen(false)} />
          </aside>
        </div>
      )}

      <div className={cn("transition-[padding] duration-200 ease-calm", collapsed ? "lg:pl-16" : "lg:pl-64")}>
        <header className="sticky top-0 z-20 flex h-14 items-center gap-2 border-b border-line bg-bg/90 px-4 backdrop-blur lg:px-6">
          <IconButton label={t("nav.menu")} onClick={() => setMobileOpen(true)} className="lg:hidden">
            <Menu className="size-5" aria-hidden />
          </IconButton>
          <IconButton
            label={collapsed ? t("nav.expand") : t("nav.collapse")}
            onClick={toggleCollapsed}
            className="hidden lg:inline-grid"
          >
            {collapsed ? <PanelLeftOpen className="size-4" aria-hidden /> : <PanelLeftClose className="size-4" aria-hidden />}
          </IconButton>

          <button
            type="button"
            onClick={() => setPaletteOpen(true)}
            className="flex h-9 w-full max-w-sm items-center gap-2 rounded-control border border-line bg-surface px-3 text-sm text-muted shadow-card hover:bg-surface-2"
          >
            <Search className="size-4" aria-hidden />
            <span className="flex-1 truncate text-left">{t("top.search")}</span>
            <kbd className="hidden rounded border border-line px-1.5 text-[11px] sm:inline">{isMac ? "⌘K" : "Ctrl K"}</kbd>
          </button>

          <div className="ml-auto flex items-center gap-1">
            <label htmlFor="lang" className="sr-only">
              {t("top.language")}
            </label>
            <select
              id="lang"
              value={i18n.language}
              onChange={(e) => void i18n.changeLanguage(e.target.value)}
              className="h-9 cursor-pointer rounded-control bg-transparent px-2 text-sm text-muted hover:bg-surface-2 hover:text-ink"
            >
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>
                  {l.label}
                </option>
              ))}
            </select>
            <IconButton
              label={`${t("top.theme")}: ${t(`top.theme${theme[0]?.toUpperCase()}${theme.slice(1)}`)}`}
              onClick={() => setTheme(nextTheme)}
            >
              <ThemeIcon className="size-4" aria-hidden />
            </IconButton>
            <Link
              to="/phases"
              aria-label={t("top.help")}
              title={t("top.help")}
              className="inline-grid size-9 place-items-center rounded-control text-muted hover:bg-surface-2 hover:text-ink"
            >
              <CircleHelp className="size-4" aria-hidden />
            </Link>
            <a
              href={oldAppUrl(location.pathname)}
              className="hidden h-9 items-center gap-1 rounded-control px-2.5 text-sm text-muted hover:bg-surface-2 hover:text-ink md:inline-flex"
            >
              {t("top.oldApp")}
              <ArrowUpRight className="size-3.5" aria-hidden />
            </a>
            <div className="mx-1 hidden h-6 w-px bg-line sm:block" />
            <span className="hidden max-w-40 truncate text-sm text-muted sm:inline" title={me?.user.email}>
              {me?.user.full_name}
            </span>
            <IconButton label={t("top.signOut")} onClick={() => void logout()}>
              <LogOut className="size-4" aria-hidden />
            </IconButton>
          </div>
        </header>

        <main id="main" className={cn("mx-auto px-4 py-8 lg:px-8", widePage ? "max-w-[1800px]" : "max-w-6xl")}>
          <Outlet />
        </main>
      </div>

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} commands={commands} />
    </div>
  );
}
