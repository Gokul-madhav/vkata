import { describe, expect, it } from "vitest";

import { greetingMismatch } from "./greeting";

describe("greeting language", () => {
  it.each([
    ["Hi, am I speaking with {{name}}?", "te-IN", true],
    ["హలో అండి, {{name}} గారేనా?", "te-IN", false],
    ["హలో అండి, Kavya from Digiclove", "te-IN", false],
    ["హలో అండి", "en-IN", true],
    ["హలో అండి", "hi-IN", true],
    ["{{name}}?", "te-IN", false],
    ["", "te-IN", false],
    ["Hello", "en-IN", false],
    ["హలో అండి, నేను Kavya.", "en-IN", true],
    ["Namaste నమస్తే, this is Kavya", "en-IN", false],
  ])("%s in %s: %s", (text, lang, wrong) => {
    expect(greetingMismatch(text, lang)).toBe(wrong);
  });
});
