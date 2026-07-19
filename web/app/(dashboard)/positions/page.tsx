import { Suspense } from "react";
import { AlertTriangle } from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import { KpiCard } from "@/components/kpi/KpiCard";
import { ChartCard } from "@/components/charts/ChartCard";
import { LoadingSkeleton } from "@/components/feedback/LoadingSkeleton";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { PositionsTable } from "@/components/tables/PositionsTable";
import { getPositions } from "@/lib/api";
import { formatCurrency, pnlColorClass, pnlGlyph } from "@/lib/format";
import type { PositionSort } from "@/lib/types";
import { PositionsFilters } from "./_components/PositionsFilters";

const SORTS: PositionSort[] = ["value", "pnl", "end_date"];

function parseSort(v: string | string[] | undefined): PositionSort {
  const s = Array.isArray(v) ? v[0] : v;
  return SORTS.includes(s as PositionSort) ? (s as PositionSort) : "value";
}

function PanelError({ message }: { message?: string }) {
  return (
    <Alert variant="destructive">
      <AlertTriangle className="h-4 w-4" />
      <AlertTitle>Couldn&rsquo;t load positions</AlertTitle>
      <AlertDescription>
        {message ?? "The backend request failed. Try refreshing."}
      </AlertDescription>
    </Alert>
  );
}

async function PositionsPanel({
  sort,
  redeemableOnly,
}: {
  sort: PositionSort;
  redeemableOnly: boolean;
}) {
  let data;
  try {
    data = await getPositions({ sort, redeemable_only: redeemableOnly });
  } catch (e) {
    return <PanelError message={(e as Error).message} />;
  }

  const redeemableCount = data.positions.filter((p) => p.redeemable).length;

  return (
    <div className="space-y-6">
      <section
        aria-label="Open exposure summary"
        className="grid grid-cols-2 gap-4 md:grid-cols-4"
      >
        <KpiCard label="Positions value" value={formatCurrency(data.total_value)} emphasis />
        <KpiCard
          label="Unrealized P/L"
          value={
            <span className={pnlColorClass(data.total_unrealized_pnl)}>
              <span aria-hidden>{pnlGlyph(data.total_unrealized_pnl)}</span>{" "}
              {formatCurrency(data.total_unrealized_pnl)}
            </span>
          }
        />
        <KpiCard label="Open positions" value={String(data.count)} />
        <KpiCard
          label="Redeemable"
          value={String(redeemableCount)}
          hint={redeemableCount > 0 ? "Ready to settle" : undefined}
        />
      </section>

      <ChartCard title="Open positions" description="Current inventory, marked to last price">
        <PositionsTable positions={data.positions} />
      </ChartCard>
    </div>
  );
}

export default function PositionsPage({
  searchParams,
}: {
  searchParams: Record<string, string | string[] | undefined>;
}) {
  const sort = parseSort(searchParams.sort);
  const redeemableOnly = searchParams.redeemable === "true";

  return (
    <div className="space-y-6">
      <PageHeader
        title="Positions"
        description="Open inventory with mark-to-market value and unrealized P/L."
        actions={<PositionsFilters />}
      />

      <Suspense fallback={<LoadingSkeleton kind="table" count={8} />}>
        <PositionsPanel sort={sort} redeemableOnly={redeemableOnly} />
      </Suspense>
    </div>
  );
}
