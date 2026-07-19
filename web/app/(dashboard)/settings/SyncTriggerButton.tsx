import { RefreshCw } from "lucide-react";

import { Button } from "@/components/ui/button";

// Static snapshot mode: there is no backend to enqueue a sync against, so the
// manual trigger is rendered disabled (no server action, no runtime error). A
// fresh snapshot is produced by re-running scripts/export_snapshot.py.
export function SyncTriggerButton() {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button variant="outline" className="gap-2" disabled>
        <RefreshCw className="h-4 w-4" aria-hidden />
        Sync now
      </Button>
      <span className="text-xs text-muted-foreground">
        Live sync is unavailable in static snapshot mode.
      </span>
    </div>
  );
}
