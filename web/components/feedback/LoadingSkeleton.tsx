import { cn } from "@/lib/utils";
import { Skeleton } from "@/components/ui/skeleton";

export type SkeletonKind = "kpi" | "chart" | "table";

export interface LoadingSkeletonProps {
  kind: SkeletonKind;
  /** Number of repeated units (KPI cards / table rows). */
  count?: number;
  className?: string;
}

// Per-panel loading placeholders (skeletons, not spinners — spec §9.5).
export function LoadingSkeleton({
  kind,
  count = kind === "table" ? 6 : 4,
  className,
}: LoadingSkeletonProps) {
  if (kind === "kpi") {
    return (
      <div
        className={cn(
          "grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6",
          className
        )}
      >
        {Array.from({ length: count }).map((_, i) => (
          <div
            key={i}
            className="space-y-2 rounded-xl border bg-card p-4"
          >
            <Skeleton className="h-3 w-20" />
            <Skeleton className="h-7 w-24" />
            <Skeleton className="h-3 w-16" />
          </div>
        ))}
      </div>
    );
  }

  if (kind === "chart") {
    return (
      <div className={cn("space-y-3 rounded-xl border bg-card p-4", className)}>
        <Skeleton className="h-4 w-40" />
        <Skeleton className="aspect-video w-full" />
      </div>
    );
  }

  // table
  return (
    <div className={cn("space-y-2 rounded-xl border bg-card p-4", className)}>
      <Skeleton className="h-8 w-full" />
      {Array.from({ length: count }).map((_, i) => (
        <Skeleton key={i} className="h-10 w-full" />
      ))}
    </div>
  );
}
