import { useEffect, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useLocation } from "react-router";

import { ADMIN_GROUP, NAV } from "../../app/nav";

/** The page's place in the sidebar (group label + icon), so every top-level page gets the same
 * "eyebrow, icon, title" header without each page passing it in. */
function useNavPlace(pathname: string) {
  for (const g of [...NAV, ADMIN_GROUP]) {
    const item = g.items.find((i) => i.to === pathname);
    if (item) return { group: g.label, icon: item.icon };
  }
  return null;
}

export function PageHeader({
  title,
  subtitle,
  actions,
  eyebrow,
  icon,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  /** Small label above the title. Defaults to the page's sidebar group. */
  eyebrow?: string;
  /** Icon tile beside the title. Defaults to the page's sidebar icon. */
  icon?: ReactNode;
}) {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  const place = useNavPlace(pathname);
  useEffect(() => {
    document.title = `${title} · Vakta`;
  }, [title]);
  const Icon = place?.icon;
  const tile = icon ?? (Icon ? <Icon className="size-5" strokeWidth={1.75} aria-hidden /> : null);
  const label = eyebrow ?? (place?.group ? t(place.group) : undefined);
  return (
    <header className="mb-7 flex flex-wrap items-end justify-between gap-4">
      <div className="flex min-w-0 items-start gap-4">
        {tile && (
          <span
            aria-hidden
            className="mt-0.5 hidden size-12 shrink-0 place-items-center rounded-[14px] border border-accent/15 bg-accent-soft text-accent sm:grid"
          >
            {tile}
          </span>
        )}
        <div className="min-w-0">
          {label && <div className="vk-eyebrow mb-1">{label}</div>}
          <h1 className="text-[26px] leading-tight font-semibold tracking-tight">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
        </div>
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}
