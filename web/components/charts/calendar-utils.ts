// Pure, framework-free helpers for the GitHub-style daily-PnL calendar
// (spec §9.1 hand-rolled heatmap). All date math is UTC so the grid is
// deterministic regardless of the viewer's timezone — `day` strings from the
// backend are "YYYY-MM-DD" calendar dates.

import type { CalendarCell } from "@/lib/types";

export const MONTHS = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
] as const;

const MS_PER_DAY = 86_400_000;

/** One square in the heatmap. Padding cells (before Jan 1 / after Dec 31) have inYear=false. */
export interface HeatmapDay {
  date: string; // "" for padding cells
  inYear: boolean;
  cell: CalendarCell | null; // backend data when present, else null (no activity)
}

export interface CalendarGrid {
  /** Columns = weeks; each inner array is length 7, index = weekday (0=Sun … 6=Sat). */
  weeks: HeatmapDay[][];
  /** Column index → month label, emitted once per month boundary. */
  monthLabels: { col: number; label: string }[];
  /** Largest |realized_pnl| across populated cells — the color-ramp denominator. */
  maxAbsPnl: number;
}

function pad2(n: number): string {
  return n < 10 ? `0${n}` : `${n}`;
}

function isoUTC(d: Date): string {
  return `${d.getUTCFullYear()}-${pad2(d.getUTCMonth() + 1)}-${pad2(d.getUTCDate())}`;
}

function emptyDay(): HeatmapDay {
  return { date: "", inYear: false, cell: null };
}

/**
 * Lay out a calendar year as week-columns of 7 weekday-rows (Sun→Sat), aligning
 * Jan 1 to its weekday with leading/trailing padding so the grid is rectangular.
 */
export function buildCalendarGrid(cells: CalendarCell[], year: number): CalendarGrid {
  const byDay = new Map<string, CalendarCell>();
  let maxAbsPnl = 0;
  for (const c of cells) {
    byDay.set(c.day, c);
    const v = Math.abs(Number(c.realized_pnl));
    if (Number.isFinite(v) && v > maxAbsPnl) maxAbsPnl = v;
  }

  const start = new Date(Date.UTC(year, 0, 1));
  const end = new Date(Date.UTC(year, 11, 31));
  const weeks: HeatmapDay[][] = [];
  let current: HeatmapDay[] = [];

  for (let i = 0; i < start.getUTCDay(); i++) current.push(emptyDay());
  for (let t = start.getTime(); t <= end.getTime(); t += MS_PER_DAY) {
    const d = new Date(t);
    const iso = isoUTC(d);
    current.push({ date: iso, inYear: true, cell: byDay.get(iso) ?? null });
    if (d.getUTCDay() === 6) {
      weeks.push(current);
      current = [];
    }
  }
  if (current.length > 0) {
    while (current.length < 7) current.push(emptyDay());
    weeks.push(current);
  }

  return { weeks, monthLabels: monthLabelsFor(weeks), maxAbsPnl };
}

function monthLabelsFor(weeks: HeatmapDay[][]): { col: number; label: string }[] {
  const labels: { col: number; label: string }[] = [];
  let lastMonth = -1;
  weeks.forEach((week, col) => {
    const firstReal = week.find((d) => d.inYear);
    if (!firstReal) return;
    const month = Number(firstReal.date.slice(5, 7)) - 1;
    if (month !== lastMonth) {
      labels.push({ col, label: MONTHS[month] });
      lastMonth = month;
    }
  });
  return labels;
}

/**
 * Signed intensity bucket for a day's PnL: 0 (flat/empty) or ±1…±4. The sign
 * picks the green/red ramp; the magnitude picks the opacity step.
 */
export function pnlLevel(value: number, maxAbs: number): number {
  if (!Number.isFinite(value) || value === 0 || maxAbs <= 0) return 0;
  const frac = Math.min(Math.abs(value) / maxAbs, 1);
  const magnitude = Math.max(1, Math.ceil(frac * 4));
  return value > 0 ? magnitude : -magnitude;
}
