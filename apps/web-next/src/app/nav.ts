import {
  BarChart3,
  Blocks,
  BookOpen,
  Building2,
  CalendarDays,
  CreditCard,
  Hash,
  House,
  Inbox,
  Megaphone,
  Phone,
  Plug,
  ShieldCheck,
  UserRoundCog,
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

/** Home sits above the groups. */
export const HOME: NavItem = { to: "/", label: "nav.home", icon: House };

/** Sidebar groups: Agents / Results / Calling / Workspace. */
export const NAV: NavGroup[] = [
  {
    label: "nav.agents",
    items: [
      { to: "/agents", label: "nav.yourAgents", icon: UsersRound },
      { to: "/knowledge", label: "nav.knowledge", icon: BookOpen },
    ],
  },
  {
    label: "nav.results",
    items: [
      { to: "/calls", label: "nav.calls", icon: Phone },
      { to: "/followups", label: "nav.followups", icon: Inbox },
      { to: "/calendar", label: "nav.calendar", icon: CalendarDays },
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
      { to: "/settings/compliance", label: "nav.compliance", icon: Hash },
      { to: "/integrations", label: "nav.integrations", icon: Plug },
      { to: "/billing", label: "nav.billing", icon: CreditCard },
      { to: "/settings/team", label: "nav.team", icon: UserRoundCog },
      { to: "/settings/org", label: "nav.organization", icon: Building2 },
    ],
  },
];

/** Only for the platform admin (the vkata operator): both pages send everyone else Home, and the
 *  api hides /admin. */
export const ADMIN_GROUP: NavGroup = {
  label: "nav.platform",
  items: [
    { to: "/admin", label: "nav.admin", icon: ShieldCheck },
    { to: "/kit", label: "nav.kit", icon: Blocks },
  ],
};

export const NAV_ITEMS: NavItem[] = [HOME, ...NAV.flatMap((g) => g.items), ...ADMIN_GROUP.items];
