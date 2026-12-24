import { ArrowDown, ArrowUp, ChevronsUpDown, Columns3, Download } from "lucide-react";
import { useMemo, useState, type ReactNode, type UIEvent } from "react";
import { useTranslation } from "react-i18next";

import { errorLines, saveBlob } from "../../api/client";
import type { ExportRows } from "../../lib/exportRows";
import { num } from "../../lib/format";
import { Button } from "./Button";
import { cn } from "./cn";
import { DropdownMenu } from "./DropdownMenu";
import { EmptyState, ErrorState, LoadingBlock } from "./states";
import { useToast } from "./Toast";

export interface Column<T> {
  key: string;
  header: string;
  cell: (row: T) => ReactNode;
  /** Value for CSV export; columns without it are left out of the file. */
  csv?: (row: T) => string | number | null | undefined;
  align?: "left" | "right";
  /** Server sort field: the header becomes a sort button ("-field" = descending). */
  sortKey?: string;
  /** Hidden on narrow screens. */
  hideBelow?: "sm" | "md" | "lg";
  /** false = always shown (not in the column chooser). Default true. */
  optional?: boolean;
  className?: string;
}

const HIDE: Record<NonNullable<Column<unknown>["hideBelow"]>, string> = {
  sm: "hidden sm:table-cell",
  md: "hidden md:table-cell",
  lg: "hidden lg:table-cell",
};

/** Above this many rows only the visible window is rendered. */
export const VIRTUALIZE_AFTER = 200;
const ROW_H = 48;
const VIEWPORT_H = 640;

function readHidden(id: string): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(`vakta-cols-${id}`) ?? "[]") as unknown;
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

