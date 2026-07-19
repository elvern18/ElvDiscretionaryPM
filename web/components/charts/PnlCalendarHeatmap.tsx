"use client";

import * as React from "react";

import { cn } from "@/lib/utils";
import { EmptyState } from "@/components/feedback/EmptyState";
import { formatCurrency } from "@/lib/format";
import {
  buildCalendarGrid,
  pnlLevel,
  type HeatmapDay,
} from "@/components/charts/calendar-utils";
import type { CalendarHeatmap as CalendarHeatmapData } from "@/lib/types";

export interface PnlCalendarHeatmapProps {
  data: CalendarHeatmapData;
  className?: string;
}

const WEEKDAY_LABELS = ["", "Mon", "", "Wed", "", "Fri", ""];

// Opacity ramp per |level| (1..4). Color comes from the P/L vars.
const OPACITY = [0, 0.28, 0.5, 0.72, 1] as const;

// GitHub-style daily-PnL calendar — hand-rolled CSS grid, no extra dep (spec §9.1).
export function PnlCalendarHeatmap({ data, className }: PnlCalendarHeatmapProps) {
  const grid = React.useMemo(
    () => buildCalendarGrid(data.cells, data.year),
    [data.cells, data.year]
  );

  if (data.cells.length === 0) {
    return (
      <EmptyState
        title={`No activity in ${data.year}`}
        description="Daily realized PnL appears here once trades settle."
      />
    );
  }

  return (
    <div className={cn("space-y-3", className)}>
      <div className="flex gap-2 overflow-x-auto pb-1">
        <WeekdayColumn />
        <div className="space-y-1">
          <MonthRow grid={grid} />
          <div className="flex gap-1" role="grid" aria-label={`Daily PnL ${data.year}`}>
            {grid.weeks.map((week, col) => (
              <div key={col} className="flex flex-col gap-1" role="row">
                {week.map((day, row) => (
                  <DayCell key={row} day={day} maxAbs={grid.maxAbsPnl} />
                ))}
              </div>
            ))}
          </div>
        </div>
      </div>
      <Legend total={data.total_pnl} />
    </div>
  );
}

function WeekdayColumn() {
  return (
    <div className="mt-5 flex flex-col gap-1">
      {WEEKDAY_LABELS.map((label, i) => (
        <span key={i} className="h-3 text-[10px] leading-3 text-muted-foreground">
          {label}
        </span>
      ))}
    </div>
  );
}

function MonthRow({ grid }: { grid: ReturnType<typeof buildCalendarGrid> }) {
  return (
    <div className="relative h-4">
      {grid.monthLabels.map(({ col, label }) => (
        <span
          key={`${col}-${label}`}
          className="absolute text-[10px] text-muted-foreground"
          style={{ left: `${col * 16}px` }}
        >
          {label}
        </span>
      ))}
    </div>
  );
}

function DayCell({ day, maxAbs }: { day: HeatmapDay; maxAbs: number }) {
  if (!day.inYear) return <div className="h-3 w-3" aria-hidden />;
  const pnl = day.cell ? Number(day.cell.realized_pnl) : 0;
  const level = day.cell ? pnlLevel(pnl, maxAbs) : 0;
  const title = day.cell
    ? `${day.date}: ${formatCurrency(pnl)} · ${day.cell.trades} trade${day.cell.trades === 1 ? "" : "s"}`
    : `${day.date}: no activity`;
  return (
    <div
      role="gridcell"
      title={title}
      aria-label={title}
      className="h-3 w-3 rounded-[2px] ring-1 ring-inset ring-border/40"
      style={rampStyle(level)}
    />
  );
}

function rampStyle(level: number): React.CSSProperties {
  if (level === 0) return { backgroundColor: "hsl(var(--muted))" };
  const opacity = OPACITY[Math.abs(level)];
  const base = level > 0 ? "var(--pnl-pos)" : "var(--pnl-neg)";
  return { backgroundColor: `hsl(${base} / ${opacity})` };
}

function Legend({ total }: { total: string }) {
  return (
    <div className="flex items-center justify-between text-xs text-muted-foreground">
      <span>
        Year total{" "}
        <span className="font-mono tabular-nums text-foreground">
          {formatCurrency(total)}
        </span>
      </span>
      <div className="flex items-center gap-1">
        <span>Loss</span>
        <span className="h-3 w-3 rounded-[2px]" style={rampStyle(-4)} />
        <span className="h-3 w-3 rounded-[2px]" style={rampStyle(-2)} />
        <span className="h-3 w-3 rounded-[2px]" style={rampStyle(0)} />
        <span className="h-3 w-3 rounded-[2px]" style={rampStyle(2)} />
        <span className="h-3 w-3 rounded-[2px]" style={rampStyle(4)} />
        <span>Gain</span>
      </div>
    </div>
  );
}
