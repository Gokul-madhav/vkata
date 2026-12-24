import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { addMonths, monthGrid } from "../../lib/days";
import { json, mockApi, renderApp } from "../../test/app";

const LAZY = { timeout: 8000 };
const TODAY = new Date().toLocaleDateString("en-CA");
const SETTINGS = {
  agent_booking: true,
  hours: Array.from({ length: 7 }, () => ({ open: true, start: "10:00", end: "12:00" })),
  slot_minutes: 30,
  capacity: 1,
  notice_minutes: 60,
  max_days_ahead: 30,
  public_phone: "",
  public_address: "",
};
const BOOKED = {
  id: "a1", kind: "appointment", status: "booked", source: "voice_agent", date: TODAY, time: "11:00", minutes: 30,
  name: "Sita", phone: "+919848022338", details: "Site visit", notes: "", call_id: "c1", contact_id: null,
};

describe("calendar", () => {
  it("builds whole Monday-first weeks", () => {
    const days = monthGrid("2026-12-19");
    expect([days[0], days.at(-1), days.length]).toEqual(["2026-11-30", "2027-01-03", 35]);
    expect(addMonths("2026-12-19", 1)).toBe("2027-01-01");
  });

  it("shows what the agent booked, and books a free time by hand", async () => {
    let sent: unknown;
    mockApi({
      "GET /api/v1/calendar": () => json({ timezone: "Asia/Kolkata", today: TODAY, settings: SETTINGS, items: [BOOKED] }),
      "GET /api/v1/calendar/slots": () => json({ date: TODAY, label: "Today", times: ["10:30"] }),
      "POST /api/v1/calendar/appointments": ({ body }) => {
        sent = body;
        return json({ ...BOOKED, id: "a2", source: "manual", name: "Ravi", time: "10:30" }, 201);
      },
    });
    renderApp("/calendar");
    expect(await screen.findByText("Site visit", {}, LAZY)).toBeInTheDocument();
    expect(screen.getByText("Booked by the agent")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the call" })).toHaveAttribute("href", "/calls/c1");

    fireEvent.click(await screen.findByRole("button", { name: /^Book 10:30/ }));
    const dialog = screen.getByRole("dialog", { name: "Book a slot" });
    fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: "Ravi" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(sent).toEqual({ kind: "appointment", date: TODAY, time: "10:30", minutes: 30, name: "Ravi", phone: "", details: "" }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Book a slot" })).not.toBeInTheDocument());
  });

  it("switches on the booking link and shows it to share", async () => {
    const url = "https://api.example.com/book/abc123";
    let sent: unknown;
    mockApi({
      "GET /api/v1/calendar": () => json({ timezone: "Asia/Kolkata", today: TODAY, settings: SETTINGS, items: [{ ...BOOKED, source: "booking_page" }] }),
      "GET /api/v1/calendar/slots": () => json({ date: TODAY, label: "Today", times: [] }),
      "GET /api/v1/calendar/link": () => json({ enabled: false, url: null }),
      "PUT /api/v1/calendar/link": ({ body }) => {
        sent = body;
        return json({ enabled: true, url });
      },
    });
    renderApp("/calendar");
    expect(await screen.findByText("Booked by the customer", {}, LAZY)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Share booking link" }));
    const dialog = screen.getByRole("dialog", { name: "Booking link" });
    fireEvent.click(await within(dialog).findByRole("switch", { name: "Customers can book with the link" }));
    expect(await within(dialog).findByLabelText("Your booking link")).toHaveValue(url);
    expect(sent).toEqual({ enabled: true });
    expect(within(dialog).getByRole("link", { name: "Share on WhatsApp" }).getAttribute("href")).toContain(encodeURIComponent(url));
  });
});
