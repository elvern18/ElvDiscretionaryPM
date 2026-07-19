"use client";

import * as React from "react";
import {
  CartesianGrid,
  Cell,
  ReferenceLine,
  Scatter,
  ScatterChart,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import { format } from "date-fns";

import { cn } from "@/lib/utils";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import { EmptyState } from "@/components/feedback/EmptyState";
import { formatNumber } from "@/lib/format";
import type { TradeRow } from "@/lib/types";

const CONFIG = {
  price: { label: "Fill price", color: "hsl(var(--chart-1))" },
} satisfies ChartConfig;

export interface PriceHistoryChartProps {
  trades: TradeRow[];
  className?: string;
}

interface Point {
  t: number;
  price: number;
  size: number;
  side: TradeRow["side"];
  label: string;
}

function sideColor(side: TradeRow["side"]): string {
  return side === "BUY" ? "hsl(var(--pnl-pos))" : "hsl(var(--pnl-neg))";
}

// Observed fill-price path for a single market (spec §9.2 — "price path w/
// fills"). Each dot is a fill, colored by side; resolved markets return empty
// CLOB price history so we plot the realized fills we hold.
export function PriceHistoryChart({ trades, className }: PriceHistoryChartProps) {
  const data: Point[] = React.useMemo(() => {
    return trades
      .map((tr) => {
        const ms = Date.parse(tr.ts);
        return {
          t: Number.isFinite(ms) ? ms : 0,
          price: Number(tr.price),
          size: Number(tr.size),
          side: tr.side,
          label: Number.isFinite(ms) ? format(ms, "MMM d, HH:mm") : tr.ts,
        };
      })
      .filter((p) => Number.isFinite(p.price))
      .sort((a, b) => a.t - b.t);
  }, [trades]);

  if (data.length === 0) {
    return (
      <EmptyState
        title="No fills to plot"
        description="This market has no recorded BUY/SELL fills."
      />
    );
  }

  return (
    <ChartContainer config={CONFIG} className={cn("h-72 w-full", className)}>
      <ScatterChart margin={{ left: 4, right: 8, top: 8, bottom: 8 }}>
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis
          type="number"
          dataKey="t"
          domain={["dataMin", "dataMax"]}
          tickLine={false}
          axisLine={false}
          minTickGap={32}
          tickFormatter={(v) => format(v as number, "MMM d")}
        />
        <YAxis
          type="number"
          dataKey="price"
          domain={[0, 1]}
          tickLine={false}
          axisLine={false}
          width={44}
          tickFormatter={(v) => formatNumber(v as number, 2)}
        />
        <ZAxis type="number" dataKey="size" range={[40, 240]} />
        <ReferenceLine y={0.5} stroke="hsl(var(--muted-foreground))" strokeOpacity={0.3} />
        <ChartTooltip
          content={
            <ChartTooltipContent
              labelFormatter={(_, payload) =>
                payload?.[0] ? String(payload[0].payload.label) : ""
              }
              formatter={(_value, _name, item) => (
                <div className="flex w-full flex-col gap-0.5">
                  <div className="flex justify-between gap-4">
                    <span className="text-muted-foreground">{item.payload.side}</span>
                    <span className="font-mono tabular-nums">
                      {formatNumber(item.payload.price, 3)}
                    </span>
                  </div>
                  <div className="flex justify-between gap-4 text-muted-foreground">
                    <span>Size</span>
                    <span className="font-mono tabular-nums">
                      {formatNumber(item.payload.size, 2)}
                    </span>
                  </div>
                </div>
              )}
            />
          }
        />
        <Scatter data={data} dataKey="price" isAnimationActive={false}>
          {data.map((p, i) => (
            <Cell key={i} fill={sideColor(p.side)} fillOpacity={0.75} />
          ))}
        </Scatter>
      </ScatterChart>
    </ChartContainer>
  );
}
