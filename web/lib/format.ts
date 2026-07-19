// Centralized formatters + P/L coloring (spec §9.4 / §9.5).
// All numeric display uses tabular-nums at the component layer; these helpers
// only produce strings + semantic class/glyph hints. Money values arrive from
// the backend as Decimal-precision strings — we parse to Number ONLY for
// display, never for accumulation (exact math stays server-side).

export type Numeric = number | string | null | undefined;

function toNumber(value: Numeric): number | null {
  if (value === null || value === undefined || value === "") return null;
  const n = typeof value === "string" ? Number(value) : value;
  return Number.isFinite(n) ? n : null;
}

const USD = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const USD_COMPACT = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  maximumFractionDigits: 1,
});

/** USDC currency, two decimals. Returns an em dash for null/invalid. */
export function formatCurrency(value: Numeric): string {
  const n = toNumber(value);
  return n === null ? "—" : USD.format(n);
}

/** Compact currency for KPI hero numbers / axes (e.g. $1.5K, $1.2M). */
export function formatCompactCurrency(value: Numeric): string {
  const n = toNumber(value);
  return n === null ? "—" : USD_COMPACT.format(n);
}

/**
 * Percent display. Pass `isRatio: true` when the input is a fraction (0.42 →
 * "42.0%"); pass already-scaled percentages (e.g. backend `*_pct` fields) with
 * the default `isRatio: false` (42 → "42.0%").
 */
export function formatPercent(
  value: Numeric,
  { digits = 1, isRatio = false }: { digits?: number; isRatio?: boolean } = {}
): string {
  const n = toNumber(value);
  if (n === null) return "—";
  const pct = isRatio ? n * 100 : n;
  return `${pct.toFixed(digits)}%`;
}

/** Plain number with configurable fraction digits. */
export function formatNumber(value: Numeric, digits = 2): string {
  const n = toNumber(value);
  if (n === null) return "—";
  return new Intl.NumberFormat("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(n);
}

/** Compact integer-ish counts (1.2K, 3.4M). */
export function formatCompact(value: Numeric): string {
  const n = toNumber(value);
  if (n === null) return "—";
  return new Intl.NumberFormat("en-US", {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(n);
}

export type PnlSign = "pos" | "neg" | "flat";

/** Classify a numeric P/L value. null/invalid → "flat". */
export function pnlSign(value: Numeric): PnlSign {
  const n = toNumber(value);
  if (n === null || n === 0) return "flat";
  return n > 0 ? "pos" : "neg";
}

/**
 * Tailwind text-color class for a P/L value. Color is ALWAYS paired with a
 * sign glyph (see pnlGlyph) for colorblind/a11y safety — never color-only.
 */
export function pnlColorClass(value: Numeric): string {
  switch (pnlSign(value)) {
    case "pos":
      return "text-profit";
    case "neg":
      return "text-loss";
    default:
      return "text-flat";
  }
}

/** Directional glyph (▲ / ▼ / —) accompanying P/L color. */
export function pnlGlyph(value: Numeric): string {
  switch (pnlSign(value)) {
    case "pos":
      return "▲";
    case "neg":
      return "▼";
    default:
      return "—";
  }
}

/** Signed currency with an explicit leading +/- for deltas. */
export function formatSignedCurrency(value: Numeric): string {
  const n = toNumber(value);
  if (n === null) return "—";
  const sign = n > 0 ? "+" : "";
  return `${sign}${USD.format(n)}`;
}

/** Signed percent with an explicit leading +/- for deltas. */
export function formatSignedPercent(
  value: Numeric,
  opts: { digits?: number; isRatio?: boolean } = {}
): string {
  const n = toNumber(value);
  if (n === null) return "—";
  const sign = n > 0 ? "+" : "";
  return `${sign}${formatPercent(n, opts)}`;
}
