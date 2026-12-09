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
});
