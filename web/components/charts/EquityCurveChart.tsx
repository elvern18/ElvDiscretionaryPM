"use client";

import * as React from "react";
import {
  Area,
  Brush,
  CartesianGrid,
  ComposedChart,
  ReferenceLine,
  XAxis,
  YAxis,
} from "recharts";
import { format, parseISO } from "date-fns";

import { cn } from "@/lib/utils";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import { EmptyState } from "@/components/feedback/EmptyState";
import { formatCompactCurrency, formatCurrency, formatSignedPercent } from "@/lib/format";
import type { EquityPoint } from "@/lib/types";

const CONFIG = {
  equity: { label: "Equity", color: "hsl(var(--accent-brass))" },
} satisfies ChartConfig;

// Brass dot marking the latest equity point — the single accent on the hero
// chart (spec §3). Recharts calls this per point; only the last one renders.
function endpointDot(lastIndex: number) {
  return function Dot(props: { cx?: number; cy?: number; index?: number }) {
    const { cx, cy, index } = props;
    if (index !== lastIndex || cx == null || cy == null) {
      return <g key={`e-${index}`} />;
    }
    return (
      <circle
        key={`e-${index}`}
        cx={cx}
        cy={cy}
        r={4}
        fill="hsl(var(--accent-brass))"
        stroke="hsl(var(--card))"
        strokeWidth={2}
      />
    );
  };
}

export interface EquityCurveChartProps {
  points: EquityPoint[];
  /** Brushable range selector (default on). */
  brush?: boolean;
  className?: string;
}

interface Row {
  day: string;
  equity: number;
  cum_return: number | null;
}

function shortDate(day: string): string {
  try {
    return format(parseISO(day), "MMM d");
  } catch {
    return day;
  }
}

// Equity over time. The brass accent is RESERVED for this hero series (spec §3):
// low-alpha brass fill, brass line, and an emphasized brass endpoint dot. A
// dashed baseline at starting equity keeps gain/loss readable at a glance.
export function EquityCurveChart({
  points,
  brush = true,
  className,
}: EquityCurveChartProps) {
  const data: Row[] = React.useMemo(
    () =>
      points.map((p) => ({
        day: p.day,
        equity: Number(p.equity),
        cum_return: p.cum_return,
      })),
    [points]
  );

  if (data.length === 0) {
    return (
      <EmptyState
        title="No equity history yet"
        description="The first sync will reconstruct the equity curve."
      />
    );
  }

  const baseline = data[0].equity;

  return (
    <ChartContainer config={CONFIG} className={cn("h-72 w-full", className)}>
      <ComposedChart data={data} margin={{ left: 4, right: 8, top: 8 }}>
        <defs>
          <linearGradient id="equityFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="hsl(var(--accent-brass))" stopOpacity={0.28} />
            <stop offset="100%" stopColor="hsl(var(--accent-brass))" stopOpacity={0.03} />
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
          tickFormatter={(v) => formatCompactCurrency(v as number)}
        />
        <ReferenceLine
          y={baseline}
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
              formatter={(value, _name, item) => (
                <div className="flex w-full justify-between gap-4">
                  <span className="text-muted-foreground">Equity</span>
                  <span className="font-mono tabular-nums">
                    {formatCurrency(value as number)}
                    {item.payload?.cum_return != null && (
                      <span className="ml-2 text-muted-foreground">
                        {formatSignedPercent(item.payload.cum_return, {
                          isRatio: true,
                        })}
                      </span>
                    )}
                  </span>
                </div>
              )}
            />
          }
        />
        <Area
          type="monotone"
          dataKey="equity"
          stroke="hsl(var(--accent-brass))"
          strokeWidth={2}
          fill="url(#equityFill)"
          dot={endpointDot(data.length - 1)}
          activeDot={{ r: 4, fill: "hsl(var(--accent-brass))" }}
          isAnimationActive={false}
        />
        {brush && (
          <Brush
            dataKey="day"
            height={24}
            travellerWidth={8}
            stroke="hsl(var(--accent-brass))"
            fill="hsl(var(--card))"
            tickFormatter={shortDate}
          />
        )}
      </ComposedChart>
    </ChartContainer>
  );
}
