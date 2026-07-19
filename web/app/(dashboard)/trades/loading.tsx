import { LoadingSkeleton } from "@/components/feedback/LoadingSkeleton";
import { Skeleton } from "@/components/ui/skeleton";

export default function Loading() {
  return (
    <div className="space-y-6">
      <Skeleton className="h-9 w-48" />
      <LoadingSkeleton kind="table" count={10} />
    </div>
  );
}
