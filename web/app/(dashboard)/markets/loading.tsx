import { LoadingSkeleton } from "@/components/feedback/LoadingSkeleton";

export default function Loading() {
  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <div className="h-7 w-32 animate-pulse rounded bg-muted" />
        <div className="h-4 w-72 animate-pulse rounded bg-muted" />
      </div>
      <LoadingSkeleton kind="chart" />
      <LoadingSkeleton kind="table" />
    </div>
  );
}
