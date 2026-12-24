import { describe, expect, it } from "vitest";

import { firstName } from "./names";

describe("firstName", () => {
  it.each([
    ["Dr Kavya Rao", "Kavya"],
    ["Dr. Kavya Rao", "Kavya"],
    ["Dr.Kavya Rao", "Kavya"],
    ["Prof. Dr. Anil", "Anil"],
    ["SMT Lakshmi Devi", "Lakshmi"],
    ["Shri Ram", "Ram"],
    ["  Ravi  Kumar", "Ravi"],
    ["Drishti Shah", "Drishti"],
    ["K. Srinivas", "K."],
    ["Dr", "Dr"],
    ["", ""],
    [undefined, ""],
  ])("%s -> %s", (full, first) => {
    expect(firstName(full)).toBe(first);
  });
});
