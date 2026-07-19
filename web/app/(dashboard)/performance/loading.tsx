import { LoadingSkeleton } from "@/components/feedback/LoadingSkeleton";
import { Skeleton } from "@/components/ui/skeleton";

export default function Loading() {
  return (
    <div className="space-y-6">
      <Skeleton className="h-9 w-48" />
      <LoadingSkeleton kind="kpi" count={6} />
      <LoadingSkeleton kind="chart" />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <LoadingSkeleton kind="chart" />
        <LoadingSkeleton kind="chart" />
      </div>
    </div>
  );
}
