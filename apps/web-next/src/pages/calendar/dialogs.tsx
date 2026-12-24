import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { createBooking, saveCalendarSettings, updateBooking, type Booking, type BookingInput, type CalendarSettings, type DayHours } from "../../api/calendar";
import { errorLines } from "../../api/client";
import { Button, Checkbox, Dialog, Drawer, Field, Input, Notice, SegmentedControl, Switch, Textarea, useToast } from "../../components/kit";
import { addDays, formatDay } from "../../lib/days";

/** A new booking, or an existing one (with its id) being changed. */
export type BookingDraft = BookingInput & { id?: string; notes?: string };

export function BookingDialog({ draft, onClose, onSaved }: { draft: BookingDraft; onClose: () => void; onSaved: (b: Booking) => void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const qc = useQueryClient();
  const [f, setF] = useState(draft);
  const set = (change: Partial<BookingDraft>) => setF((x) => ({ ...x, ...change }));
  const save = useMutation({
    mutationFn: () => {
      const { kind, date, time, minutes, name, phone, details } = f;
      const values = { date, time, minutes, name, phone, details };
      return f.id ? updateBooking(f.id, { ...values, notes: f.notes ?? "" }) : createBooking({ kind, ...values });
    },
    onSuccess: (b) => {
      void qc.invalidateQueries({ queryKey: ["calendar"] });
      toast(b.kind === "blocked" ? t("calendar.blockSaved") : t("calendar.saved"));
      onSaved(b);
    },
  });
  const blocked = f.kind === "blocked";
  const submit = (e: SubmitEvent) => {
    e.preventDefault();
    save.mutate();
  };
  return (
    <Dialog open onClose={onClose} title={f.id ? t("calendar.changeTitle") : t("calendar.book")}>
      <form onSubmit={submit} className="flex flex-col gap-4">
        {!f.id && (
          <SegmentedControl
            label={t("calendar.kind")}
            value={f.kind}
            onChange={(kind) => set({ kind })}
            options={[
              { value: "appointment", label: t("calendar.kindBooking") },
              { value: "blocked", label: t("calendar.kindBlock") },
            ]}
          />
        )}
        {blocked && <p className="text-muted">{t("calendar.blockHint")}</p>}
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          <Field label={t("calendar.date")}>{(p) => <Input {...p} type="date" required value={f.date} onChange={(e) => set({ date: e.target.value })} />}</Field>
          <Field label={t("calendar.time")}>{(p) => <Input {...p} type="time" required value={f.time} onChange={(e) => set({ time: e.target.value })} />}</Field>
          <Field label={t("calendar.length")}>
            {(p) => <Input {...p} type="number" required min={5} max={1440} value={f.minutes || ""} onChange={(e) => set({ minutes: Number(e.target.value) })} />}
          </Field>
        </div>
        <Field label={blocked ? t("calendar.reason") : t("calendar.name")}>
          {(p) => <Input {...p} required={!blocked} maxLength={120} value={f.name} onChange={(e) => set({ name: e.target.value })} />}
        </Field>
        {!blocked && (
          <>
            <Field label={t("calendar.phone")}>{(p) => <Input {...p} type="tel" maxLength={32} value={f.phone} onChange={(e) => set({ phone: e.target.value })} />}</Field>
            <Field label={t("calendar.details")}>
              {(p) => <Textarea {...p} rows={2} maxLength={2000} value={f.details} onChange={(e) => set({ details: e.target.value })} />}
            </Field>
          </>
        )}
        {f.id && (
          <Field label={t("calendar.notes")}>
            {(p) => <Textarea {...p} rows={2} maxLength={2000} value={f.notes ?? ""} onChange={(e) => set({ notes: e.target.value })} />}
          </Field>
        )}
        <Notice tone="bad" lines={save.isError ? errorLines(save.error) : []} />
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button type="submit" disabled={save.isPending}>
            {save.isPending ? t("common.saving") : blocked ? t("calendar.kindBlock") : t("common.save")}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

const MONDAY = "2024-01-01";

export function HoursDrawer({ settings, onClose }: { settings: CalendarSettings; onClose: () => void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const qc = useQueryClient();
  const [f, setF] = useState(settings);
  const set = (change: Partial<CalendarSettings>) => setF((x) => ({ ...x, ...change }));
  const setDay = (i: number, change: Partial<DayHours>) => set({ hours: f.hours.map((h, j) => (j === i ? { ...h, ...change } : h)) });
  const save = useMutation({
    mutationFn: () => saveCalendarSettings(f),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["calendar"] });
      toast(t("calendar.hoursSaved"));
      onClose();
    },
  });
  const number = (key: "slot_minutes" | "capacity" | "notice_minutes" | "max_days_ahead", label: string, hint: string, min: number, max: number) => (
    <Field label={label} hint={hint}>
      {(p) => <Input {...p} type="number" required min={min} max={max} value={Number.isNaN(f[key]) ? "" : f[key]} onChange={(e) => set({ [key]: e.target.valueAsNumber })} />}
    </Field>
  );
  return (
    <Drawer open onClose={onClose} title={t("calendar.hours")}>
      <form
        className="flex flex-col gap-6"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <div>
          <Switch label={t("calendar.agentBooking")} checked={f.agent_booking} onChange={(agent_booking) => set({ agent_booking })} />
          <p className="mt-1.5 text-xs text-muted">{t("calendar.agentBookingHint")}</p>
        </div>
        <div>
          <Switch label={t("calendar.emailBookings")} checked={f.email_bookings ?? true} onChange={(email_bookings) => set({ email_bookings })} />
          <p className="mt-1.5 text-xs text-muted">{t("calendar.emailBookingsHint")}</p>
        </div>
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-2 font-semibold">{t("calendar.openDays")}</legend>
          {f.hours.map((h, i) => {
            const name = formatDay(addDays(MONDAY, i), { weekday: "long" });
            return (
              <div key={i} className="flex min-h-10 flex-wrap items-center gap-x-2 gap-y-1.5 max-sm:border-b max-sm:border-line max-sm:pb-3">
                <div className="w-full sm:w-32">
                  <Checkbox label={name} checked={h.open} onChange={(e) => setDay(i, { open: e.target.checked })} />
                </div>
                {h.open ? (
                  <>
                    <div className="min-w-0 flex-1 sm:max-w-32">
                      <Input type="time" required aria-label={t("calendar.opens", { day: name })} value={h.start} onChange={(e) => setDay(i, { start: e.target.value })} />
                    </div>
                    <span className="text-muted">–</span>
                    <div className="min-w-0 flex-1 sm:max-w-32">
                      <Input type="time" required aria-label={t("calendar.closes", { day: name })} value={h.end} onChange={(e) => setDay(i, { end: e.target.value })} />
                    </div>
                  </>
                ) : (
                  <span className="text-muted">{t("calendar.closed")}</span>
                )}
              </div>
            );
          })}
        </fieldset>
        <div className="grid gap-4 sm:grid-cols-2">
          {number("slot_minutes", t("calendar.slotMinutes"), t("calendar.slotMinutesHint"), 10, 240)}
          {number("capacity", t("calendar.capacity"), t("calendar.capacityHint"), 1, 50)}
          {number("notice_minutes", t("calendar.notice"), t("calendar.noticeHint"), 0, 10080)}
          {number("max_days_ahead", t("calendar.ahead"), t("calendar.aheadHint"), 1, 90)}
        </div>
        <fieldset className="flex flex-col gap-4">
          <legend className="font-semibold">{t("calendar.forCustomers")}</legend>
          <p className="mt-1 text-xs text-muted">{t("calendar.forCustomersHint")}</p>
          <Field label={t("calendar.publicPhone")}>
            {(p) => <Input {...p} type="tel" maxLength={20} value={f.public_phone} onChange={(e) => set({ public_phone: e.target.value })} />}
          </Field>
          <Field label={t("calendar.publicAddress")}>
            {(p) => <Textarea {...p} rows={2} maxLength={200} value={f.public_address} onChange={(e) => set({ public_address: e.target.value })} />}
          </Field>
        </fieldset>
        <Notice tone="bad" lines={save.isError ? errorLines(save.error) : []} />
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button type="submit" disabled={save.isPending}>
            {save.isPending ? t("common.saving") : t("common.save")}
          </Button>
        </div>
      </form>
    </Drawer>
  );
}
