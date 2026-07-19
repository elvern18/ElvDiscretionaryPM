"use server";

import type { SyncKind } from "@/lib/types";

export type TriggerResult =
  | { ok: true; runId: string; status: string }
  | { ok: false; error: string };

// Static snapshot mode: there is no read-only backend to POST /api/sync against,
// so a manual trigger is a no-op that returns a graceful, disabled result. Kept
// for signature stability; the UI control (SyncTriggerButton) is disabled and no
// longer invokes this. A fresh snapshot is produced by re-running the exporter.
export async function triggerSyncAction(kind: SyncKind): Promise<TriggerResult> {
  return {
    ok: false,
    error: `Manual ${kind} sync is disabled in static snapshot mode.`,
  };
}
