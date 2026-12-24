import { filterQuery } from "./calls";
import { apiRequest } from "./client";

/** Shapes of apps/api/app/modules/appointments/router.py. Dates ("YYYY-MM-DD") and times
 * ("HH:MM") are in the organization's time zone, so the page never converts them. */

export type BookingStatus = "booked" | "completed" | "no_show" | "cancelled";

export interface Booking {
  id: string;
  kind: "appointment" | "blocked";
  status: BookingStatus;
  source: "voice_agent" | "manual" | "booking_page";
  date: string;
  time: string;
  minutes: number;
  name: string;
  phone: string | null;
  details: string;
  notes: string;
  call_id: string | null;
  contact_id: string | null;
}

export interface DayHours {
  open: boolean;
  start: string;
  end: string;
}

export interface CalendarSettings {
  agent_booking: boolean;
  /** Monday first. */
  hours: DayHours[];
  slot_minutes: number;
  capacity: number;
  notice_minutes: number;
  max_days_ahead: number;
  /** Email the owner and managers when a customer books online. */
  email_bookings?: boolean;
  /** Shown to customers on the booking page; "" = not shown. */
  public_phone: string;
  public_address: string;
}

export interface CalendarData {
  timezone: string;
  today: string;
  settings: CalendarSettings;
  items: Booking[];
}

export interface BookingInput {
  kind: Booking["kind"];
  date: string;
  time: string;
  minutes: number;
  name: string;
  phone: string;
  details: string;
}

export const getCalendar = (from: string, to: string) =>
  apiRequest<CalendarData>("GET", `/api/v1/calendar${filterQuery({ from, to })}`);

export const getFreeSlots = (day: string) =>
  apiRequest<{ date: string; label: string; times: string[] }>("GET", `/api/v1/calendar/slots${filterQuery({ day })}`);

export const createBooking = (body: BookingInput) => apiRequest<Booking>("POST", "/api/v1/calendar/appointments", { body });

export const updateBooking = (
  id: string,
  body: Partial<Omit<BookingInput, "kind"> & { status: BookingStatus; notes: string }>,
) => apiRequest<Booking>("PATCH", `/api/v1/calendar/appointments/${id}`, { body });

export interface BookingLink {
  enabled: boolean;
  /** null: never switched on. */
  url: string | null;
}

export const getBookingLink = () => apiRequest<BookingLink>("GET", "/api/v1/calendar/link");

export const saveBookingLink = (body: { enabled: boolean; new_address?: boolean }) =>
  apiRequest<BookingLink>("PUT", "/api/v1/calendar/link", { body });

export const saveCalendarSettings = (body: CalendarSettings) =>
  apiRequest<CalendarSettings>("PUT", "/api/v1/calendar/settings", { body });
