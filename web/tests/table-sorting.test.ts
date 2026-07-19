import { describe, expect, it } from "vitest";

import { compareNumeric, toSortableNumber } from "@/components/tables/sorting";

describe("toSortableNumber", () => {
  it("parses Decimal-precision strings to numbers", () => {
    expect(toSortableNumber("12.5")).toBe(12.5);
    expect(toSortableNumber(-3)).toBe(-3);
  });

  it("sorts null / empty / non-numeric lowest", () => {
    expect(toSortableNumber(null)).toBe(Number.NEGATIVE_INFINITY);
    expect(toSortableNumber(undefined)).toBe(Number.NEGATIVE_INFINITY);
    expect(toSortableNumber("")).toBe(Number.NEGATIVE_INFINITY);
    expect(toSortableNumber("not-a-number")).toBe(Number.NEGATIVE_INFINITY);
  });
});

describe("compareNumeric", () => {
  it("orders Decimal strings NUMERICALLY, not lexically", () => {
    // Lexical compare would put "100" before "9"; numeric must not.
    expect(compareNumeric("100", "9")).toBe(1);
    expect(compareNumeric("9", "100")).toBe(-1);
  });

  it("handles negatives, mixed types, and equality", () => {
    expect(compareNumeric("-5", "5")).toBe(-1);
    expect(compareNumeric("5", 5)).toBe(0);
  });

  it("orders nulls before numbers", () => {
    expect(compareNumeric(null, "5")).toBe(-1);
  });

  it("produces a correct ascending order through Array.sort", () => {
    const values: Array<string | null> = ["100", "-5", "9", "20", null];
    values.sort(compareNumeric);
    expect(values).toEqual([null, "-5", "9", "20", "100"]);
  });
});
