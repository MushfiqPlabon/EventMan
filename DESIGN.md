# EventMan Design System (`Liquid Glass` + `Neon`)

## Visual Architecture & Three Themes

EventMan ships a unified **Apple Liquid Glass** material hierarchy across three switchable themes (`Light`, `Dark`, and `Neon`), persisted in `localStorage` and selected via the header Native Popover switcher:

- **Light (Liquid Crystal Daylight):** Translucent crystalline surfaces (`oklch(1 0 0 / 0.72)` + `backdrop-filter: blur(22px) saturate(180%)`), specular top rim highlights, and International Cobalt (`oklch(0.46 0.20 260)`) accents refracting over soft sky/iris daylight orbs.
- **Dark (Smoked Obsidian Glass):** Deep slate-navy ground (`oklch(0.135 0.020 258)`), smoked translucent panels (`oklch(0.20 0.022 255 / 0.70)`), hairline specular top rims, and luminous Cobalt accents over sapphire stage light pools.
- **Neon (`practice-NeonBar` Cyber-Glass):** Distilled from `practice-NeonBar` (`#080814` canvas, Cyan `#00e0ff` → Electric Violet `#c066ff` gradients, Electric Mint `#00f068`, Neon Amber `#ffbe3d`, Laser Crimson `#ff3377`), translucent frosted glass (`rgba(14, 15, 34, 0.72)`), `Electrolize` display typography, and slow ambient radial light pools — engineered for full **WCAG 2.2 AA** contrast (`>= 4.5:1` text, `>= 3:1` UI borders).

Two surface modes govern layout density:

- **Persuade** (`home`, `event_list`, `event_detail`, `category_list`, `pages/*`): Atmospheric `.hero-stage`, editorial display scale, `/` quick search, one-click category/schedule filter pills, perforated ticket-pass cards, and authored date-poster fallbacks.
- **Operate** (`dashboards/*`, `checkout`, `payment_*`, `*_form`, `participant_list`, `account/*`, `allauth/*`): Disciplined UI scale, keyboard-scrollable `django-tables2` ledgers (`aria-sort`, right-aligned `tabular-nums`, monospace IDs), WCAG 2.2.2 live-poll Pause/Resume controls, and admission stub checkout.

## Typography & Self-Hosted Fonts

- **Display (`--font-display`):** `Bricolage Grotesque` variable WOFF2 (`200–800`) in Light/Dark; switched to self-hosted `Electrolize` (`400`) in Neon (`static/dist/fonts/electrolize-latin.woff2`).
- **UI & Body (`--font-sans`):** `Public Sans` variable WOFF2 (`100–900`, `65ch` prose cap).
- **Numerals:** `tabular-nums` on prices, KPIs, pagination, dates, and ledger totals.

## Accessibility Guarantees

- **`prefers-reduced-motion: reduce`:** Disables ambient orb drift, blur materialization, card hover lift, and live-dot pulse; retains opacity feedback.
- **`prefers-reduced-transparency: reduce`:** Switches `--card`, `--chrome`, and `--popover-glass` to solid backgrounds and disables `backdrop-filter`.
- **`prefers-contrast: more`:** Enforces opaque high-contrast surfaces and stronger control boundaries.
