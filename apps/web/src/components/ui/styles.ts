/** Class strings shared by components (kept apart from components for fast refresh). */

export type Variant = "primary" | "secondary" | "danger" | "ghost";
export type Size = "md" | "sm";

const BASE =
  "inline-flex items-center justify-center gap-2 rounded-lg font-medium whitespace-nowrap transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-60";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-accent text-accent-ink shadow-sm hover:opacity-90",
  secondary: "border border-line bg-surface text-ink shadow-xs hover:bg-surface-2",
  danger: "bg-bad text-white shadow-sm hover:opacity-90",
  ghost: "text-muted hover:bg-surface-2 hover:text-ink",
};

const SIZES: Record<Size, string> = {
  md: "h-9 px-3.5 text-sm",
  sm: "h-8 px-2.5 text-xs",
};

/** The class string for a button look, for links and other elements that should look like one. */
export function buttonClass(variant: Variant = "secondary", size: Size = "md", extra = ""): string {
  return `${BASE} ${VARIANTS[variant]} ${SIZES[size]} ${extra}`;
}

/** Shared table styling, so every list reads the same. */
export const table = {
  wrap: "overflow-x-auto",
  table: "w-full text-sm",
  thead: "border-b border-line bg-surface-2/60 text-left text-xs font-medium text-muted",
  th: "px-4 py-2.5 font-medium whitespace-nowrap first:pl-5 last:pr-5",
  tr: "border-b border-line last:border-0 hover:bg-surface-2/60",
  td: "px-4 py-3 align-middle first:pl-5 last:pr-5",
};

