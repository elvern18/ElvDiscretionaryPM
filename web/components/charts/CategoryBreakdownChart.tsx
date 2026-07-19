"use client";

import * as React from "react";
import { Bar, BarChart, Cell, XAxis, YAxis } from "recharts";

import { cn } from "@/lib/utils";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import { EmptyState } from "@/components/feedback/EmptyState";
import { formatCompactCurrency, formatCurrency, formatPercent } from "@/lib/format";
import type { CategoryBreakdown } from "@/lib/types";

const CONFIG = {
  realized_pnl: { label: "Realized PnL", color: "hsl(var(--chart-1))" },
} satisfies ChartConfig;

export interface CategoryBreakdownChartProps {
  items: CategoryBreakdown[];
  className?: string;
}

interface Row {
  category: string;
  pnl: number;
  win_rate: number;
  volume: string;
}

// Horizontal P/L-by-category bars, sorted by magnitude and colored by sign.
export function CategoryBreakdownChart({ items, className }: CategoryBreakdownChartProps) {
  const data: Row[] = React.useMemo(
    () =>
      items
        .map((c) => ({
          category: c.category,
          pnl: Number(c.realized_pnl),
          win_rate: c.win_rate,
          volume: c.volume,
        }))
        .sort((a, b) => b.pnl - a.pnl),
    [items]
  );

  if (data.length === 0) {
    return (
      <EmptyState
        title="No category data yet"
        description="Realized PnL is grouped by market category after the first sync."
      />
    );
  }

  return (
    <ChartContainer
      config={CONFIG}
      className={cn("aspect-auto w-full", className)}
      style={{ height: Math.max(120, data.length * 36 + 24) }}
    >
      <BarChart layout="vertical" data={data} margin={{ left: 8, right: 16 }}>
        <XAxis
          type="number"
          tickLine={false}
          axisLine={false}
          tickFormatter={(v) => formatCompactCurrency(v as number)}
        />
        <YAxis
          type="category"
          dataKey="category"
          width={110}
          tickLine={false}
          axisLine={false}
        />
        <ChartTooltip
          content={
            <ChartTooltipContent
              formatter={(_v, _n, item) => {
                const r = item.payload as Row;
                return (
                  <div className="space-y-0.5">
                    <div className="flex justify-between gap-4">
                      <span className="text-muted-foreground">Realized</span>
                      <span className="font-mono tabular-nums">{formatCurrency(r.pnl)}</span>
                    </div>
                    <div className="flex justify-between gap-4">
                      <span className="text-muted-foreground">Win rate</span>
                      <span className="font-mono tabular-nums">
                        {formatPercent(r.win_rate, { isRatio: true })}
                      </span>
                    </div>
                  </div>
                );
              }}
            />
          }
        />
        <Bar dataKey="pnl" radius={[0, 3, 3, 0]} isAnimationActive={false}>
          {data.map((r, i) => (
            <Cell
              key={i}
              fill={r.pnl >= 0 ? "hsl(var(--pnl-pos))" : "hsl(var(--pnl-neg))"}
            />
          ))}
        </Bar>
      </BarChart>
    </ChartContainer>
  );
}
