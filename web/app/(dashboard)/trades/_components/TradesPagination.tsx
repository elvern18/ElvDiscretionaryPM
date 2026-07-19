"use client";

import * as React from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ChevronLeft, ChevronRight } from "lucide-react";

import { Button } from "@/components/ui/button";

export interface TradesPaginationProps {
  total: number;
  limit: number;
  offset: number;
}

// Server-driven pagination: writes `offset` to searchParams so the server
// component refetches the right page (spec §9.2 — filter state in searchParams).
export function TradesPagination({ total, limit, offset }: TradesPaginationProps) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const go = React.useCallback(
    (nextOffset: number) => {
      const next = new URLSearchParams(searchParams.toString());
      if (nextOffset <= 0) next.delete("offset");
      else next.set("offset", String(nextOffset));
      const qs = next.toString();
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [pathname, router, searchParams]
  );

  const start = total === 0 ? 0 : offset + 1;
  const end = Math.min(offset + limit, total);
  const hasPrev = offset > 0;
  const hasNext = end < total;

  return (
    <div className="flex items-center justify-between gap-4 text-sm">
      <p className="tabular-nums text-muted-foreground">
        {start.toLocaleString()}–{end.toLocaleString()} of {total.toLocaleString()}
      </p>
      <div className="flex items-center gap-2">
        <Button
          variant="outline"
          size="sm"
          disabled={!hasPrev}
          onClick={() => go(Math.max(0, offset - limit))}
          className="gap-1"
        >
          <ChevronLeft className="h-4 w-4" />
          Previous
        </Button>
        <Button
          variant="outline"
          size="sm"
          disabled={!hasNext}
          onClick={() => go(offset + limit)}
          className="gap-1"
        >
          Next
          <ChevronRight className="h-4 w-4" />
        </Button>
      </div>
    </div>
  );
}
