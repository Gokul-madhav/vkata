import { useQuery } from "@tanstack/react-query";
import { Assistant } from "./Assistant";
import {
  BookOpen,
  ChevronDown,
  ChevronsUpDown,
  Compass,
  LogOut,
  Menu,
  Monitor,
  Moon,
  PanelLeft,
  Plus,
  Search,
  Sun,
  X,
} from "lucide-react";
import { useCallback, useLayoutEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";

import { listAgents } from "../api/agents";
import { atLeast } from "../api/auth";
import { getBilling } from "../api/billing";
import { useAuth } from "../auth/AuthProvider";
import { CommandPalette, DropdownMenu, IconButton, Wordmark, cn, type Command } from "../components/kit";
import { LANGUAGES } from "../i18n";
import { num } from "../lib/format";
import { ADMIN_GROUP, HOME, NAV, NAV_ITEMS, type NavItem } from "./nav";
import { useIsWidePage } from "./pageWidth";
import { SetupGuide } from "./SetupGuide";
import { useTheme, type ThemeChoice } from "./theme";
import { TourProvider, useTourApi } from "./tour";

const COLLAPSE_KEY = "vakta-sidebar";

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(COLLAPSE_KEY) === "collapsed";
  } catch {
    return false;
  }
}

const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);

function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "")).toUpperCase() || "?";
}

/** The workspace card at the top of the sidebar: switch organization, or sign out. */
function OrgCard({ collapsed }: { collapsed: boolean }) {
  const { t } = useTranslation();
  const { me, org, selectOrg, logout } = useAuth();
  const navigate = useNavigate();
  if (!me || !org) return null;
  const badge = (
    <span className="grid size-9 shrink-0 place-items-center rounded-[10px] bg-ink text-[13px] font-semibold text-bg">
      {initials(org.organization_name)}
    </span>
  );
  return (
    <DropdownMenu
      label={t("org.label")}
      align="start"
      className="block"
      triggerClassName={cn(
        "flex w-full items-center gap-3 rounded-card border border-line bg-surface text-left shadow-card transition-colors hover:bg-surface-2",
        collapsed ? "justify-center border-transparent bg-transparent p-1 shadow-none" : "p-2",
      )}
      trigger={
        collapsed ? (
          badge
        ) : (
          <>
            {badge}
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-semibold">{org.organization_name}</span>
              <span className="block truncate text-xs text-muted">{me.user.email}</span>
            </span>
            <ChevronsUpDown className="size-4 shrink-0 text-muted" aria-hidden />
          </>
        )
      }
      items={[
        ...me.memberships.map((m) => ({
          key: m.organization_id,
          label: m.organization_name,
          checked: m.organization_id === org.organization_id,
          onSelect: () => {
            selectOrg(m.organization_id);
            navigate("/");
          },
        })),
        { key: "new", label: `+ ${t("org.new")}`, onSelect: () => navigate("/onboarding") },
        { key: "out", label: t("top.signOut"), icon: <LogOut className="size-4" aria-hidden />, onSelect: () => void logout() },
      ]}
    />
  );
}

