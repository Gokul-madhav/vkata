/** Everything behind a list, page after page, for a CSV file. */

/** The most rows one file gets; the person is told when there were more. */
export const EXPORT_LIMIT = 10_000;

export interface ExportRows<T> {
  rows: T[];
  /** More rows match than the file holds. */
  cut: boolean;
}

/** `load` gets the place to go on from (null first) and gives the next one (null = the end).
 * Rows that move to another page meanwhile are kept once. */
export async function collectRows<T extends { id: string }, P>(
  load: (at: P | null) => Promise<{ items: T[]; next: P | null }>,
  limit = EXPORT_LIMIT,
): Promise<ExportRows<T>> {
  const seen = new Map<string, T>();
  let at: P | null = null;
  do {
    const page: { items: T[]; next: P | null } = await load(at);
    for (const r of page.items) seen.set(r.id, r);
    at = page.items.length > 0 ? page.next : null;
  } while (at !== null && seen.size < limit);
  return { rows: [...seen.values()].slice(0, limit), cut: at !== null || seen.size > limit };
}

/** The same for lists with page numbers and a total. */
export const collectPages = <T extends { id: string }>(load: (page: number) => Promise<{ items: T[]; total: number; page_size: number }>) =>
  collectRows<T, number>(async (at) => {
    const page = at ?? 1;
    const r = await load(page);
    return { items: r.items, next: page * r.page_size < r.total ? page + 1 : null };
  });
