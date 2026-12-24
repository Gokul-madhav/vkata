import { Search } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "./Button";
import { cn } from "./cn";
import { Input, Select } from "./form";

/** A row of filters: equal-width controls that wrap cleanly. */
export function FilterBar({ children, label, className }: { children: ReactNode; label: string; className?: string }) {
  return (
    <div
      role="group"
      aria-label={label}
      className={cn("grid grid-cols-2 items-end gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6", className)}
    >
      {children}
    </div>
  );
}

const labelClass = "flex min-w-0 flex-col gap-1 text-xs font-medium text-muted";

/** A labelled select with an "All" choice that means "no filter". */
export function FilterSelect({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string | undefined;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
}) {
  const { t } = useTranslation();
  return (
    <label className={labelClass}>
      {label}
      <Select className="h-9" active={Boolean(value)} value={value ?? ""} onChange={(e) => onChange(e.target.value)}>
        <option value="">{t("common.all")}</option>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </Select>
    </label>
  );
}

/** From/to dates (YYYY-MM-DD, local). Two native date inputs: keyboard and screen-reader
 * friendly on every platform, and the mobile date pickers come for free. */
export function DateRangePicker({
  from,
  to,
  onChange,
}: {
  from: string | undefined;
  to: string | undefined;
  onChange: (key: "from" | "to", value: string) => void;
}) {
  const { t } = useTranslation();
  return (
    <>
      <label className={labelClass}>
        {t("common.from")}
        <Input type="date" className="h-9" value={from ?? ""} max={to || undefined} onChange={(e) => onChange("from", e.target.value)} />
      </label>
      <label className={labelClass}>
        {t("common.to")}
        <Input type="date" className="h-9" value={to ?? ""} min={from || undefined} onChange={(e) => onChange("to", e.target.value)} />
      </label>
    </>
  );
}

/** A search box that applies on Enter or the button (not on every keystroke: each search is
 * a server query). */
export function SearchBox({
  value,
  onSearch,
  placeholder,
  label,
}: {
  value: string;
  onSearch: (q: string) => void;
  placeholder?: string;
  label: string;
}) {
  const { t } = useTranslation();
  const [draft, setDraft] = useState(value);
  return (
    <form
      role="search"
      className="col-span-2 flex min-w-64 flex-1 items-end gap-2 sm:max-w-md"
      onSubmit={(e) => {
        e.preventDefault();
        onSearch(draft.trim());
      }}
    >
      <label className={cn(labelClass, "flex-1")}>
        {label}
        <span className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" aria-hidden />
          <Input
            type="search"
            className="h-9 pl-9"
            placeholder={placeholder}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
        </span>
      </label>
      <Button type="submit" variant="secondary" className="h-9">
        {t("common.search")}
      </Button>
    </form>
  );
}
