import { cn } from "@/lib/utils";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { pnlGlyph, pnlSign, type Numeric } from "@/lib/format";

export interface KpiCardProps {
  label: string;
  /** Pre-formatted headline value (use lib/format helpers at the call site). */
  value?: React.ReactNode;
  /** Raw delta value — drives sign color + glyph for a11y-safe display. */
  deltaValue?: Numeric;
  /** Pre-formatted delta text shown next to the glyph (e.g. "+4.2%"). */
  deltaText?: string;
  hint?: string;
  loading?: boolean;
  /** Hero KPI — gets the brass left-rule treatment (reserved, never for P/L). */
  emphasis?: boolean;
  className?: string;
}

// Soft-background pill classes per delta sign (spec §3).
const DELTA_PILL: Record<ReturnType<typeof pnlSign>, string> = {
  pos: "bg-profit/12 text-profit",
  neg: "bg-loss/12 text-loss",
  flat: "bg-muted text-muted-foreground",
};

export function KpiCard({
  label,
  value,
  deltaValue,
  deltaText,
  hint,
  loading = false,
  emphasis = false,
  className,
}: KpiCardProps) {
  return (
    <Card
      className={cn(emphasis && "border-l-[3px] border-l-brass", className)}
    >
      <CardContent className="space-y-2 p-4">
        <p className="text-[10.5px] font-medium uppercase tracking-[0.08em] text-muted-foreground">
          {label}
        </p>
        {loading ? (
          <Skeleton className="h-8 w-28" />
        ) : (
          <p className="font-mono text-2xl font-semibold tabular-nums leading-none tracking-tight">
            {value ?? "—"}
          </p>
        )}
        {!loading && (deltaText || hint) && (
          <div className="flex items-center gap-2 text-xs">
            {deltaText && (
              <span
                className={cn(
                  "inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 font-mono font-medium tabular-nums",
                  DELTA_PILL[pnlSign(deltaValue ?? null)]
                )}
              >
                <span aria-hidden>{pnlGlyph(deltaValue ?? null)}</span>
                {deltaText}
              </span>
            )}
            {hint && <span className="text-muted-foreground">{hint}</span>}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
