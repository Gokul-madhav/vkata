import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";

import { CallDemo, PlanFinder, RulesCheck } from "./Interactive";

describe("landing page hands-on sections", () => {
  it("answers a question in the sample call and fills in the notes", async () => {
    render(<CallDemo cta="/register" />, { wrapper: MemoryRouter });
    fireEvent.click(screen.getByRole("button", { name: "I need it on Saturday at 5." }));
    expect(await screen.findByText("Confirm the Saturday order", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getByText("High")).toBeInTheDocument();
  });

  it("blocks the call outside hours or without consent", () => {
    render(<RulesCheck />);
    expect(screen.getByRole("status")).toHaveTextContent("Calling now");
    fireEvent.change(screen.getByRole("slider"), { target: { value: "21" } });
    expect(screen.getByRole("status")).toHaveTextContent("Call blocked");
    fireEvent.change(screen.getByRole("slider"), { target: { value: "20" } });
    expect(screen.getByRole("status")).toHaveTextContent("Calling now");
    fireEvent.click(screen.getByRole("switch", { name: /gave consent/ }));
    expect(screen.getByText("No consent from this person")).toBeInTheDocument();
  });

  it("finds the plan that covers the minutes", () => {
    render(<PlanFinder cta="/register" />, { wrapper: MemoryRouter });
    expect(screen.getByText("Starter plan")).toBeInTheDocument(); // 15 x 2 x 26 = 780
    fireEvent.change(screen.getByRole("slider", { name: /Calls a day/ }), { target: { value: "100" } });
    expect(screen.getByText("Growth plan")).toBeInTheDocument(); // 5,200
    expect(screen.getByText(/other 200 minutes/)).toBeInTheDocument();
  });
});
