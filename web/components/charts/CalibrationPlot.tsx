"use client";

import * as React from "react";
import {
  CartesianGrid,
  Cell,
  ErrorBar,
  ReferenceLine,
  Scatter,
  ScatterChart,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";

import { cn } from "@/lib/utils";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import { EmptyState } from "@/components/feedback/EmptyState";
import { formatNumber, formatPercent } from "@/lib/format";
import { toCalibrationPoints } from "@/components/charts/calibration-utils";
import type { Calibration } from "@/lib/types";

const CONFIG = {
  reliability: { label: "Reliability", color: "hsl(var(--chart-1))" },
} satisfies ChartConfig;

export interface CalibrationPlotProps {
  data: Calibration;
  className?: string;
}

// Reliability diagram (spec §5.8): predicted prob (entry price) vs realized
// frequency, with the perfect-calibration diagonal and per-bin Wilson CI bars.
export function CalibrationPlot({ data, className }: CalibrationPlotProps) {
  const points = React.useMemo(() => toCalibrationPoints(data.bins), [data.bins]);

  if (points.length === 0) {
    return (
      <EmptyState
        title="No resolved forecasts yet"
        description="Calibration needs positions held to resolution."
      />
    );
  }

  return (
    <div className={cn("space-y-3", className)}>
      <ChartContainer config={CONFIG} className="h-72 w-full">
        <ScatterChart margin={{ left: 4, right: 12, top: 8, bottom: 8 }}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis
            type="number"
            dataKey="x"
            name="Predicted"
            domain={[0, 1]}
            tickCount={6}
            tickLine={false}
            axisLine={false}
            tickFormatter={(v) => formatPercent((v as number) * 100, { digits: 0 })}
          />
          <YAxis
            type="number"
            dataKey="y"
            name="Realized"
            domain={[0, 1]}
            tickCount={6}
            tickLine={false}
            axisLine={false}
            width={44}
            tickFormatter={(v) => formatPercent((v as number) * 100, { digits: 0 })}
          />
          <ZAxis type="number" dataKey="n" range={[40, 240]} name="n" />
          <ReferenceLine
            segment={[
              { x: 0, y: 0 },
              { x: 1, y: 1 },
            ]}
            stroke="hsl(var(--muted-foreground))"
            strokeDasharray="5 5"
          />
          <ChartTooltip
            content={
              <ChartTooltipContent
                hideLabel
                formatter={(_v, _n, item) => {
                  const p = item.payload as (typeof points)[number];
                  return (
                    <div className="space-y-0.5">
                      <div className="flex justify-between gap-4">
                        <span className="text-muted-foreground">Predicted</span>
                        <span className="font-mono tabular-nums">
                          {formatPercent(p.x * 100)}
                        </span>
                      </div>
                      <div className="flex justify-between gap-4">
                        <span className="text-muted-foreground">Realized</span>
                        <span className="font-mono tabular-nums">
                          {formatPercent(p.y * 100)} (n={p.n})
                        </span>
                      </div>
                    </div>
                  );
                }}
              />
            }
          />
          <Scatter data={points} isAnimationActive={false}>
            <ErrorBar dataKey="errorY" width={4} strokeWidth={1.5} stroke="hsl(var(--chart-1))" />
            {points.map((p, i) => (
              <Cell
                key={i}
                fill={p.lowSample ? "hsl(var(--pnl-flat))" : "hsl(var(--chart-1))"}
              />
            ))}
          </Scatter>
        </ScatterChart>
      </ChartContainer>
      <dl className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
        <Stat label="Brier" value={formatNumber(data.brier_score, 4)} />
        <Stat label="Log loss" value={formatNumber(data.log_loss, 4)} />
        <Stat label="ECE" value={formatNumber(data.ece, 4)} />
        <Stat label="Mean edge" value={formatPercent(data.mean_edge * 100)} />
      </dl>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-md border bg-card px-2 py-1.5">
      <dt className="text-[10px] uppercase tracking-wide text-muted-foreground">{label}</dt>
      <dd className="font-mono tabular-nums">{value}</dd>
    </div>
  );
}
