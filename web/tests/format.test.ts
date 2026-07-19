import { describe, expect, it } from "vitest";

import {
  formatCompact,
  formatCompactCurrency,
  formatCurrency,
  formatNumber,
  formatPercent,
  formatSignedCurrency,
  formatSignedPercent,
  pnlColorClass,
  pnlGlyph,
  pnlSign,
} from "@/lib/format";

describe("formatCurrency", () => {
  it("formats numbers and decimal strings to USD", () => {
    expect(formatCurrency(1450.2)).toBe("$1,450.20");
    expect(formatCurrency("1450.2")).toBe("$1,450.20");
  });

  it("renders an em dash for null/invalid input", () => {
    expect(formatCurrency(null)).toBe("—");
    expect(formatCurrency(undefined)).toBe("—");
    expect(formatCurrency("")).toBe("—");
    expect(formatCurrency("not-a-number")).toBe("—");
  });
});

describe("formatCompactCurrency / formatCompact", () => {
  it("uses compact notation", () => {
    expect(formatCompactCurrency(1500)).toBe("$1.5K");
    expect(formatCompact(1200000)).toBe("1.2M");
  });
});

describe("formatPercent", () => {
  it("treats input as already-scaled by default", () => {
    expect(formatPercent(42)).toBe("42.0%");
  });

  it("scales fractions when isRatio is set", () => {
    expect(formatPercent(0.42, { isRatio: true })).toBe("42.0%");
  });

  it("respects digits", () => {
    expect(formatPercent(42.555, { digits: 2 })).toBe("42.55%");
  });

  it("handles null", () => {
    expect(formatPercent(null)).toBe("—");
  });
});

describe("formatNumber", () => {
  it("formats with fixed digits and grouping", () => {
    expect(formatNumber(1234.5, 2)).toBe("1,234.50");
    expect(formatNumber(11.36, 0)).toBe("11");
  });
});

describe("P/L sign helpers", () => {
  it("classifies sign", () => {
    expect(pnlSign(5)).toBe("pos");
    expect(pnlSign(-5)).toBe("neg");
    expect(pnlSign(0)).toBe("flat");
    expect(pnlSign(null)).toBe("flat");
  });

  it("maps to the dedicated P/L color classes (not brand accent)", () => {
    expect(pnlColorClass(5)).toBe("text-profit");
    expect(pnlColorClass(-5)).toBe("text-loss");
    expect(pnlColorClass(0)).toBe("text-flat");
  });

  it("pairs color with a directional glyph for a11y", () => {
    expect(pnlGlyph(5)).toBe("▲");
    expect(pnlGlyph(-5)).toBe("▼");
    expect(pnlGlyph(0)).toBe("—");
  });
});

describe("signed formatters", () => {
  it("prefixes a + for positive deltas", () => {
    expect(formatSignedCurrency(12.5)).toBe("+$12.50");
    expect(formatSignedCurrency(-12.5)).toBe("-$12.50");
    expect(formatSignedPercent(4.2)).toBe("+4.2%");
    expect(formatSignedPercent(-4.2)).toBe("-4.2%");
  });
});
