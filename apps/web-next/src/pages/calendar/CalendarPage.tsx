import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, Bot, ChevronLeft, ChevronRight, Clock, Globe, Phone, Plus, Share2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";

import { atLeast } from "../../api/auth";
import { getCalendar, getFreeSlots, updateBooking, type Booking, type CalendarData } from "../../api/calendar";
import { errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import { Badge, Button, Card, ErrorState, IconButton, LoadingBlock, Notice, PageHeader, StatusPill, cn } from "../../components/kit";
import { addMonths, formatDay, formatTime, monthGrid } from "../../lib/days";
import { BookingLinkDialog } from "./BookingLinkDialog";
import { BookingDialog, HoursDrawer, type BookingDraft } from "./dialogs";

/** Agents book during live calls, so the page keeps itself fresh. */
const LIVE_MS = 10_000;
const SHOWN = 3; // bookings written out in one day of the month

function title(b: Booking, blocked: string): string {
  return b.name || (b.kind === "blocked" ? blocked : (b.phone ?? "—"));
}

function Month({
  data,
  month,
  selected,
  onSelect,
}: {
  data: CalendarData;
  month: string;
  selected: string;
  onSelect: (day: string) => void;
}) {
  const { t } = useTranslation();
  const days = monthGrid(month);
  const byDay = new Map<string, Booking[]>();
  for (const b of data.items) if (b.status !== "cancelled") byDay.set(b.date, [...(byDay.get(b.date) ?? []), b]);
  return (
    <div>
      <div className="grid grid-cols-7 border-b border-line" aria-hidden>
        {days.slice(0, 7).map((d) => (
          <div key={d} className="px-2 py-2 text-center text-xs font-medium text-muted">
            {formatDay(d, { weekday: "short" })}
          </div>
        ))}
      </div>
      <div className="grid grid-cols-7">
        {days.map((d, i) => {
          const items = byDay.get(d) ?? [];
          const closed = data.settings.hours[i % 7]?.open === false;
          return (
            <button
              key={d}
              type="button"
              aria-pressed={d === selected}
              aria-label={`${formatDay(d, { weekday: "long", day: "numeric", month: "long" })}, ${t("calendar.count", { count: items.length })}`}
              onClick={() => onSelect(d)}
              className={cn(
                "flex min-h-16 min-w-0 flex-col gap-1 border-r border-b border-line p-1.5 text-left transition-colors hover:bg-surface-2 sm:min-h-26 [&:nth-child(7n)]:border-r-0",
                closed && "bg-surface-2/50",
                d.slice(0, 7) !== month.slice(0, 7) && "bg-surface-2/60 text-muted",
                d === selected && "bg-accent-soft ring-2 ring-accent ring-inset",
              )}
            >
              <span
                className={cn(
                  "grid size-6 place-items-center rounded-full text-xs tabular-nums",
                  d === data.today && "bg-accent font-semibold text-accent-ink",
                )}
              >
                {Number(d.slice(8))}
              </span>
              {items.length > 0 && (
                <span className="text-center text-[11px] font-semibold text-accent sm:hidden">{items.length}</span>
              )}
              {items.slice(0, SHOWN).map((b) => (
                <span
                  key={b.id}
                  className={cn(
                    "hidden truncate rounded px-1.5 py-0.5 text-[11px] sm:block",
                    b.kind === "blocked" ? "bg-neutral-bg text-neutral" : "bg-accent-soft text-accent",
                  )}
                >
                  {formatTime(b.time)} {title(b, t("calendar.blocked"))}
                </span>
              ))}
              {items.length > SHOWN && (
                <span className="hidden px-1.5 text-[11px] text-muted sm:block">{t("calendar.more", { n: items.length - SHOWN })}</span>
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
}

function BookingRow({ b, canEdit, onEdit }: { b: Booking; canEdit: boolean; onEdit: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const save = useMutation({
    mutationFn: (status: Booking["status"]) => updateBooking(b.id, { status }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["calendar"] }),
  });
  const cancelled = b.status === "cancelled";
  return (
    <li className="flex flex-col gap-2 border-b border-line px-5 py-4 text-sm last:border-0">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-semibold tabular-nums">{formatTime(b.time)}</span>
        <span className="text-xs text-muted">{t("calendar.minutes", { n: b.minutes })}</span>
        {b.kind === "blocked" && !cancelled && (
          <Badge>
            <Ban className="mr-1 size-3" aria-hidden />
            {t("calendar.blocked")}
          </Badge>
        )}
        {b.source === "voice_agent" && (
          <Badge>
            <Bot className="mr-1 size-3" aria-hidden />
            {t("calendar.byAgent")}
          </Badge>
        )}
        {b.source === "booking_page" && (
          <Badge>
            <Globe className="mr-1 size-3" aria-hidden />
            {t("calendar.byCustomer")}
          </Badge>
        )}
        {b.status === "completed" && <StatusPill tone="ok">{t("calendar.status.completed")}</StatusPill>}
        {b.status === "no_show" && <StatusPill tone="warn">{t("calendar.status.no_show")}</StatusPill>}
        {cancelled && <StatusPill tone="neutral">{t("calendar.status.cancelled")}</StatusPill>}
      </div>
      <p className={cn("font-medium", cancelled && "text-muted line-through")}>{title(b, t("calendar.blocked"))}</p>
      {b.phone && (
        <a href={`tel:${b.phone}`} className="inline-flex items-center gap-1.5 text-muted tabular-nums hover:text-ink">
          <Phone className="size-3.5" aria-hidden />
          {b.phone}
        </a>
      )}
      {b.details && <p className="whitespace-pre-line text-muted">{b.details}</p>}
      {b.notes && <p className="whitespace-pre-line text-muted">{t("calendar.noteLine", { notes: b.notes })}</p>}
      {b.call_id && (
        <Link to={`/calls/${b.call_id}`} className="font-medium text-accent hover:underline">
          {t("calendar.openCall")}
        </Link>
      )}
      {canEdit && (
        <div className="flex flex-wrap gap-2">
          {b.status === "booked" ? (
            <>
              <Button size="sm" variant="secondary" onClick={onEdit}>
                {t("calendar.change")}
              </Button>
              {b.kind === "appointment" && (
                <>
                  <Button size="sm" variant="ghost" disabled={save.isPending} onClick={() => save.mutate("completed")}>
                    {t("calendar.markDone")}
                  </Button>
                  <Button size="sm" variant="ghost" disabled={save.isPending} onClick={() => save.mutate("no_show")}>
                    {t("calendar.markNoShow")}
                  </Button>
                </>
              )}
              <Button size="sm" variant="ghost" className="text-bad" disabled={save.isPending} onClick={() => save.mutate("cancelled")}>
                {b.kind === "blocked" ? t("calendar.unblock") : t("calendar.cancelBooking")}
              </Button>
            </>
          ) : (
            <Button size="sm" variant="ghost" disabled={save.isPending} onClick={() => save.mutate("booked")}>
              {t("calendar.restore")}
            </Button>
          )}
        </div>
      )}
      <Notice tone="bad" lines={save.isError ? errorLines(save.error) : []} />
    </li>
  );
}

function FreeTimes({ day, canEdit, onPick }: { day: string; canEdit: boolean; onPick: (time: string) => void }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["calendar", "slots", day], queryFn: () => getFreeSlots(day), refetchInterval: LIVE_MS });
  return (
    <div className="border-t border-line px-5 py-4">
      <h3 className="mb-2 text-[13px] font-semibold">{t("calendar.freeTimes")}</h3>
      {q.isPending ? (
        <LoadingBlock rows={1} />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : q.data.times.length === 0 ? (
        <p className="text-sm text-muted">{t("calendar.noFree")}</p>
      ) : (
        <ul className="flex flex-wrap gap-1.5">
          {q.data.times.map((x) => (
            <li key={x}>
              <Button size="sm" variant="secondary" disabled={!canEdit} onClick={() => onPick(x)} aria-label={t("calendar.bookAt", { time: formatTime(x) })}>
                {formatTime(x)}
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function CalendarPage() {
  const { t } = useTranslation();
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "agent") : false;
  const canSetHours = org ? atLeast(org.role, "manager") : false;
  // Until the api says what "today" is for the business, start from the browser's.
  const [browserDay] = useState(() => new Date().toLocaleDateString("en-CA"));
  const [month, setMonth] = useState(browserDay);
  const [picked, setPicked] = useState<string | null>(null);
  const [draft, setDraft] = useState<BookingDraft | null>(null);
  const [params] = useSearchParams();
  // "?hours=1": a link from elsewhere straight to the booking hours.
  const [hoursOpen, setHoursOpen] = useState(canSetHours && params.has("hours"));
  const [linkOpen, setLinkOpen] = useState(false);

  const days = monthGrid(month);
  const from = days[0] ?? month;
  const to = days[days.length - 1] ?? month;
  const q = useQuery({
    queryKey: ["calendar", from, to],
    queryFn: () => getCalendar(from, to),
    refetchInterval: LIVE_MS,
    placeholderData: keepPreviousData,
  });

  const today = q.data?.today ?? browserDay;
  const day = picked ?? today;
  const minutes = q.data?.settings.slot_minutes ?? 30;
  const items = (q.data?.items ?? []).filter((b) => b.date === day);
  const blank = (time: string): BookingDraft => ({ kind: "appointment", date: day < today ? today : day, time, minutes, name: "", phone: "", details: "" });
  const go = (next: string) => {
    setMonth(next);
    setPicked(next.slice(0, 7) === today.slice(0, 7) ? today : next);
  };

  return (
    <>
      <PageHeader
        title={t("calendar.title")}
        subtitle={t("calendar.subtitle")}
        actions={
          <>
            <Button variant="secondary" icon={<Share2 className="size-4" aria-hidden />} onClick={() => setLinkOpen(true)}>
              {t("calendar.link.share")}
            </Button>
            {canSetHours && (
              <Button variant="secondary" icon={<Clock className="size-4" aria-hidden />} disabled={!q.data} onClick={() => setHoursOpen(true)}>
                {t("calendar.hours")}
              </Button>
            )}
            {canEdit && (
              <Button icon={<Plus className="size-4" aria-hidden />} disabled={!q.data} onClick={() => setDraft(blank(""))}>
                {t("calendar.book")}
              </Button>
            )}
          </>
        }
      />
      {q.isPending ? (
        <LoadingBlock rows={6} />
      ) : q.isError && !q.data ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : (
        <div className="flex flex-col gap-4">
          {!q.data.settings.agent_booking && <Notice tone="warn">{t("calendar.agentOff")}</Notice>}
          <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
            <Card
              bodyClassName="p-0"
              title={formatDay(month, { month: "long", year: "numeric" })}
              action={
                <div className="flex items-center gap-1">
                  <IconButton label={t("calendar.previousMonth")} onClick={() => go(addMonths(month, -1))}>
                    <ChevronLeft className="size-4" aria-hidden />
                  </IconButton>
                  <Button size="sm" variant="secondary" onClick={() => go(today)}>
                    {t("calendar.today")}
                  </Button>
                  <IconButton label={t("calendar.nextMonth")} onClick={() => go(addMonths(month, 1))}>
                    <ChevronRight className="size-4" aria-hidden />
                  </IconButton>
                </div>
              }
            >
              <Month data={q.data} month={month} selected={day} onSelect={setPicked} />
            </Card>
            <Card bodyClassName="p-0" title={formatDay(day, { weekday: "long", day: "numeric", month: "long" })}>
              {items.length === 0 ? (
                <p className="px-5 py-4 text-sm text-muted">{t("calendar.empty")}</p>
              ) : (
                <ul>
                  {items.map((b) => (
                    <BookingRow
                      key={b.id}
                      b={b}
                      canEdit={canEdit}
                      onEdit={() => setDraft({ ...b, phone: b.phone ?? "" })}
                    />
                  ))}
                </ul>
              )}
              {day >= today && <FreeTimes day={day} canEdit={canEdit} onPick={(time) => setDraft(blank(time))} />}
            </Card>
          </div>
          <p className="text-xs text-muted">{t("calendar.zone", { zone: q.data.timezone })}</p>
        </div>
      )}
      {draft && (
        <BookingDialog
          draft={draft}
          onClose={() => setDraft(null)}
          onSaved={(b) => {
            setDraft(null);
            setMonth(b.date);
            setPicked(b.date);
          }}
        />
      )}
      {linkOpen && <BookingLinkDialog business={org?.organization_name ?? ""} canManage={canSetHours} onClose={() => setLinkOpen(false)} />}
      {hoursOpen && q.data && <HoursDrawer settings={q.data.settings} onClose={() => setHoursOpen(false)} />}
    </>
  );
}
