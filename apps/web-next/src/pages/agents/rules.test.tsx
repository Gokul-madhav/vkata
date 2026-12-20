import { fireEvent, render, screen } from "@testing-library/react";
import { useEffect, useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AgentConfig, Catalog } from "../../api/agents";
import i18n from "../../i18n";
import { withoutBlankLines } from "../../lib/agentDraft";
import { RulesSection } from "./RulesSection";

const START = {
  conversation_rules: ["Never quote a price.", "Be polite."],
  objection_handling: [{ objection: "Too expensive", response: "We have monthly plans." }],
  closing_instructions: "Thank them.",
  end_call_conditions: ["The caller says goodbye."],
  handoff: { enabled: true, rules: "", transfer_number: null },
  max_call_duration_s: 330,
  silence_timeout_s: 8,
  silence_reprompts: 1,
} as unknown as AgentConfig;

const seen = vi.fn<(c: AgentConfig) => void>();
const now = () => seen.mock.lastCall?.[0] ?? START;
function Harness({ disabled }: { disabled?: boolean }) {
  const [config, setConfig] = useState(START);
  useEffect(() => seen(config), [config]);
  return <RulesSection config={config} set={(p) => setConfig((c) => ({ ...c, ...p }))} catalog={{} as Catalog} disabled={disabled} />;
}

describe("conversation rules", () => {
  beforeEach(() => i18n.changeLanguage("en"));

  it("reads like a page, with no text boxes until something is clicked", () => {
    render(<Harness />);
    expect(screen.queryAllByRole("textbox")).toHaveLength(0);
    expect(screen.queryAllByRole("spinbutton")).toHaveLength(0);
    expect(screen.getByText("We have monthly plans.")).toBeInTheDocument();
    expect(screen.getByText("5 min 30 sec")).toBeInTheDocument();
  });

  it("changes a rule, starts the next with Enter, and drops one left empty", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "Be polite." }));
    expect(screen.getByLabelText("Rule 2")).toHaveFocus();
    fireEvent.change(screen.getByLabelText("Rule 2"), { target: { value: "Be kind." } });
    fireEvent.keyDown(screen.getByLabelText("Rule 2"), { key: "Enter" });
    expect(screen.getByLabelText("Rule 3")).toHaveFocus();
    expect(withoutBlankLines(now()).conversation_rules).toEqual(["Never quote a price.", "Be kind."]);
    fireEvent.keyDown(screen.getByLabelText("Rule 3"), { key: "Escape" });
    expect(now().conversation_rules).toEqual(["Never quote a price.", "Be kind."]);
  });

  it("opens the right rule after an emptied one above it is dropped", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "Never quote a price." }));
    fireEvent.change(screen.getByLabelText("Rule 1"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Be polite." }));
    expect(screen.getByLabelText("Rule 1")).toHaveValue("Be polite.");
    expect(screen.getByLabelText("Rule 1")).toHaveFocus();
  });

  it("edits doubts, the transfer number and the limits", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: /Too expensive/ }));
    fireEvent.change(screen.getByLabelText("Agent replies"), { target: { value: "I understand." } });
    expect(now().objection_handling).toEqual([{ objection: "Too expensive", response: "I understand." }]);
    fireEvent.click(screen.getByRole("button", { name: /Transfer number.*Needs text/ }));
    fireEvent.change(screen.getByLabelText("Transfer number"), { target: { value: "+91 98765-43210" } });
    expect(now().handoff.transfer_number).toBe("+919876543210");
    fireEvent.change(screen.getByLabelText("Longest call"), { target: { value: "600" } });
    expect(now().max_call_duration_s).toBe(600);
  });

  it("lets a viewer read but not change", () => {
    render(<Harness disabled />);
    expect(screen.queryByRole("button", { name: "Add rule" })).not.toBeInTheDocument();
    expect(screen.queryAllByRole("slider")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Be polite." }));
    expect(screen.getByLabelText("Rule 2")).toHaveAttribute("readonly");
  });
});
