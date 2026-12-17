# EventMan Design System (`Liquid Glass` + `Smoked Graphite Dark` + `Neon`)

## Visual Architecture & Three Distinct Themes

EventMan ships a specular **Liquid Glass** web material system across three sharply differentiated themes, persisted in `localStorage` and selected via the header Native Popover switcher:

- **Light (Liquid Crystal Daylight):** Crisp cool daylight ground (`oklch(0.965 0.012 248)`), translucent white glass (`oklch(1 0 0 / 0.72)`), International Cobalt accent, `12px` card / `8px` control radii, and pastel sky/iris daylight orbs.
- **Dark (Smoked Graphite Glass):** Restrained pure charcoal-graphite palette (`#0d0e12` ground, `rgba(22, 24, 30, 0.72)` smoked glass, `#6d92ff` neutral-slate indigo accent, subtle silver monochrome refraction, `12px` card / `8px` control radii, zero neon glow).
- **Neon (`practice-NeonBar` Cyber-Glass):** Unmistakably bold nightlife geometry distilled from `practice-NeonBar`: pitch-black-to-violet gradient canvas (`linear-gradient(135deg, #090817, #000000, #14071d)`), oversized drifting Cyan (`#00e0ff`) / Violet (`#ae00ff`) / Acid Green (`#00ff66`) ambient orbs, `24px` pillowy glass cards (`rgba(5, 6, 20, 0.58)`), `9999px` full-pill glowing cyan buttons/inputs, **Electrolize** display typography with Purple/Cyan hero bloom, Emerald section headings, Neon Orange (`#ffba26`) `.neon-metric` counters/prices, and Cyan→Violet gradient CTAs — verified **WCAG 2.2 AA** (`>= 5.80:1` text, `>= 11.5:1` input/button boundaries).

Notice per CSS specification: all translucent glass panels (`backdrop-filter: blur(...) saturate(...) contrast(1.04)` + specular `::before`/`::after` caustic layers) are **web frosted-glass approximations** inspired by Apple Liquid Glass, not official Apple platform APIs.

## Typography & Self-Hosted Fonts

- **Display (`--font-display`):** `Bricolage Grotesque` variable WOFF2 (`200–800`) in Light/Dark; switched to self-hosted `Electrolize` (`400`) in Neon (`static/dist/fonts/electrolize-latin.woff2`).
- **UI & Body (`--font-sans`):** `Public Sans` variable WOFF2 (`100–900`, `65ch` prose cap).
- **Numerals:** `tabular-nums` on prices, KPIs, pagination, dates, and ledger totals.

## Accessibility Guarantees

- **`prefers-reduced-motion: reduce`:** Disables `[data-enter]` fade/lift, Neon title glow animation, ambient orb drift, blur materialization, card hover lift, and live-dot pulse; retains opacity feedback.
- **`prefers-reduced-transparency: reduce`:** Switches `--card`, `--chrome`, and `--popover-glass` to opaque solid tokens and strips `backdrop-filter` and specular pseudo-layers.
- **`prefers-contrast: more`:** Enforces opaque high-contrast surfaces and stronger control boundaries.
