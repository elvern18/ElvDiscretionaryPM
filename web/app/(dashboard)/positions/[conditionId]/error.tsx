"use client";

import { AlertTriangle, ArrowLeft } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

// Market-detail error boundary (spec §9.5). Isolates a render failure on the
// price-path / lifecycle islands so the per-market view degrades gracefully
// instead of tearing down the dashboard.
export default function MarketDetailError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <div className="space-y-4">
      <a
        href="/positions"
        className="inline-flex items-center gap-1 text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to positions
      </a>
      <Alert variant="destructive">
        <AlertTriangle className="h-4 w-4" />
        <AlertTitle>Failed to load this market</AlertTitle>
        <AlertDescription>
          {error.message || "An unexpected error occurred while loading this market."}
        </AlertDescription>
      </Alert>
      <Button variant="outline" onClick={() => reset()}>
        Try again
      </Button>
    </div>
  );
}
