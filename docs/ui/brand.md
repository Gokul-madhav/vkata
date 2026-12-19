# Vakta brand

**Current look (2026-12-14): "Studio"**, asked for by the owner after comparing with a reference product's screens. It replaces direction A below. Built in `apps/web-next/src/styles/index.css`.

| Item | Choice |
|---|---|
| Frame | Soft grey `#F5F5F7` behind everything; the menu sits on it. The page is a white panel with 18 px corners and a thin border |
| Accent | Violet `#6D4AED` (light) / `#A68CFF` (dark); soft tint `#F1EDFE` |
| Hero | Deep plum gradient `#160E2A` → `#2A1950` with a soft violet glow; used for the Home describe box, the setup guide and tour accents |
| Type | Inter (bundled) for everything, Noto Sans Telugu / Devanagari for those scripts; small upper-case group labels in a monospace font |
| Mark | Four voice bars in a violet rounded tile + lower-case "vaktā" (the macron in the accent). Our own: not the reference product's logo |
| Corners | 14 px cards, 10 px controls, 20 px hero and tour cards |
| Status colours | Unchanged: green ok, amber attention, red blocked, grey neutral, turmeric hot/live. Never the accent |

Kept from before: colour never carries meaning alone; Telugu and Hindi are first-class; WCAG AA contrast.

---

## History: the two directions of 2026-12-03

Phase 11, Step 2 · 2026-12-03 · Status: A "Ink & Peacock" was chosen then; replaced by "Studio" on 2026-12-14.

Direction A is built into `apps/web-next` (tokens in `apps/web-next/src/styles/index.css`). The side-by-side preview page has been removed. Direction B is kept below for the record.

Built details beyond the table: turmeric is darkened to `#8A5D00` for text so it passes contrast; fonts are bundled with the app (no font CDN); Telugu and Hindi text use a taller line height. Telugu and Hindi UI strings were written by Claude and **need a native speaker's review** before customers see them.

The name: *vaktā* (वक्ता) means "the speaker" in Sanskrit, a fitting name for a voice agent. Both directions are clearly different from the benchmark: no purple, no dark gradient hero, no similar wordmark.

Rules shared by both directions:
- **Colour never carries meaning alone.** Every status (outcome, sentiment, tone, compliance) shows an icon and a word as well as a colour.
- **Telugu and Hindi are first-class.** Every font has a matching Telugu and Devanagari face, so mixed text doesn't jump between styles.
- **Semantic colours are fixed:** green = ok/allowed, amber = needs attention, red = blocked/failed, blue-grey = neutral. The brand accent is never used for status.
- WCAG AA contrast for all text in light and dark.

---

## A. "Ink & Peacock": calm, warm, editorial

**Mood:** a well-made notebook. Quiet, trustworthy, human. Reads like a report, not a cockpit. Best fit if your buyers are business owners who want to feel calm and in control.

| Item | Choice |
|---|---|
| Wordmark | `vaktā` in lower-case serif, with the long-a macron kept as the signature detail |
| Display type | Fraunces (headings, big numbers); Noto Serif Telugu / Devanagari for those scripts |
| Body type | Noto Sans + Noto Sans Telugu / Devanagari |
| Numbers | Tabular figures from Noto Sans |
| Accent | Peacock teal `#0F6E6E` (light) / `#4FC1B8` (dark) |
| Highlight | Turmeric `#C98A00` / `#E8B53C` for "live" and "hot lead" only |
| Neutrals | Warm paper `#FAF7F2`, surface `#FFFFFF`, ink `#1F1B16`; dark: `#15130F` / `#1E1B17` / `#EFE9DF` |
| Icons | Lucide, 1.5 px stroke, rounded |
| Illustrations | Flat paper-cut shapes in teal + turmeric + paper, no people's faces; e.g. a phone, a ledger, a kolam pattern |
| Density | Comfortable: 44 px table rows, generous white space |
| Motion | Soft and slow: 200 ms ease-out fades, no bounce |
| Corners | 10 px cards, 8 px controls |

## B. "Control Room": precise, dense, live

**Mood:** an operations console. Data-first, fast, a bit technical; the screen feels alive while calls run. Best fit if the main users are sales managers watching campaigns all day.

| Item | Choice |
|---|---|
| Wordmark | `VAKTA` in upper-case geometric sans, letter-spaced, with a 4-bar voice-signal mark in front |
| Display type | Anek Latin (with Anek Telugu / Anek Devanagari: one family for all three scripts) |
| Body type | Anek Latin, normal width |
| Numbers | JetBrains Mono for numbers, IDs, durations and costs |
| Accent | Rani pink `#B0245A` (light) / `#F06292` (dark) |
| Highlight | Signal cyan `#0E7490` / `#22D3EE` for "live" (waveforms, active calls) |
| Neutrals | Cool graphite: light `#F4F5F7` / `#FFFFFF` / ink `#0E1116`; dark-first `#0B0D10` / `#14171C` / `#E6E9EE` |
| Icons | Phosphor, regular weight, square ends |
| Illustrations | No pictures; line diagrams and waveforms drawn from real data |
| Density | Compact: 36 px rows, more columns on screen |
| Motion | Quick and functional: 120 ms, live counters tick, waveforms move only during a live call |
| Corners | 6 px cards, 4 px controls |

---

## What happens after you choose

The chosen direction becomes the design tokens (CSS variables + Tailwind theme) of the new app `apps/web-next` on port 5174 (Step 3). The old app on 5173 stays as it is. Anything here can be changed: a colour, a font, or a mix such as "A's colours with B's density".

## Colour preview: Persimmon and Crimson (2026-12-19, not chosen yet)

Open any page with `?look=persimmon` to try a warm orange look. Only that browser sees it. A small strip on the right edge switches between violet, orange and crimson, light and dark, and closes the preview. Colours: `src/styles/persimmon.css` and `src/styles/crimson.css` (`?look=crimson`: black buttons, pearl background, crimson only for the logo, the big Home box and the landing page, because red means "problem" in the app). Orange is for buttons and the selected item, always with dark text on it; orange words use a deeper shade; warnings are yellow. To keep it, make these values the default in `index.css`; to drop it, delete those files and `src/app/LookSwitch.tsx`.
