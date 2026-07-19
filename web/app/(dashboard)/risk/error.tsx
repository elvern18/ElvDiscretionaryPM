"use client";

import { AlertTriangle } from "lucide-react";

import { Button } from "@/components/ui/button";

// Route-segment error boundary (spec §9.5): scoped to the page with a
// router.refresh-style retry. Never surfaces secrets — only the error message.
export default function RiskError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-lg border border-dashed p-10 text-center">
      <AlertTriangle className="h-8 w-8 text-loss" aria-hidden />
      <div className="space-y-1">
        <p className="font-medium">Couldn&rsquo;t load risk analytics</p>
        <p className="text-sm text-muted-foreground">
          {error.message || "An unexpected error occurred."}
        </p>
      </div>
      <Button variant="outline" size="sm" onClick={reset}>
        Try again
      </Button>
    </div>
  );
}
