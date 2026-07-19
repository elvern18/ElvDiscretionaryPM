// Concentration / exposure visualization (spec §5.5). A single stacked
// horizontal bar of weighted segments + legend — pure CSS, no chart runtime, so
// it renders fine in a Server Component. Pass pre-weighted segments via props.

import { cn } from "@/lib/utils";
import { formatPercent } from "@/lib/format";
import type { OpenPosition } from "@/lib/types";

export interface ExposureSegment {
  label: string;
  /** Share of total in [0,1]. */
  weight: number;
}

export interface ExposureBarProps {
  segments: ExposureSegment[];
  className?: string;
}

const SERIES = [
  "hsl(var(--chart-1))",
  "hsl(var(--chart-2))",
  "hsl(var(--chart-3))",
  "hsl(var(--chart-4))",
  "hsl(var(--chart-5))",
  "hsl(var(--muted-foreground))",
];

export function ExposureBar({ segments, className }: ExposureBarProps) {
  const visible = segments.filter((s) => s.weight > 0);
  if (visible.length === 0) {
    return (
      <p className={cn("text-sm text-muted-foreground", className)}>
        No open exposure.
      </p>
    );
  }
  return (
    <div className={cn("space-y-3", className)}>
      <div
        className="flex h-3 w-full overflow-hidden rounded-full bg-muted"
        role="img"
        aria-label="Exposure concentration by holding"
      >
        {visible.map((s, i) => (
          <div
            key={s.label}
            className="h-full"
            style={{
              width: `${s.weight * 100}%`,
              backgroundColor: SERIES[i % SERIES.length],
            }}
            title={`${s.label}: ${formatPercent(s.weight, { isRatio: true })}`}
          />
        ))}
      </div>
      <ul className="grid grid-cols-1 gap-1 text-xs sm:grid-cols-2">
        {visible.map((s, i) => (
          <li key={s.label} className="flex items-center justify-between gap-2">
            <span className="flex min-w-0 items-center gap-1.5">
              <span
                className="h-2.5 w-2.5 shrink-0 rounded-[2px]"
                style={{ backgroundColor: SERIES[i % SERIES.length] }}
              />
              <span className="truncate">{s.label}</span>
            </span>
            <span className="font-mono tabular-nums text-muted-foreground">
              {formatPercent(s.weight, { isRatio: true })}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/**
 * Build top-N exposure segments from open positions by current value, folding
 * the remainder into an "Other" segment.
 */
export function buildExposureSegments(
  positions: OpenPosition[],
  topN = 5
): ExposureSegment[] {
  const valued = positions
    .map((p) => ({ label: p.title ?? p.token_id, value: Math.max(0, Number(p.current_value) || 0) }))
    .filter((p) => p.value > 0)
    .sort((a, b) => b.value - a.value);

  const total = valued.reduce((sum, p) => sum + p.value, 0);
  if (total <= 0) return [];

  const head = valued.slice(0, topN).map((p) => ({ label: p.label, weight: p.value / total }));
  const tail = valued.slice(topN);
  if (tail.length > 0) {
    const otherWeight = tail.reduce((sum, p) => sum + p.value, 0) / total;
    head.push({ label: `Other (${tail.length})`, weight: otherWeight });
  }
  return head;
}
