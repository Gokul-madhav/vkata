import {
  BarChart3,
  Blocks,
  BookOpen,
  Bot,
  Building2,
  CreditCard,
  Inbox,
  LayoutDashboard,
  Megaphone,
  Phone,
  Plug,
  ShieldCheck,
  Users,
  UsersRound,
  type LucideIcon,
} from "lucide-react";

/** The old app (port 5173) during the transition. Phase 15 removes it. */
export const OLD_APP_URL: string = (import.meta.env.VITE_OLD_APP_URL ?? "http://localhost:5173").replace(/\/+$/, "");

export function oldAppUrl(path: string): string {
  return `${OLD_APP_URL}${path.startsWith("/") ? path : `/${path}`}`;
}

export interface NavItem {
  to: string;
  /** i18n key under nav.* */
  label: string;
  icon: LucideIcon;
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

/** Sidebar groups (Phase 11 spec): Agents / Results / Calling / Workspace. */
export const NAV: NavGroup[] = [
  {
    label: "nav.agents",
    items: [
      { to: "/agents", label: "nav.yourAgents", icon: Bot },
      { to: "/knowledge", label: "nav.knowledge", icon: BookOpen },
    ],
  },
  {
    label: "nav.results",
    items: [
      { to: "/", label: "nav.overview", icon: LayoutDashboard },
      { to: "/calls", label: "nav.calls", icon: Phone },
      { to: "/followups", label: "nav.followups", icon: Inbox },
      { to: "/analytics", label: "nav.analytics", icon: BarChart3 },
    ],
  },
  {
    label: "nav.calling",
    items: [
      { to: "/campaigns", label: "nav.campaigns", icon: Megaphone },
      { to: "/contacts", label: "nav.contacts", icon: Users },
    ],
  },
  {
    label: "nav.workspace",
    items: [
      { to: "/integrations", label: "nav.integrations", icon: Plug },
      { to: "/billing", label: "nav.billing", icon: CreditCard },
      { to: "/settings/team", label: "nav.team", icon: UsersRound },
      { to: "/settings/org", label: "nav.organization", icon: Building2 },
      { to: "/settings/compliance", label: "nav.compliance", icon: ShieldCheck },
      { to: "/kit", label: "nav.kit", icon: Blocks },
    ],
  },
];

export const NAV_ITEMS: NavItem[] = NAV.flatMap((g) => g.items);
