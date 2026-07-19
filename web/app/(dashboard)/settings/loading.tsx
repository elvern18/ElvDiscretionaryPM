import { LoadingSkeleton } from "@/components/feedback/LoadingSkeleton";

export default function Loading() {
  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <div className="h-7 w-32 animate-pulse rounded bg-muted" />
        <div className="h-4 w-64 animate-pulse rounded bg-muted" />
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <LoadingSkeleton kind="table" count={2} />
        <LoadingSkeleton kind="table" count={3} />
      </div>
    </div>
  );
}