/** Minutes left this month, from GET /billing. */
function MinutesCard() {
  const { t } = useTranslation();
  const { org } = useAuth();
  const canBuy = org ? atLeast(org.role, "admin") : false;
  const billing = useQuery({ queryKey: ["billing"], queryFn: getBilling, staleTime: 60_000 });
  if (!billing.data) return null;
  const { minutes, plan, blocked } = billing.data;
  const share = minutes.limit > 0 ? Math.min(1, minutes.used / minutes.limit) : 0;
  const left = Math.max(0, minutes.limit - minutes.used);
  return (
    <div data-tour="credits" className="rounded-card border border-line bg-surface p-3.5 shadow-card">
      <div className="flex items-center justify-between">
        <span className="vk-eyebrow">{t("usage.left")}</span>
        <span className="text-xs text-muted">{t("usage.plan", { plan: plan.name })}</span>
      </div>
      <div className="mt-1.5 text-[26px] leading-none font-semibold tracking-tight">{num(left, 1)}</div>
      <div
        className="mt-2.5 h-1.5 overflow-hidden rounded-full bg-surface-2"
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
      <div className="mt-1.5 text-xs text-muted">
        {t("usage.of", { used: num(minutes.used, 1), limit: num(minutes.limit) })}
      </div>
      {blocked && <div className="mt-1 text-xs font-semibold text-bad">{t("usage.paused")}</div>}
      <Link
        to="/billing?tab=plans"
        className="mt-3 flex h-9 items-center justify-center gap-1.5 rounded-control border border-line text-sm font-medium hover:bg-surface-2"
      >
        {canBuy && <Plus className="size-4" aria-hidden />}
        {canBuy ? t("usage.add") : t("billing.seePlans")}
      </Link>
    </div>
  );
}

function itemClass(isActive: boolean, collapsed: boolean) {
  return cn(
    "flex items-center gap-3 rounded-control px-2.5 py-2 text-[14px] transition-colors",
    collapsed && "justify-center px-0",
    isActive
      ? "bg-surface font-medium text-ink shadow-card ring-1 ring-line [&_svg]:text-accent"
      : "text-ink/80 hover:bg-surface/70 hover:text-ink",
  );
}

function NavRow({ item, collapsed, onNavigate, end }: { item: NavItem; collapsed: boolean; onNavigate?: () => void; end?: boolean }) {
  const { t } = useTranslation();
  const Icon = item.icon;
  const label = t(item.label);
  return (
    <NavLink
      to={item.to}
      end={end}
      onClick={onNavigate}
      title={collapsed ? label : undefined}
      className={({ isActive }) => itemClass(isActive, collapsed)}
    >
      <Icon className="size-[18px] shrink-0 text-muted" strokeWidth={1.75} aria-hidden />
      {collapsed ? <span className="sr-only">{label}</span> : <span className="flex-1 truncate">{label}</span>}
    </NavLink>
  );
}

