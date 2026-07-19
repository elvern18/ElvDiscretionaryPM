"use client";

import * as React from "react";
import { Area, AreaChart, CartesianGrid, XAxis, YAxis } from "recharts";
import { format, parseISO } from "date-fns";

import { cn } from "@/lib/utils";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import { EmptyState } from "@/components/feedback/EmptyState";
import { formatPercent } from "@/lib/format";
import type { DrawdownPoint } from "@/lib/types";

const CONFIG = {
  drawdown: { label: "Drawdown", color: "hsl(var(--pnl-neg))" },
} satisfies ChartConfig;

export interface DrawdownChartProps {
  points: DrawdownPoint[];
  className?: string;
}

function shortDate(day: string): string {
  try {
    return format(parseISO(day), "MMM d");
  } catch {
    return day;
  }
}

// Underwater curve: drawdown_pct is ≤ 0, anchored at the 0 peak line, filled
// downward in the loss color (spec §5.3).
export function DrawdownChart({ points, className }: DrawdownChartProps) {
  const data = React.useMemo(
    () => points.map((p) => ({ day: p.day, drawdown: p.drawdown_pct })),
    [points]
  );

  if (data.length === 0) {
    return (
      <EmptyState
        title="No drawdown data yet"
        description="Drawdown is derived from the equity curve after the first sync."
      />
    );
  }

  return (
    <ChartContainer config={CONFIG} className={cn("h-64 w-full", className)}>
      <AreaChart data={data} margin={{ left: 4, right: 8, top: 8 }}>
        <defs>
          <linearGradient id="ddFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="hsl(var(--pnl-neg))" stopOpacity={0.05} />
            <stop offset="100%" stopColor="hsl(var(--pnl-neg))" stopOpacity={0.45} />
          </linearGradient>
        </defs>
        <CartesianGrid vertical={false} strokeDasharray="3 3" />
        <XAxis
          dataKey="day"
          tickLine={false}
          axisLine={false}
          minTickGap={32}
          tickFormatter={shortDate}
        />
        <YAxis
          tickLine={false}
          axisLine={false}
          width={48}
          domain={["dataMin", 0]}
          tickFormatter={(v) => formatPercent(v as number)}
        />
        <ChartTooltip
          content={
            <ChartTooltipContent
              labelFormatter={(_, payload) =>
                payload?.[0] ? shortDate(String(payload[0].payload.day)) : ""
              }
              formatter={(value) => (
                <div className="flex w-full justify-between gap-4">
                  <span className="text-muted-foreground">Drawdown</span>
                  <span className="font-mono tabular-nums text-loss">
                    {formatPercent(value as number)}
                  </span>
                </div>
              )}
            />
          }
        />
        <Area
          type="monotone"
          dataKey="drawdown"
          stroke="hsl(var(--pnl-neg))"
          strokeWidth={2}
          fill="url(#ddFill)"
          isAnimationActive={false}
        />
      </AreaChart>
    </ChartContainer>
  );
}
