import { LoadingSkeleton } from "@/components/feedback/LoadingSkeleton";
import { Skeleton } from "@/components/ui/skeleton";

export default function Loading() {
  return (
    <div className="space-y-6">
      <Skeleton className="h-9 w-48" />
      <Skeleton className="h-6 w-72" />
      <LoadingSkeleton kind="kpi" count={6} />
      <LoadingSkeleton kind="chart" />
      <LoadingSkeleton kind="table" />
    </div>
  );
}
