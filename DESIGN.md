# EventMan Design System (`Civic Box Office`)

## Visual Direction

EventMan follows **Civic Box Office & Cultural Programme**: crisp mineral-paper grounds, solid elevated card surfaces (backdrop blur restricted to the sticky top navigation bar), hairline structural borders, and **International Cobalt** (`oklch` hue `258–260`) as the single committed action accent.

Two distinct surface modes organize the product:

- **Persuade** (`home`, `event_list`, `event_detail`, `category_list`, `pages/*`): Expressive editorial display headings (**Bricolage Grotesque**), working search and quick category filters directly in the first viewport, tabular calendar date-stamps (`DEC / 14`), and authored typographic date posters for imageless events.
- **Operate** (`dashboards/*`, `checkout`, `payment_*`, `*_form`, `participant_list`, `account/*`, `allauth/*`): Disciplined UI typography (**Public Sans**), structured KPI strips, keyboard-accessible `django-tables2` ledgers with right-aligned `tabular-nums` financial and count columns, live-polling pause controls, and a perforated **Box-Office Admission Stub** for checkout and payment receipts.

## Color Tokens (`oklch`, 100% sRGB In-Gamut, WCAG 2.2 AA Verified)

| Semantic Role | Light Value | Dark Value | Verified Contrast |
| --- | --- | --- | --- |
| `--background` | `oklch(0.985 0.004 250)` | `oklch(0.155 0.015 255)` | Foreground `17.69:1` / `16.90:1` |
| `--card` | `oklch(1 0 0)` | `oklch(0.205 0.018 255)` | Foreground `21.00:1` / `15.49:1` |
| `--muted` / `--secondary` | `oklch(0.955 0.008 250)` | `oklch(0.255 0.020 255)` | Muted ink `6.25:1` / `6.36:1` |
| `--primary` (Cobalt accent) | `oklch(0.48 0.19 260)` | `oklch(0.70 0.15 258)` | On primary `6.50:1` / `7.31:1` |
| `--destructive` (Vermilion) | `oklch(0.50 0.19 25)` | `oklch(0.66 0.18 25)` | On destructive `6.34:1` / `5.90:1` |
| `--input` (UI boundary) | `oklch(0.58 0.018 250)` | `oklch(0.52 0.022 250)` | Against card `4.27:1` / `3.26:1` |
| `--success` / `--success-soft` | `oklch(0.44 0.095 155)` / `0.94` | `oklch(0.72 0.12 155)` / `0.26` | Text `7.11:1` / `9.25:1` (L), `8.32:1` / `9.71:1` (D) |
| `--warning-soft` | `oklch(0.93 0.06 85)` | `oklch(0.29 0.05 75)` | Warning text `8.99:1` / `9.84:1` |

## Typography & Self-Hosted Fonts

- **Display (`--font-display`):** Self-hosted `Bricolage Grotesque` variable WOFF2 (`200–800`), Latin subset (`static/dist/fonts/bricolage-grotesque-latin.woff2`), unitless tight display leading (`1.08–1.2`), balanced wrapping.
- **UI & Body (`--font-sans`):** Self-hosted `Public Sans` variable WOFF2 (`100–900`), Latin subset (`static/dist/fonts/public-sans-latin.woff2`), prose measure capped at `65ch`, body leading `1.5–1.6`.
- **Numerals & Codes:** `font-variant-numeric: tabular-nums` on all prices, currency totals, ticket quantities, KPI figures, pagination, and date numerals; monospace reserved for transaction references.
- **Mobile Input Guard:** All editable inputs render at `16px` (`text-base`) below `sm` and `14px` (`sm:text-sm`) on desktop to prevent iOS Safari auto-zoom.

## Surfaces, Icons & Motion

- **Images:** Full-bleed aspect containers with `outline-1 -outline-offset-1 outline-black/10 dark:outline-white/10`.
- **Icons:** Inline `currentColor` SVGs with consistent `1.75` stroke weight and `shrink-0` alignment; zero emojis.
- **Motion:** Exponential `--ease-out: cubic-bezier(0.23, 1, 0.32, 1)`; GPU-only `transform`/`opacity` animations (`#global-progress-bar` via `scaleX`, `:not(:disabled):active` press scale `0.96`, `@starting-style` popover/toast entry, 1-frame transition suppression on dark-mode toggle); spatial transforms gated by `@media (prefers-reduced-motion: no-preference)`.
