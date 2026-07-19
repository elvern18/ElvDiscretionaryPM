import { Suspense } from "react";
import { AlertTriangle } from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import { FilterBar } from "@/components/panels/FilterBar";
import { ChartCard } from "@/components/charts/ChartCard";
import { CategoryBreakdownChart } from "@/components/charts/CategoryBreakdownChart";
import { EmptyState } from "@/components/feedback/EmptyState";
import { LoadingSkeleton } from "@/components/feedback/LoadingSkeleton";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { getCategoryBreakdown } from "@/lib/api";
import type { RangeParam } from "@/lib/types";
import { CategoryTable } from "./CategoryTable";

function PanelError({ message }: { message?: string }) {
  return (
    <Alert variant="destructive">
      <AlertTriangle className="h-4 w-4" />
      <AlertTitle>Couldn&rsquo;t load this panel</AlertTitle>
      <AlertDescription>
        {message ?? "The backend request failed. Try refreshing."}
      </AlertDescription>
    </Alert>
  );
}

// Markets page (spec §9.2 /markets, §5.5). Realized P/L and win rate broken down
// by market category/tag — a horizontal bar chart plus a detailed table. Range
// filter via searchParams (FilterBar → ?preset).

function parseRange(v?: string): RangeParam {
  return v === "7d" || v === "30d" || v === "90d" || v === "ytd" ? v : "all";
}

export default function MarketsPage({
  searchParams,
}: {
  searchParams: { [key: string]: string | string[] | undefined };
}) {
  const range = parseRange(
    typeof searchParams.preset === "string" ? searchParams.preset : undefined
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Markets"
        description="Realized P/L and win rate by market category."
        actions={<FilterBar showPresets showDateRange={false} />}
      />

      <Suspense key={range} fallback={<MarketsSkeleton />}>
        <MarketsLoader range={range} />
      </Suspense>
    </div>
  );
}

function MarketsSkeleton() {
  return (
    <div className="space-y-6">
      <LoadingSkeleton kind="chart" />
      <LoadingSkeleton kind="table" />
    </div>
  );
}

async function MarketsLoader({ range }: { range: RangeParam }) {
  let data;
  try {
    data = await getCategoryBreakdown(range);
  } catch (e) {
    return <PanelError message={(e as Error).message} />;
  }

  if (data.items.length === 0) {
    return (
      <EmptyState
        title="No category data yet"
        description="Realized P/L is grouped by market category after the first sync."
      />
    );
  }

  return (
    <div className="space-y-6">
      <ChartCard
        title="Realized P/L by category"
        description="Sorted by magnitude; bars colored by sign."
      >
        <CategoryBreakdownChart items={data.items} />
      </ChartCard>

      <ChartCard
        title="Category breakdown"
        description="Trades, volume, win rate, exposure and P/L share per category."
      >
        <CategoryTable items={data.items} />
      </ChartCard>
    </div>
  );
}