/** "Your agents" with a count and the agents listed under it, like files in a folder. */
function AgentsRow({ item, collapsed, onNavigate }: { item: NavItem; collapsed: boolean; onNavigate?: () => void }) {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  const agents = useQuery({ queryKey: ["agents"], queryFn: listAgents, staleTime: 60_000 });
  const [open, setOpen] = useState(true);
  const list = agents.data?.items ?? [];
  if (collapsed || list.length === 0) return <NavRow item={item} collapsed={collapsed} onNavigate={onNavigate} end />;
  const Icon = item.icon;
  return (
    <>
      <div className="flex items-center">
        <NavLink to={item.to} end onClick={onNavigate} className={({ isActive }) => cn(itemClass(isActive, false), "flex-1")}>
          <Icon className="size-[18px] shrink-0 text-muted" strokeWidth={1.75} aria-hidden />
          <span className="flex-1 truncate">{t(item.label)}</span>
          <span className="text-xs text-muted tabular-nums">{list.length}</span>
        </NavLink>
        <button
          type="button"
          aria-expanded={open}
          aria-label={open ? t("nav.hideAgents") : t("nav.showAgents")}
          onClick={() => setOpen((o) => !o)}
          className="grid size-8 place-items-center rounded-control text-muted hover:bg-surface/70 hover:text-ink"
        >
          <ChevronDown className={cn("size-4 transition-transform", !open && "-rotate-90")} aria-hidden />
        </button>
      </div>
      {open && (
        <ul className="mt-0.5 ml-[18px] space-y-0.5 border-l border-line pl-2.5">
          {list.slice(0, 8).map((a) => {
            const active = pathname.startsWith(`/agents/${a.id}`);
            return (
              <li key={a.id}>
                <Link
                  to={`/agents/${a.id}`}
                  onClick={onNavigate}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "flex items-center gap-2 rounded-control px-2 py-1.5 text-[13px]",
                    active ? "bg-surface font-medium text-ink shadow-card ring-1 ring-line" : "text-ink/75 hover:bg-surface/70 hover:text-ink",
                  )}
                >
                  <span
                    aria-hidden
                    className={cn(
                      "grid size-5 shrink-0 place-items-center rounded-md text-[10px] font-semibold",
                      a.status === "published" ? "bg-ok-bg text-ok" : "bg-accent-soft text-accent",
                    )}
                  >
                    {a.name.slice(0, 1).toUpperCase()}
                  </span>
                  <span className="truncate">{a.name}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}

function Sidebar({ collapsed, onNavigate, onSearch }: { collapsed: boolean; onNavigate?: () => void; onSearch: () => void }) {
  const { t } = useTranslation();
  const { org, me } = useAuth();
  const groups = me?.platform_admin ? [...NAV, ADMIN_GROUP] : NAV;
  const canBuild = org ? atLeast(org.role, "manager") : false;
  return (
    <div className="flex h-full flex-col gap-4 px-3 py-5">
      <div className={cn("flex items-center", collapsed ? "justify-center" : "px-2")}>
        <Link to="/" onClick={onNavigate} className="rounded-control">
          <Wordmark compact={collapsed} className="text-[22px]" />
        </Link>
      </div>
      <OrgCard collapsed={collapsed} />
      <nav aria-label={t("nav.main")} className="-mx-1 flex-1 space-y-5 overflow-y-auto px-1">
        <ul className="space-y-0.5">
          <li>
            <button
              type="button"
              onClick={onSearch}
              title={collapsed ? t("top.search") : undefined}
              className={cn(itemClass(false, collapsed), "w-full text-muted")}
            >
              <Search className="size-[18px] shrink-0" strokeWidth={1.75} aria-hidden />
              {collapsed ? (
                <span className="sr-only">{t("top.search")}</span>
              ) : (
                <>
                  <span className="flex-1 text-left">{t("nav.search")}</span>
                  <kbd className="rounded-md border border-line bg-surface px-1.5 text-[11px] text-muted">{isMac ? "⌘K" : "Ctrl K"}</kbd>
                </>
              )}
            </button>
          </li>
          <li>
            <NavRow item={HOME} collapsed={collapsed} onNavigate={onNavigate} end />
          </li>
        </ul>
        {groups.map((g) => (
          <div key={g.label} data-tour={`nav-${g.label.split(".")[1]}`}>
            {!collapsed && <div className="vk-eyebrow px-2.5 pb-1.5">{t(g.label)}</div>}
            <ul className="space-y-0.5">
              {g.items.map((item) => (
                <li key={item.to} data-tour={item.to === "/settings/compliance" ? "nav-numbers" : undefined}>
                  {item.to === "/agents" ? (
                    <AgentsRow item={item} collapsed={collapsed} onNavigate={onNavigate} />
                  ) : (
                    <NavRow item={item} collapsed={collapsed} onNavigate={onNavigate} />
                  )}
                </li>
              ))}
              {g.label === "nav.agents" && canBuild && (
                <li>
                  <Link to="/?build=1" onClick={onNavigate} title={collapsed ? t("nav.newAgent") : undefined} className={itemClass(false, collapsed)}>
                    <Plus className="size-[18px] shrink-0 text-muted" strokeWidth={1.75} aria-hidden />
                    {collapsed ? <span className="sr-only">{t("nav.newAgent")}</span> : <span className="flex-1">{t("nav.newAgent")}</span>}
                  </Link>
                </li>
              )}
            </ul>
          </div>
        ))}
      </nav>
      {!collapsed && (
        <div className="flex flex-col gap-3">
          <MinutesCard />
        </div>
      )}
    </div>
  );
}

/** Calls on the line right now, against the plan's limit. */
function LiveCallsPill() {
  const { t } = useTranslation();
  const billing = useQuery({ queryKey: ["billing"], queryFn: getBilling, staleTime: 10_000, refetchInterval: 15_000 });
  if (!billing.data) return null;
  const { used, limit } = billing.data.concurrent_calls;
  const live = used > 0;
  return (
    <Link
      to="/calls"
      className="hidden h-9 items-center gap-2 rounded-full border border-line bg-surface px-3.5 text-[13px] whitespace-nowrap hover:bg-surface-2 xl:inline-flex"
      title={t("top.liveHint")}
    >
      <span className={cn("size-1.5 rounded-full", live ? "animate-pulse bg-ok" : "bg-muted/60")} aria-hidden />
      <span className="font-medium">{t("top.onCalls", { count: used })}</span>
      <span className="text-muted">· {t("top.maxCalls", { n: limit })}</span>
    </Link>
  );
}

function TourButton() {
  const { t } = useTranslation();
  const tour = useTourApi();
  return (
    <button
      type="button"
      onClick={tour.start}
      className="hidden h-9 items-center gap-2 rounded-control px-2.5 text-sm text-ink/80 hover:bg-surface-2 hover:text-ink whitespace-nowrap xl:inline-flex"
    >
      <Compass className="size-4" aria-hidden />
      {t("tour.take")}
    </button>
  );
}

const THEME_ICON: Record<ThemeChoice, typeof Sun> = { system: Monitor, light: Sun, dark: Moon };

/** The page title shown in the top bar: the sidebar item that matches the path. */
function useCrumb(): string | null {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  const exact = NAV_ITEMS.find((i) => i.to === pathname);
  const prefix = NAV_ITEMS.filter((i) => i.to !== "/" && pathname.startsWith(`${i.to}/`)).sort((a, b) => b.to.length - a.to.length)[0];
  const item = exact ?? prefix;
  return item ? t(item.label) : null;
}

export function Shell() {
  const navigate = useNavigate();
  const startHomeTour = useCallback(() => navigate("/?tour=1"), [navigate]);
  return (
    <TourProvider fallback={startHomeTour}>
      <ShellFrame />
    </TourProvider>
  );
}

function ShellFrame() {
  const { t, i18n } = useTranslation();
  const { org, me } = useAuth();
  const { theme, setTheme } = useTheme();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const widePage = useIsWidePage();
  const crumb = useCrumb();
  // The browser tab names the page. Layout effect: a page's own title (PageHeader) comes after it.
  useLayoutEffect(() => {
    document.title = crumb ? `${crumb} · Vakta` : "Vakta";
  }, [crumb]);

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

  // ⌘K / Ctrl+K opens the command palette from anywhere (listening as soon as the page shows).
  useLayoutEffect(() => {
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
    const pages: Command[] = NAV_ITEMS.filter((item) => me?.platform_admin || !ADMIN_GROUP.items.includes(item)).map((item) => {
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
    ];
    return [...pages, ...actions];
  }, [t, i18n, navigate, setTheme, theme, me?.platform_admin]);

  const openSearch = () => setPaletteOpen(true);
  const [slot, setSlot] = useState<HTMLElement | null>(null); // the setup guide and the chat, on a phone
  const themeButton = (className?: string) => (
    <IconButton
      label={`${t("top.theme")}: ${t(`top.theme${theme[0]?.toUpperCase()}${theme.slice(1)}`)}`}
      onClick={() => setTheme(nextTheme)}
      className={className}
    >
      <ThemeIcon className="size-[18px]" aria-hidden />
    </IconButton>
  );

  return (
    <div className="min-h-dvh bg-bg">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-control focus:bg-surface focus:px-3 focus:py-2"
      >
        {t("nav.skip")}
      </a>

      {/* Desktop sidebar: sits on the grey frame, outside the white panel. */}
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-30 hidden transition-[width] duration-200 ease-calm lg:block",
          collapsed ? "w-[72px]" : "w-[272px]",
        )}
      >
        <Sidebar collapsed={collapsed} onSearch={openSearch} />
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
          <aside className="absolute inset-y-0 left-0 w-[280px] bg-bg shadow-pop">
            <IconButton label={t("common.close")} onClick={() => setMobileOpen(false)} className="absolute top-4 right-3 z-10">
              <X className="size-4" aria-hidden />
            </IconButton>
            {themeButton("absolute top-4 right-13 z-10 md:hidden")}
            <Sidebar
              collapsed={false}
              onNavigate={() => setMobileOpen(false)}
              onSearch={() => {
                setMobileOpen(false);
                openSearch();
              }}
            />
          </aside>
        </div>
      )}

      <div className={cn("transition-[padding] duration-200 ease-calm lg:py-2.5 lg:pr-2.5", collapsed ? "lg:pl-[72px]" : "lg:pl-[272px]")}>
        <div className="min-h-dvh bg-surface lg:min-h-[calc(100dvh-20px)] lg:rounded-[18px] lg:border lg:border-line lg:shadow-card">
          <header className="sticky top-0 z-20 flex h-[60px] items-center gap-2 border-b border-line bg-surface/90 px-3 backdrop-blur lg:rounded-t-[18px] lg:px-5">
            <span className="lg:hidden">
              <IconButton label={t("nav.menu")} onClick={() => setMobileOpen(true)}>
                <Menu className="size-5" aria-hidden />
              </IconButton>
            </span>
            <span className="hidden lg:block">
              <IconButton label={collapsed ? t("nav.expand") : t("nav.collapse")} onClick={toggleCollapsed}>
                <PanelLeft className="size-[18px]" aria-hidden />
              </IconButton>
            </span>
            <div className="mx-1 hidden h-5 w-px bg-line lg:block" />
            <nav aria-label={t("top.breadcrumb")} className="flex min-w-0 items-center gap-1.5 text-sm">
              <span className={cn("truncate text-muted", crumb && "max-sm:hidden")}>{org?.organization_name}</span>
              {crumb && (
                <>
                  <span className="text-line max-sm:hidden" aria-hidden>
                    /
                  </span>
                  <span className="truncate font-medium">{crumb}</span>
                </>
              )}
            </nav>

            <div className="ml-auto flex items-center gap-1">
              <LiveCallsPill />
              <TourButton />
              <label htmlFor="lang" className="sr-only">
                {t("top.language")}
              </label>
              <select
                id="lang"
                value={i18n.language}
                onChange={(e) => void i18n.changeLanguage(e.target.value)}
                className="h-9 w-[88px] cursor-pointer truncate rounded-control bg-transparent px-2 text-sm text-muted hover:bg-surface-2 hover:text-ink"
              >
                {LANGUAGES.map((l) => (
                  <option key={l.code} value={l.code}>
                    {l.label}
                    {l.partial ? ` (${t("top.partial")})` : ""}
                  </option>
                ))}
              </select>
              {me?.platform_admin && (
                <Link
                  to="/phases"
                  aria-label={t("top.help")}
                  title={t("top.help")}
                  className="inline-grid size-9 place-items-center rounded-control text-muted hover:bg-surface-2 hover:text-ink"
                >
                  <BookOpen className="size-[18px]" aria-hidden />
                </Link>
              )}
              {themeButton("max-md:hidden")}
              <span ref={setSlot} className="flex items-center gap-1 md:hidden" />
            </div>
          </header>

          <main id="main" className={cn("mx-auto px-4 pt-8 pb-32 lg:px-10", widePage ? "max-w-[1800px]" : "max-w-6xl")}>
            <Outlet />
          </main>
        </div>
      </div>

      <SetupGuide slot={slot} />
      <Assistant slot={slot} />
      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} commands={commands} />
    </div>
  );
}
