import { describe, expect, it } from "vitest";

import { buildCalendarGrid, pnlLevel } from "@/components/charts/calendar-utils";
import type { CalendarCell } from "@/lib/types";

const cell = (day: string, realized_pnl: string, trades = 1): CalendarCell => ({
  day,
  realized_pnl,
  trades,
  return_pct: null,
});

describe("buildCalendarGrid", () => {
  it("aligns Jan 1 to its UTC weekday with leading padding", () => {
    // 2021-01-01 was a Friday (UTC weekday 5).
    const grid = buildCalendarGrid([], 2021);
    expect(grid.weeks[0][5].date).toBe("2021-01-01");
    expect(grid.weeks[0].slice(0, 5).every((d) => !d.inYear)).toBe(true);
    expect(grid.weeks[0][6].date).toBe("2021-01-02");
  });

  it("covers every calendar day of a non-leap year", () => {
    const grid = buildCalendarGrid([], 2021);
    expect(grid.weeks.flat().filter((d) => d.inYear)).toHaveLength(365);
  });

  it("covers 366 days in a leap year", () => {
    const grid = buildCalendarGrid([], 2024);
    expect(grid.weeks.flat().filter((d) => d.inYear)).toHaveLength(366);
  });

  it("attaches backend cells and tracks the max absolute PnL", () => {
    const grid = buildCalendarGrid(
      [cell("2021-03-15", "120.5", 3), cell("2021-03-16", "-200")],
      2021
    );
    expect(grid.maxAbsPnl).toBe(200);
    const populated = grid.weeks.flat().find((d) => d.date === "2021-03-15");
    expect(populated?.cell?.trades).toBe(3);
    const empty = grid.weeks.flat().find((d) => d.date === "2021-03-17");
    expect(empty?.cell).toBeNull();
  });

  it("emits one month label per month at its boundary column", () => {
    const grid = buildCalendarGrid([], 2021);
    expect(grid.monthLabels).toHaveLength(12);
    expect(grid.monthLabels[0].label).toBe("Jan");
    expect(grid.monthLabels[11].label).toBe("Dec");
  });
});

describe("pnlLevel", () => {
  it("returns 0 for flat, empty, or zero-scale inputs", () => {
    expect(pnlLevel(0, 100)).toBe(0);
    expect(pnlLevel(50, 0)).toBe(0);
    expect(pnlLevel(Number.NaN, 100)).toBe(0);
  });

  it("buckets magnitude 1..4 and carries the sign", () => {
    expect(pnlLevel(100, 100)).toBe(4);
    expect(pnlLevel(-100, 100)).toBe(-4);
    expect(pnlLevel(50, 100)).toBe(2);
    expect(pnlLevel(-30, 100)).toBe(-2);
  });

  it("floors any nonzero PnL to at least level 1", () => {
    expect(pnlLevel(0.1, 100)).toBe(1);
    expect(pnlLevel(-0.1, 100)).toBe(-1);
  });
});
