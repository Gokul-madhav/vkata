import { describe, expect, it } from "vitest";

import en from "./locales/en.json";
import hi from "./locales/hi.json";
import te from "./locales/te.json";

type Tree = { [k: string]: string | Tree };

function flat(tree: Tree, prefix = ""): string[] {
  return Object.entries(tree).flatMap(([k, v]) => (typeof v === "string" ? [prefix + k] : flat(v, `${prefix}${k}.`)));
}

/** Every source file's text, read by Vite at test time. */
const SOURCES = import.meta.glob<string>(["../**/*.{ts,tsx}", "!../**/*.test.*"], { query: "?raw", import: "default", eager: true });

function texts(tree: Tree, prefix = ""): [string, string][] {
  return Object.entries(tree).flatMap(([k, v]) => (typeof v === "string" ? [[prefix + k, v] as [string, string]] : texts(v, `${prefix}${k}.`)));
}

/** The {{placeholders}} and <tags> of a text, in any order. */
const slots = (text: string) => (text.match(/\{\{\w+\}\}|<\/?\w+>/g) ?? []).sort().join(" ");

/** The way from sign-in to the first campaign: complete in every language. */
const MAIN_PATH = ["setup", "nextStep", "campaigns", "campaignForm", "compliance", "billing", "buy", "addon", "instant", "inbound", "access",
  "home", "welcome", "agents", "calls", "phoneCall", "callFailure", "campaign", "followups", "views", "chips"];

const PLURAL = /_(zero|one|two|few|many|other)$/;
const enKeys = new Set(flat(en as Tree).map((k) => k.replace(PLURAL, "")));

describe("translations", () => {
  it("has an English string for every literal t() key in the code", () => {
    const missing: string[] = [];
    for (const [file, text] of Object.entries(SOURCES)) {
      for (const m of text.matchAll(/\bt\(\s*"([a-zA-Z0-9_.-]+)"/g)) {
        const key = m[1] ?? "";
        if (!enKeys.has(key)) missing.push(`${key} (${file})`);
      }
    }
    expect(missing).toEqual([]);
  });

  it("has no Telugu or Hindi key that English lacks", () => {
    const all = new Set(flat(en as Tree));
    for (const tree of [te, hi]) expect(flat(tree as Tree).filter((k) => !all.has(k))).toEqual([]);
  });

  it("keeps every placeholder in Telugu and Hindi", () => {
    const english = new Map(texts(en as Tree));
    for (const tree of [te, hi]) {
      expect(texts(tree as Tree).filter(([k, v]) => slots(v) !== slots(english.get(k) ?? "")).map(([k]) => k)).toEqual([]);
    }
  });

  it("has the whole main path in Telugu and Hindi", () => {
    const needed = flat(en as Tree).filter((k) => MAIN_PATH.includes(k.split(".")[0] ?? ""));
    for (const tree of [te, hi]) {
      const has = new Set(flat(tree as Tree));
      expect(needed.filter((k) => !has.has(k))).toEqual([]);
    }
  });
});
