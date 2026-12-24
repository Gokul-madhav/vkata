import { describe, expect, it } from "vitest";

import { toCsv } from "../components/kit";
import { collectPages, collectRows } from "./exportRows";

const all = Array.from({ length: 90 }, (_, i) => ({ id: String(i) }));

describe("export of a whole list", () => {
  it("reads every page once, by number or by cursor", async () => {
    const pages = await collectPages(async (p) => ({ items: all.slice((p - 1) * 25, p * 25), total: 90, page_size: 25 }));
    expect(pages).toEqual({ rows: all, cut: false });
    const cursors = await collectRows<{ id: string }, number>(async (at) => {
      const from = at ?? 0;
      return { items: all.slice(from, from + 40), next: from + 40 < 90 ? from + 40 : null };
    });
    expect(cursors.rows).toHaveLength(90);
  });

  it("stops at the limit and says so", async () => {
    const r = await collectRows<{ id: string }, number>(async (at) => ({ items: all.slice(at ?? 0, (at ?? 0) + 40), next: (at ?? 0) + 40 }), 50);
    expect(r.rows).toHaveLength(50);
    expect(r.cut).toBe(true);
  });

  it("keeps phone numbers and stops formulas", () => {
    const col = [{ key: "a", header: "A", cell: () => null, csv: (r: { id: string }) => r.id }];
    const rows = ["+919876543210", "+91 ••••• 43210", "=1+1", "-2", "@x", "+cmd"].map((id) => ({ id }));
    expect(toCsv(col, rows).split("\n").slice(1)).toEqual(["+919876543210", "+91 ••••• 43210", "'=1+1", "-2", "'@x", "'+cmd"]);
  });
});
