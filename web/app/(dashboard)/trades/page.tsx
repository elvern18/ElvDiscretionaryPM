import { Suspense } from "react";
import { AlertTriangle, SearchX } from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import { ChartCard } from "@/components/charts/ChartCard";
import { LoadingSkeleton } from "@/components/feedback/LoadingSkeleton";
import { EmptyState } from "@/components/feedback/EmptyState";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { TradesTable } from "@/components/tables/TradesTable";
import { FilterBar } from "@/components/panels/FilterBar";
import { getTrades } from "@/lib/api";
import type { TradeSide, TradeStatus } from "@/lib/types";
import { TradesPagination } from "./_components/TradesPagination";

const PAGE_SIZE = 50;

function one(v: string | string[] | undefined): string | undefined {
  const s = Array.isArray(v) ? v[0] : v;
  return s && s !== "" ? s : undefined;
}

function parseSide(v: string | string[] | undefined): TradeSide | undefined {
  const s = one(v);
  return s === "BUY" || s === "SELL" ? s : undefined;
}

function parseStatus(v: string | string[] | undefined): TradeStatus | undefined {
  const s = one(v);
  return s === "open" || s === "closed" ? s : undefined;
}

function parseOffset(v: string | string[] | undefined): number {
  const n = Number(one(v));
  return Number.isFinite(n) && n > 0 ? Math.floor(n) : 0;
}

function PanelError({ message }: { message?: string }) {
  return (
    <Alert variant="destructive">
      <AlertTriangle className="h-4 w-4" />
      <AlertTitle>Couldn&rsquo;t load trades</AlertTitle>
      <AlertDescription>
        {message ?? "The backend request failed. Try refreshing."}
      </AlertDescription>
    </Alert>
  );
}

interface TradeQuery {
  offset: number;
  side?: TradeSide;
  status?: TradeStatus;
  from?: string;
  to?: string;
  search?: string;
  category?: string;
}

async function TradesPanel({ query }: { query: TradeQuery }) {
  let res;
  try {
    res = await getTrades({ limit: PAGE_SIZE, ...query });
  } catch (e) {
    return <PanelError message={(e as Error).message} />;
  }

  const filtersActive = Boolean(
    query.side || query.status || query.from || query.to || query.search || query.category
  );

  if (res.total === 0) {
    return filtersActive ? (
      <EmptyState
        icon={SearchX}
        title="No trades match your filters"
        description="Try widening the date range or clearing the side / status filters."
      />
    ) : (
      <EmptyState
        title="No trades yet"
        description="The activity ledger populates after the first sync."
      />
    );
  }

  return (
    <div className="space-y-4">
      {res.items.length === 0 ? (
        <EmptyState
          icon={SearchX}
          title="No trades on this page"
          description="This page is past the end of the results — go back a page."
        />
      ) : (
        <TradesTable trades={res.items} filterable={false} />
      )}
      <TradesPagination total={res.total} limit={res.limit} offset={res.offset} />
    </div>
  );
}

export default function TradesPage({
  searchParams,
}: {
  searchParams: Record<string, string | string[] | undefined>;
}) {
  const query: TradeQuery = {
    offset: parseOffset(searchParams.offset),
    side: parseSide(searchParams.side),
    status: parseStatus(searchParams.status),
    from: one(searchParams.from),
    to: one(searchParams.to),
    search: one(searchParams.search),
    category: one(searchParams.category),
  };

  // Re-mount the streaming panel when any filter/page changes so the skeleton
  // shows on each server refetch.
  const key = JSON.stringify(query);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Trades"
        description="Full BUY/SELL fill ledger with filters and pagination."
        actions={
          <FilterBar
            showPresets={false}
            showDateRange
            showSide
            showStatus
            showSearch
          />
        }
      />

      <ChartCard title="Activity log" description="Lifetime fills">
        <Suspense key={key} fallback={<LoadingSkeleton kind="table" count={10} />}>
          <TradesPanel query={query} />
        </Suspense>
      </ChartCard>
    </div>
  );
}