function csvCell(v: string | number | null | undefined): string {
  let s = v === null || v === undefined ? "" : String(v);
  // A spreadsheet runs a cell that starts like a formula; phone numbers and amounts are fine.
  if (/^[=@\t\r]/.test(s) || (/^[+-]/.test(s) && !/^[+-][\d\s.,•*x-]*$/i.test(s))) s = `'${s}`;
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function toCsv<T>(columns: Column<T>[], rows: T[]): string {
  const cols = columns.filter((c) => c.csv);
  const head = cols.map((c) => csvCell(c.header)).join(",");
  const body = rows.map((r) => cols.map((c) => csvCell(c.csv?.(r))).join(","));
  return [head, ...body].join("\n");
}

/** Save rows as a CSV file and say how many are in it. The mark at the start lets Excel read
 * Telugu and Hindi. */
export function useCsvExport() {
  const { t } = useTranslation();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const save = async <T,>(name: string, columns: Column<T>[], load: () => Promise<ExportRows<T>> | ExportRows<T>) => {
    setBusy(true);
    try {
      const { rows, cut } = await load();
      saveBlob(new Blob(["\ufeff", toCsv(columns, rows)], { type: "text/csv;charset=utf-8" }), `${name}.csv`);
      toast(t(cut ? "table.exportedCut" : "table.exported", { count: rows.length, n: num(rows.length) }), cut ? "bad" : "ok");
    } catch (e) {
      toast(errorLines(e)[0] ?? t("common.error"), "bad");
    } finally {
      setBusy(false);
    }
  };
  return { busy, save };
}

export interface Pagination {
  page: number;
  pageSize: number;
  total: number;
  onPage: (page: number) => void;
}

/** Tables with server sort/filter/paging, a column chooser (remembered per table), CSV
 * export of all matching rows, loading/empty/error states and windowed rendering for long lists.
 * Rows open on click; keep a real link in the first cell for keyboard users. */
export function DataTable<T>({
  id,
  caption,
  columns,
  rows,
  rowKey,
  onRowClick,
  sort,
  pagination,
  exportName,
  exportAll,
  toolbar,
  loading,
  error,
  onRetry,
  empty,
}: {
  id: string;
  caption: string;
  columns: Column<T>[];
  rows: T[] | undefined;
  rowKey: (row: T) => string;
  onRowClick?: (row: T) => void;
  sort?: { value: string; onChange: (v: string) => void };
  pagination?: Pagination;
  exportName?: string;
  /** Reads every row that matches, when the table shows only some of them. */
  exportAll?: () => Promise<ExportRows<T>>;
  toolbar?: ReactNode;
  loading?: boolean;
  error?: unknown;
  onRetry?: () => void;
  empty?: { title: string; body?: string; action?: ReactNode };
}) {
  const { t } = useTranslation();
  const [hidden, setHidden] = useState<string[]>(() => readHidden(id));
  const [scrollTop, setScrollTop] = useState(0);
  const csv = useCsvExport();
  const shown = useMemo(() => columns.filter((c) => !hidden.includes(c.key)), [columns, hidden]);
  const optional = columns.filter((c) => c.optional !== false);

  function toggle(key: string) {
    const next = hidden.includes(key) ? hidden.filter((k) => k !== key) : [...hidden, key];
    setHidden(next);
    try {
      localStorage.setItem(`vakta-cols-${id}`, JSON.stringify(next));
    } catch {
      // storage blocked: the choice lasts for this page
    }
  }

  const list = rows ?? [];
  const virtual = list.length > VIRTUALIZE_AFTER;
  const first = virtual ? Math.max(0, Math.floor(scrollTop / ROW_H) - 10) : 0;
  const last = virtual ? Math.min(list.length, first + Math.ceil(VIEWPORT_H / ROW_H) + 20) : list.length;
  const windowRows = list.slice(first, last);

  const hasToolbar = toolbar || optional.length > 1 || exportName;
  const pages = pagination ? Math.max(1, Math.ceil(pagination.total / pagination.pageSize)) : 1;

  return (
    <div className="min-w-0">
      {hasToolbar && (
        <div className="flex flex-wrap items-end justify-between gap-3 border-b border-line p-4">
          <div className={cn("flex min-w-0 flex-1 flex-wrap items-end gap-3", Boolean(toolbar) && "max-sm:basis-full")}>{toolbar}</div>
          <div className="flex gap-2">
            {exportName && (
              <Button
                variant="secondary"
                size="sm"
                disabled={list.length === 0 || csv.busy}
                icon={<Download className="size-4" aria-hidden />}
                onClick={() => void csv.save(exportName, shown, exportAll ?? (() => ({ rows: list, cut: false })))}
              >
                {t(csv.busy ? "table.exporting" : "table.export")}
              </Button>
            )}
            {optional.length > 1 && (
              <DropdownMenu
                label={t("table.columns")}
                triggerClassName="inline-flex h-8 items-center gap-2 rounded-control border border-line bg-surface px-3 text-[13px] font-semibold shadow-card hover:bg-surface-2"
                trigger={
                  <>
                    <Columns3 className="size-4" aria-hidden />
                    <span>{t("table.columns")}</span>
                  </>
                }
                items={optional.map((c) => ({
                  key: c.key,
                  label: c.header,
                  checked: !hidden.includes(c.key),
                  onSelect: () => toggle(c.key),
                }))}
              />
            )}
          </div>
        </div>
      )}

      {loading ? (
        <div className="p-5">
          <LoadingBlock rows={4} />
        </div>
      ) : error ? (
        <div className="p-5">
          <ErrorState error={error} onRetry={onRetry} />
        </div>
      ) : list.length === 0 ? (
        <div className="p-5">
          <EmptyState title={empty?.title ?? t("table.empty")} body={empty?.body} action={empty?.action} />
        </div>
      ) : (
        <div
          className={cn("overflow-x-auto", virtual && "overflow-y-auto")}
          style={virtual ? { maxHeight: VIEWPORT_H } : undefined}
          onScroll={virtual ? (e: UIEvent<HTMLDivElement>) => setScrollTop(e.currentTarget.scrollTop) : undefined}
          tabIndex={virtual ? 0 : undefined}
          aria-label={virtual ? caption : undefined}
        >
          <table className="w-full text-sm" aria-rowcount={virtual ? list.length + 1 : undefined}>
            <caption className="sr-only">{caption}</caption>
            <thead className={cn("bg-surface-2 text-left text-xs text-muted", virtual && "sticky top-0 z-10")}>
              <tr>
                {shown.map((c) => {
                  const dir =
                    sort && c.sortKey
                      ? sort.value === c.sortKey
                        ? "ascending"
                        : sort.value === `-${c.sortKey}`
                          ? "descending"
                          : "none"
                      : undefined;
                  return (
                    <th
                      key={c.key}
                      scope="col"
                      aria-sort={dir}
                      className={cn(
                        "px-4 py-2.5 font-medium whitespace-nowrap",
                        c.align === "right" && "text-right",
                        c.hideBelow && HIDE[c.hideBelow],
                      )}
                    >
                      {sort && c.sortKey ? (
                        <button
                          type="button"
                          className={cn("inline-flex items-center gap-1 hover:text-ink", c.align === "right" && "flex-row-reverse")}
                          onClick={() => sort.onChange(dir === "descending" ? (c.sortKey ?? "") : `-${c.sortKey}`)}
                        >
                          {c.header}
                          {dir === "ascending" ? (
                            <ArrowUp className="size-3.5" aria-hidden />
                          ) : dir === "descending" ? (
                            <ArrowDown className="size-3.5" aria-hidden />
                          ) : (
                            <ChevronsUpDown className="size-3.5 opacity-50" aria-hidden />
                          )}
                        </button>
                      ) : (
                        c.header
                      )}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {virtual && first > 0 && <tr aria-hidden style={{ height: first * ROW_H }} />}
              {windowRows.map((r, i) => (
                <tr
                  key={rowKey(r)}
                  aria-rowindex={virtual ? first + i + 2 : undefined}
                  className={cn("border-t border-line", onRowClick && "cursor-pointer hover:bg-surface-2/60")}
                  style={virtual ? { height: ROW_H } : undefined}
                  onClick={
                    onRowClick
                      ? (e) => {
                          // Links and buttons inside the row keep their own action.
                          if (!(e.target as HTMLElement).closest("a, button, input, select, label")) onRowClick(r);
                        }
                      : undefined
                  }
                >
                  {shown.map((c) => (
                    <td
                      key={c.key}
                      className={cn(
                        "px-4 py-2.5 align-middle",
                        c.align === "right" && "text-right tabular-nums",
                        c.hideBelow && HIDE[c.hideBelow],
                        c.className,
                      )}
                    >
                      {c.cell(r)}
                    </td>
                  ))}
                </tr>
              ))}
              {virtual && last < list.length && <tr aria-hidden style={{ height: (list.length - last) * ROW_H }} />}
            </tbody>
          </table>
        </div>
      )}

      {pagination && pagination.total > 0 && !error && (
        <nav className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-3 text-sm" aria-label={t("table.pages")}>
          <span className="text-muted">
            {t("table.summary", { count: pagination.total, page: pagination.page, pages })}
          </span>
          <div className="flex gap-2">
            <Button
              variant="secondary"
              size="sm"
              disabled={pagination.page <= 1}
              onClick={() => pagination.onPage(pagination.page - 1)}
            >
              {t("table.previous")}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={pagination.page >= pages}
              onClick={() => pagination.onPage(pagination.page + 1)}
            >
              {t("table.next")}
            </Button>
          </div>
        </nav>
      )}
    </div>
  );
}
