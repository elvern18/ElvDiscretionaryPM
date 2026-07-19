"use client";

import * as React from "react";
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, XAxis, YAxis } from "recharts";

import { cn } from "@/lib/utils";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import { EmptyState } from "@/components/feedback/EmptyState";
import { formatPercent } from "@/lib/format";
import type { ReturnsHistogram as ReturnsHistogramData } from "@/lib/types";

const CONFIG = {
  count: { label: "Days", color: "hsl(var(--chart-4))" },
} satisfies ChartConfig;

export interface ReturnsHistogramProps {
  data: ReturnsHistogramData;
  className?: string;
}

interface Bucket {
  mid: number;
  label: string;
  count: number;
}

// Distribution of the canonical daily return r_d (spec §4.9). Bars are colored
// by the sign of the bin midpoint; a reference line marks r=0.
export function ReturnsHistogram({ data, className }: ReturnsHistogramProps) {
  const buckets: Bucket[] = React.useMemo(
    () =>
      data.bins.map((b) => {
        const mid = (b.lower + b.upper) / 2;
        return { mid, label: formatPercent(mid * 100), count: b.count };
      }),
    [data.bins]
  );

  if (buckets.length === 0) {
    return (
      <EmptyState
        title="No return distribution yet"
        description="Daily returns populate after the first reconstructed equity series."
      />
    );
  }

  return (
    <ChartContainer config={CONFIG} className={cn("h-64 w-full", className)}>
      <BarChart data={buckets} margin={{ left: 4, right: 8, top: 8 }}>
        <CartesianGrid vertical={false} strokeDasharray="3 3" />
        <XAxis
          dataKey="label"
          tickLine={false}
          axisLine={false}
          minTickGap={16}
          interval="preserveStartEnd"
        />
        <YAxis tickLine={false} axisLine={false} width={36} allowDecimals={false} />
        <ReferenceLine x={formatPercent(0)} stroke="hsl(var(--muted-foreground))" strokeOpacity={0.4} />
        <ChartTooltip
          content={
            <ChartTooltipContent
              labelFormatter={(label) => `r ≈ ${label}`}
              formatter={(value) => (
                <div className="flex w-full justify-between gap-4">
                  <span className="text-muted-foreground">Days</span>
                  <span className="font-mono tabular-nums">{value as number}</span>
                </div>
              )}
            />
          }
        />
        <Bar dataKey="count" radius={[2, 2, 0, 0]} isAnimationActive={false}>
          {buckets.map((b, i) => (
            <Cell
              key={i}
              fill={
                b.mid > 0
                  ? "hsl(var(--pnl-pos))"
                  : b.mid < 0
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
