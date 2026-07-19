# 0002 — UI Elevation: "Ink & Brass" design system

Implementable spec for the Claude-design elevation pass. Direction chosen by the owner:
**elevate the current look** (keep dark-first finance-terminal DNA + shadcn structure; refine into a
distinctive *precision-instrument* identity). Approved design preview: the "Ink & Brass" Overview.

Precedence: owner's words → existing project system (`web/app/globals.css`, `web/tailwind.config.ts`)
→ this spec. Do **not** change the data contract (`web/lib/api.ts`, `web/lib/types.ts`) or page/route
structure. This is a styling + typography + component-treatment pass only.

## 1. Design tokens (replace the current values)

Current: hot-pink→coral gradient accent, purple-black ground, Fraunces + Inter, dark-only.
Elevate to: cooler ink ground, a single **brass** accent (replaces the gradient), mono tabular
figures, and a real light theme. Keep the shadcn HSL-CSS-var architecture.

### Dark (default) — `:root`
```
--background      : 216 22% 6%    /* #0B0D10 ink, cool bias */
--card            : 218 16% 9%    /* #13161B raised */
--popover         : 218 16% 9%
--secondary       : 217 14% 15%   /* hover/active surfaces */
--muted           : 217 14% 15%
--muted-foreground : 214 9% 58%   /* #8A919C chosen cool grey */
--foreground      : 214 15% 92%   /* #EAECEF */
--border          : 216 13% 17%   /* #232830 hairline */
--input           : 216 13% 17%
--primary         : 214 15% 92%
--primary-foreground : 216 22% 6%
--ring            : 41 62% 57%    /* brass focus */
--radius          : 0.625rem      /* tightened from 0.75rem */

/* accent = brass (single, restrained) */
--accent-brass    : 41 62% 57%    /* #D6A94E */
--accent-brass-soft : 41 62% 57% / .14

/* P/L semantics (separate from accent) */
--pnl-pos  : 152 50% 53%   /* #4CC38A refined green */
--pnl-neg  : 11 74% 60%    /* #E5674E clay-coral */
--pnl-flat : 214 9% 58%

/* chart series: gain, loss, brass, slate-blue, violet */
--chart-1 : 152 50% 53%
--chart-2 : 11 74% 60%
--chart-3 : 41 62% 57%
--chart-4 : 226 100% 71%   /* #6B8AFF */
--chart-5 : 261 68% 74%    /* #A98BEF */
```

### Light — `.light` / `:root[data-theme=light]` (ADD; app is currently dark-only)
```
--background 220 20% 97% (#F6F7F9) · --card 0 0% 100% · --secondary 220 16% 95%
--foreground 220 26% 10% (#131720) · --muted-foreground 220 9% 39% (#5A626E)
--border 220 16% 91% (#E4E7EC) · --ring 41 62% 44%
--accent-brass 41 62% 44% (#B4862B) · --pnl-pos 158 79% 33% (#12996B) · --pnl-neg 13 61% 51% (#CE5638)
--chart-1 158 79% 33% · --chart-2 13 61% 51% · --chart-3 41 62% 44% · --chart-4 226 55% 52% · --chart-5 261 46% 55%
```

Retire `--accent from/to` gradient + `.gradient-accent`. Replace the sidebar brand mark's gradient
swatch with a brass-on-surface mark (small ascending-tick glyph — a nod to the equity curve).

Wire a **theme toggle** (next-themes or a tiny cookie/class toggle) in the Topbar. Default dark.
Persist choice; respect `prefers-color-scheme` on first load.

## 2. Typography (next/font, self-hosted at build)

- **Display / headings** — `Fraunces` (keep; opsz + a 500–600 weight). Use for page titles, card
  titles, the login title. `text-wrap: balance` on headings.
- **Body / UI** — `Inter` (keep). Labels uppercase with `.08em` tracking at 10.5–11px.
- **Data / figures** — ADD `IBM Plex Mono` as `--font-mono`. Every number (KPI values, table cells,
  axis ticks, stats) uses mono with `font-variant-numeric: tabular-nums` and slight negative tracking.

Add a `.num` / Tailwind `font-mono tabular-nums` treatment and apply it to `KpiCard` values,
`MetricStat`, table numeric cells, chart tooltips/axes. This mono-figure treatment is the signature.

## 3. Component treatments

- **KpiCard**: uppercase brass-tinted-grey label; large mono value; P/L colored via `text-profit`/
  `text-loss`; optional delta pill (`bg-*-soft`). `emphasis` variant gets a 3px brass left-rule.
- **Charts** (`EquityCurveChart`, `DrawdownChart`, `ReturnsHistogram`, `CalibrationPlot`,
  `PnlCalendarHeatmap`, `CategoryBreakdownChart`): faint token grid; area fill = series color at low
  alpha; **emphasized brass endpoint dot** on equity/live series; tabular-mono axis + tooltip;
  drawdown as an underwater clay fill. Calibration plot: diagonal reference + Wilson band; treat as a
  hero (prediction-market signature). Keep Recharts; restyle via CSS vars + the shadcn chart wrapper.
- **Tables** (`TradesTable`, `PositionsTable`): hairline row separators (no zebra), hover = `secondary`,
  mono numeric right-aligned columns, **YES/NO + BUY/SELL as pill chips** (gain/loss soft bg), category
  as a small caption under the market title. Sticky header. Redeemable = brass "Redeemable" chip.
- **Shell** (`AppShell`, `Sidebar`, `Topbar`): quieter sidebar (active item = brass-soft bg + brass
  text + 2px brass indicator); Topbar holds range `FilterBar`, account chip (masked funder), theme
  toggle. Page header = Fraunces title + muted subtitle + right-aligned "as of" mono timestamp.
- **Feedback**: `LoadingSkeleton` shimmer in token greys; `EmptyState` with a one-line active-voice
  invitation ("No trades in this range. Widen the date range to see history."); error panels keep the
  existing red alert but on the new tokens.
- **Login**: elevated card on ink ground, brass primary button, Fraunces title.

## 4. Quality floor
Responsive to mobile (sidebar → Sheet, KPI grid reflows 6→3→2). Visible brass focus ring. Respect
`prefers-reduced-motion`. Keep all a11y labels. `pnpm typecheck && lint && test && build` stay green.

## 5. Out of scope
No data-layer/logic changes; no new pages; no chart library swap. Boldness spent in exactly one place:
brass + mono figures. Everything else stays quiet.
