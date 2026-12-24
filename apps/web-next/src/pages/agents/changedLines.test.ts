import { expect, it } from "vitest";

import { changedLines } from "./changedLines";

const step = (label: string, instructions: string) => ({ label, instructions });

it("shows only the lines of a list that changed", () => {
  const before = [step("Greet", "Say hello"), step("Price", "Tell the price"), step("Close", "Say bye")];
  const after = [step("Greet", "Say hello"), step("Price", "Tell the price in rupees"), step("Close", "Say bye"), step("Email", "Ask for it")];
  expect(changedLines(before, after)).toEqual({
    removed: ["• Price: Tell the price"],
    added: ["• Price: Tell the price in rupees", "• Email: Ask for it"],
  });
  expect(changedLines(["a", "a"], ["a"])).toEqual({ removed: ["• a"], added: [] });
  expect(changedLines([], ["a"])).toEqual({ removed: [], added: ["• a"] });
  expect(changedLines(["a", "b"], ["b", "a"])).toEqual({ removed: [], added: [] }); // only the order: shown in full
});
