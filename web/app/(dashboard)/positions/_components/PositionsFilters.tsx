"use client";

import * as React from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Toggle } from "@/components/ui/toggle";

// Positions-scoped filters (sort + redeemable-only) persisted to searchParams,
// consumed server-side by getPositions (spec §7.2 /api/positions params).
export function PositionsFilters() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const setParams = React.useCallback(
    (patch: Record<string, string | undefined>) => {
      const next = new URLSearchParams(searchParams.toString());
      for (const [key, value] of Object.entries(patch)) {
        if (!value) next.delete(key);
        else next.set(key, value);
      }
      const qs = next.toString();
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [pathname, router, searchParams]
  );

  const sort = searchParams.get("sort") ?? "value";
  const redeemable = searchParams.get("redeemable") === "true";

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Select value={sort} onValueChange={(v) => setParams({ sort: v })}>
        <SelectTrigger className="h-9 w-[150px]" aria-label="Sort positions">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="value">Sort: Value</SelectItem>
          <SelectItem value="pnl">Sort: P/L</SelectItem>
          <SelectItem value="end_date">Sort: End date</SelectItem>
        </SelectContent>
      </Select>

      <Toggle
        variant="outline"
        size="sm"
        pressed={redeemable}
        onPressedChange={(on) => setParams({ redeemable: on ? "true" : undefined })}
        aria-label="Show redeemable positions only"
      >
        Redeemable only
      </Toggle>
    </div>
  );
}
