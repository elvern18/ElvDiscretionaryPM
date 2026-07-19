"use client";

import * as React from "react";
import { Area, AreaChart, CartesianGrid, ReferenceLine, XAxis, YAxis } from "recharts";
import { format, parseISO } from "date-fns";

import { cn } from "@/lib/utils";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import { EmptyState } from "@/components/feedback/EmptyState";
import { formatPercent, formatSignedPercent } from "@/lib/format";
import type { EquityPoint } from "@/lib/types";

const CONFIG = {
  cum_return: { label: "Cumulative return", color: "hsl(var(--chart-1))" },
} satisfies ChartConfig;

export interface CumulativeReturnChartProps {
  points: EquityPoint[];
  className?: string;
}

interface Row {
  day: string;
  cum_return: number;
}

function shortDate(day: string): string {
  try {
    return format(parseISO(day), "MMM d");
  } catch {
    return day;
  }
}

// Geometrically-chained cumulative return cum_return_d (spec §4.9). Stored as a
// ratio; rendered as a percentage anchored to a 0% baseline.
export function CumulativeReturnChart({ points, className }: CumulativeReturnChartProps) {
  const data: Row[] = React.useMemo(
    () =>
      points
        .filter((p) => p.cum_return != null)
        .map((p) => ({ day: p.day, cum_return: p.cum_return as number })),
    [points]
  );

  if (data.length === 0) {
    return (
      <EmptyState
        title="No return history yet"
        description="Cumulative return is chained from daily returns after the first sync."
      />
    );
  }

  return (
    <ChartContainer config={CONFIG} className={cn("h-72 w-full", className)}>
      <AreaChart data={data} margin={{ left: 4, right: 8, top: 8 }}>
        <defs>
          <linearGradient id="cumReturnFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="hsl(var(--chart-1))" stopOpacity={0.4} />
            <stop offset="100%" stopColor="hsl(var(--chart-1))" stopOpacity={0.04} />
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
          width={56}
          tickFormatter={(v) => formatPercent((v as number) * 100)}
        />
        <ReferenceLine
          y={0}
          stroke="hsl(var(--muted-foreground))"
          strokeDasharray="4 4"
          strokeOpacity={0.5}
        />
        <ChartTooltip
          content={
            <ChartTooltipContent
              labelFormatter={(_, payload) =>
                payload?.[0] ? shortDate(String(payload[0].payload.day)) : ""
              }
              formatter={(value) => (
                <div className="flex w-full justify-between gap-4">
                  <span className="text-muted-foreground">Cumulative</span>
                  <span className="font-mono tabular-nums">
                    {formatSignedPercent(value as number, { isRatio: true })}
                  </span>
                </div>
              )}
            />
          }
        />
        <Area
          type="monotone"
          dataKey="cum_return"
          stroke="hsl(var(--chart-1))"
          strokeWidth={2}
          fill="url(#cumReturnFill)"
          isAnimationActive={false}
        />
      </AreaChart>
    </ChartContainer>
  );
}
