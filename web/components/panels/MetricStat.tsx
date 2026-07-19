"use client";

import * as React from "react";
import { Info } from "lucide-react";

import { cn } from "@/lib/utils";
import { Card, CardContent } from "@/components/ui/card";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip";

export interface MetricStatProps {
  label: string;
  /** Pre-formatted value (format at the call site via lib/format). */
  value: React.ReactNode;
  /** Optional explanation surfaced via an info tooltip next to the label. */
  tooltip?: React.ReactNode;
  /** Sub-line under the value (units, caveats). */
  hint?: string;
  /** Extra classes for the value (e.g. pnlColorClass). */
  valueClassName?: string;
  className?: string;
}

// Inline label / value / tooltip stat. The atomic unit of the RiskPanel grid.
export function MetricStat({
  label,
  value,
  tooltip,
  hint,
  valueClassName,
  className,
}: MetricStatProps) {
  return (
    <div className={cn("space-y-1", className)}>
      <div className="flex items-center gap-1">
        <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
          {label}
        </span>
        {tooltip && (
          <TooltipProvider delayDuration={150}>
            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  aria-label={`About ${label}`}
                  className="text-muted-foreground/70 hover:text-foreground"
                >
                  <Info className="h-3 w-3" />
                </button>
              </TooltipTrigger>
              <TooltipContent className="max-w-xs text-xs leading-relaxed">
                {tooltip}
              </TooltipContent>
            </Tooltip>
          </TooltipProvider>
        )}
      </div>
      <p className={cn("font-mono text-xl font-semibold tabular-nums leading-none tracking-tight", valueClassName)}>
        {value}
      </p>
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

// Card-wrapped variant for KPI/metric grids.
export function MetricTile(props: MetricStatProps) {
  const { className, ...rest } = props;
  return (
    <Card className={className}>
      <CardContent className="p-4">
        <MetricStat {...rest} />
      </CardContent>
    </Card>
  );
}
