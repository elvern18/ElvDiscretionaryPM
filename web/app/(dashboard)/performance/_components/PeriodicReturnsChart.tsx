"use client";

import * as React from "react";
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, XAxis, YAxis } from "recharts";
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
  daily_return: { label: "Daily return", color: "hsl(var(--chart-1))" },
} satisfies ChartConfig;

export interface PeriodicReturnsChartProps {
  points: EquityPoint[];
  className?: string;
}

interface Row {
  day: string;
  daily_return: number;
}

function shortDate(day: string): string {
  try {
    return format(parseISO(day), "MMM d");
  } catch {
    return day;
  }
}

// Per-day Modified-Dietz return r_d (spec §4.9), bars colored by sign. Idle /
// NULL-denominator days carry no return and are omitted.
export function PeriodicReturnsChart({ points, className }: PeriodicReturnsChartProps) {
  const data: Row[] = React.useMemo(
    () =>
      points
        .filter((p) => p.daily_return != null)
        .map((p) => ({ day: p.day, daily_return: p.daily_return as number })),
    [points]
  );

  if (data.length === 0) {
    return (
      <EmptyState
        title="No periodic returns yet"
        description="Daily returns populate once the equity series is reconstructed."
      />
    );
  }

  return (
    <ChartContainer config={CONFIG} className={cn("h-64 w-full", className)}>
      <BarChart data={data} margin={{ left: 4, right: 8, top: 8 }}>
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
          tickFormatter={(v) => formatPercent((v as number) * 100)}
        />
        <ReferenceLine y={0} stroke="hsl(var(--muted-foreground))" strokeOpacity={0.4} />
        <ChartTooltip
          content={
            <ChartTooltipContent
              labelFormatter={(_, payload) =>
                payload?.[0] ? shortDate(String(payload[0].payload.day)) : ""
              }
              formatter={(value) => (
                <div className="flex w-full justify-between gap-4">
                  <span className="text-muted-foreground">Return</span>
                  <span className="font-mono tabular-nums">
                    {formatSignedPercent(value as number, { isRatio: true })}
                  </span>
                </div>
              )}
            />
          }
        />
        <Bar dataKey="daily_return" radius={[2, 2, 0, 0]} isAnimationActive={false}>
          {data.map((d, i) => (
            <Cell
              key={i}
              fill={
                d.daily_return > 0
                  ? "hsl(var(--pnl-pos))"
                  : d.daily_return < 0
                    ? "hsl(var(--pnl-neg))"
                    : "hsl(var(--pnl-flat))"
              }
            />
          ))}
        </Bar>
      </BarChart>
    </ChartContainer>
  );
}
