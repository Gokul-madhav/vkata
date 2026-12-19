import { fireEvent, render, screen } from "@testing-library/react";
import { useEffect, useState } from "react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AgentConfig, Catalog } from "../../api/agents";
import i18n from "../../i18n";
import { condition, joinStep, splitStep } from "../../lib/callStep";
import { FlowSection } from "./FlowSection";

const START = {
  greeting: "Hello, am I speaking with Ravi?",
  end_call_conditions: ["The caller says goodbye."],
  call_flow: [
    { label: "Reason", instructions: "Say why you call. For example: 'You clicked our ad, right?'", move_on_when: "once they agree to talk" },
    { label: "Budget", instructions: "Ask the budget.", move_on_when: "" },
  ],
  capture_fields: [
    { key: "budget", label: "Budget range", hint: "In lakhs", kind: "number", choices: [], required: true },
    { key: "bhk", label: "BHK type", hint: "", kind: "choice", choices: ["2 BHK", "3 BHK"], required: false },
  ],
} as unknown as AgentConfig;

const seen = vi.fn<(c: AgentConfig) => void>();
const now = () => seen.mock.lastCall?.[0] ?? START;
function Harness({ disabled }: { disabled?: boolean }) {
  const [config, setConfig] = useState(START);
  useEffect(() => seen(config), [config]);
  return (
    <MemoryRouter>
      <FlowSection config={config} set={(p) => setConfig((c) => ({ ...c, ...p }))} catalog={{} as Catalog} disabled={disabled} />
    </MemoryRouter>
  );
}

describe("call flow", () => {
  beforeEach(() => i18n.changeLanguage("en"));

  it("reads like a script, with no text boxes until a step is opened", () => {
    render(<Harness />);
    expect(screen.queryAllByRole("textbox")).toHaveLength(0);
    expect(screen.getByText("Hello, am I speaking with Ravi?")).toBeInTheDocument();
    expect(screen.getByText("You clicked our ad, right?")).toBeInTheDocument(); // said line, apart from the instruction
    expect(screen.getByText("Say why you call.")).toBeInTheDocument();
    expect(screen.getByText("Next when they agree to talk")).toBeInTheDocument();
    expect(screen.getByText("The caller says goodbye.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Change greeting" })).toHaveAttribute("href", "/?tab=voice");
  });

  it("edits one step at a time and keeps the sample line in the saved format", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: /^Reason/ }));
    expect(screen.getByLabelText("Name of step 1")).toHaveFocus();
    fireEvent.change(screen.getByLabelText("What the agent does"), { target: { value: "Say hello first. " } });
    expect(screen.getByLabelText("What the agent does")).toHaveValue("Say hello first. "); // a trailing space survives typing
    fireEvent.change(screen.getByLabelText("What the agent does"), { target: { value: "Say hello first." } });
    fireEvent.change(screen.getByLabelText("It could say"), { target: { value: "It's Asha, hi!" } });
    expect(now().call_flow[0]?.instructions).toBe("Say hello first. For example: 'It's Asha, hi!'");
    fireEvent.click(screen.getByRole("button", { name: /^Budget\s*Ask/ }));
    expect(screen.getAllByRole("button", { name: "Done" })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Move step 2 up" }));
    expect(now().call_flow.map((s) => s.label)).toEqual(["Budget", "Reason"]);
    expect(screen.getByLabelText("Name of step 1")).toHaveValue("Budget"); // the moved step stays open
    fireEvent.click(screen.getByRole("button", { name: "Remove step 1" }));
    expect(now().call_flow.map((s) => s.label)).toEqual(["Reason"]);
    expect(screen.queryAllByRole("textbox")).toHaveLength(0);
  });

  it("adds a step and says when it still needs words", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "Add step" }));
    expect(screen.getByLabelText("Name of step 3")).toHaveFocus();
    fireEvent.keyDown(screen.getByLabelText("Name of step 3"), { key: "Escape" });
    expect(screen.getByRole("button", { name: /New step.*Needs text/ })).toBeInTheDocument();
  });

  it("edits details: type, options and importance", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: /BHK type/ }));
    fireEvent.change(screen.getByLabelText("Options"), { target: { value: "1 BHK, 2 BHK, 2 BHK," } });
    expect(now().capture_fields[1]?.choices).toEqual(["1 BHK", "2 BHK"]);
    fireEvent.click(screen.getByLabelText("Important"));
    expect(now().capture_fields[1]?.required).toBe(true);
    fireEvent.click(screen.getByLabelText("Yes / no"));
    expect(now().capture_fields[1]).toMatchObject({ kind: "yes_no", choices: [] });
    fireEvent.click(screen.getByRole("button", { name: "Add detail" }));
    expect(new Set(now().capture_fields.map((f) => f.key)).size).toBe(3);
  });

  it("lets a viewer open and read a step but not change it", () => {
    render(<Harness disabled />);
    expect(screen.queryByRole("button", { name: "Add step" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Reason/ }));
    expect(screen.getByLabelText("What the agent does")).toHaveAttribute("readonly");
    expect(screen.queryByRole("button", { name: "Remove step 1" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Done" })).toHaveFocus();
  });

  it("splits and joins a step without losing anything", () => {
    for (const s of ["", "Ask.", "Ask, for example this month. For example: 'When?'", "For example: 'Hi'", "Odd For example: no quotes", "A. For example: 'it's ok'\nthen more"]) {
      const { what, example } = splitStep(s);
      expect(joinStep(what, example)).toBe(s);
    }
    expect(condition("Once you know")).toBe("you know");
  });
});
