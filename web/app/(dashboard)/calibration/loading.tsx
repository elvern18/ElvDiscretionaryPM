import { LoadingSkeleton } from "@/components/feedback/LoadingSkeleton";

export default function Loading() {
  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <div className="h-7 w-40 animate-pulse rounded bg-muted" />
        <div className="h-4 w-96 animate-pulse rounded bg-muted" />
      </div>
      <LoadingSkeleton kind="kpi" count={5} />
      <LoadingSkeleton kind="chart" />
    </div>
  );
}
