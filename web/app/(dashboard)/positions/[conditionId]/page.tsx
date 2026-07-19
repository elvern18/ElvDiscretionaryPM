import { Suspense } from "react";
import { format, parseISO } from "date-fns";
import { AlertTriangle, ArrowLeft } from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import { KpiCard } from "@/components/kpi/KpiCard";
import { ChartCard } from "@/components/charts/ChartCard";
import { LoadingSkeleton } from "@/components/feedback/LoadingSkeleton";
import { EmptyState } from "@/components/feedback/EmptyState";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { TradesTable } from "@/components/tables/TradesTable";
import { getPositions, getTrades } from "@/lib/api";
import { formatCurrency, formatNumber, pnlColorClass, pnlGlyph } from "@/lib/format";
import type { OpenPosition, TradeRow } from "@/lib/types";
import { PriceHistoryChart } from "./_components/PriceHistoryChart";

function PanelError({ message }: { message?: string }) {
  return (
    <Alert variant="destructive">
      <AlertTriangle className="h-4 w-4" />
      <AlertTitle>Couldn&rsquo;t load this market</AlertTitle>
      <AlertDescription>
        {message ?? "The backend request failed. Try refreshing."}
      </AlertDescription>
    </Alert>
  );
}

function BackLink() {
  return (
    <a
      href="/positions"
      className="inline-flex items-center gap-1 text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
    >
      <ArrowLeft className="h-4 w-4" />
      Back to positions
    </a>
  );
}

async function MarketDetail({ conditionId }: { conditionId: string }) {
  let position: OpenPosition | undefined;
  let marketTrades: TradeRow[] = [];

  try {
    // No condition-scoped endpoint exists in the §7 contract; the account is
    // small (≤ a few hundred fills), so we page the trade ledger once and filter
    // client-side, and read the open snapshot for the live mark.
    const [positions, trades] = await Promise.all([
      getPositions(),
      getTrades({ limit: 200 }),
    ]);
    position = positions.positions.find((p) => p.condition_id === conditionId);
    marketTrades = trades.items.filter((t) => t.condition_id === conditionId);
  } catch (e) {
    return <PanelError message={(e as Error).message} />;
  }

  const first = marketTrades[0];
  const title = position?.title ?? first?.title ?? "Market";
  const category = position?.category ?? first?.category ?? null;
  const outcome = position?.outcome ?? first?.outcome ?? null;

  if (!position && marketTrades.length === 0) {
    return (
      <div className="space-y-4">
        <BackLink />
        <EmptyState
          title="Market not found"
          description="No open position or fills were found for this market. It may have settled before your history starts."
        />
      </div>
    );
  }

  const endDate = (() => {
    if (!position?.end_date) return null;
    try {
      return format(parseISO(position.end_date), "MMM d, yyyy");
    } catch {
      return null;
    }
  })();

  // Display-only realized aggregate (parsing Decimals for presentation, never math).
  const realizedDisplay = marketTrades.reduce(
    (acc, t) => acc + (t.realized_pnl != null ? Number(t.realized_pnl) : 0),
    0
  );
  const hasRealized = marketTrades.some((t) => t.realized_pnl != null);

  return (
    <div className="space-y-6">
      <BackLink />

      <h2 className="font-display text-xl font-semibold tracking-tight">{title}</h2>

      <div className="flex flex-wrap items-center gap-2">
        {outcome && (
          <Badge variant="outline" className="font-normal">
            {outcome}
          </Badge>
        )}
        {category && <Badge variant="secondary">{category}</Badge>}
        {position?.redeemable && <Badge variant="brass">Redeemable</Badge>}
        {endDate && (
          <span className="text-xs text-muted-foreground">Ends {endDate}</span>
        )}
        <span className="font-mono text-xs text-muted-foreground">{conditionId}</span>
      </div>

      <section
        aria-label="Position metrics"
        className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6"
      >
        <KpiCard
          label="Size"
          value={position ? formatNumber(position.size, 2) : "—"}
          hint="shares held"
        />
        <KpiCard
          label="Avg cost"
          value={position ? formatNumber(position.avg_price, 3) : "—"}
        />
        <KpiCard
          label="Mark"
          value={position ? formatNumber(position.cur_price, 3) : "—"}
        />
        <KpiCard
          label="Value"
          value={position ? formatCurrency(position.current_value) : "—"}
          emphasis={!!position}
        />
        <KpiCard
          label="Unrealized P/L"
          value={
            position ? (
              <span className={pnlColorClass(position.cash_pnl)}>
                <span aria-hidden>{pnlGlyph(position.cash_pnl)}</span>{" "}
                {formatCurrency(position.cash_pnl)}
              </span>
            ) : (
              "—"
            )
          }
        />
        <KpiCard
          label="Realized P/L"
          value={
            hasRealized ? (
              <span className={pnlColorClass(realizedDisplay)}>
                <span aria-hidden>{pnlGlyph(realizedDisplay)}</span>{" "}
                {formatCurrency(realizedDisplay)}
              </span>
            ) : (
              "—"
            )
          }
          hint={`${marketTrades.length} fill${marketTrades.length === 1 ? "" : "s"}`}
        />
      </section>

      <ChartCard title="Fill price path" description="BUY (green) / SELL (red) fills over time">
        <PriceHistoryChart trades={marketTrades} />
      </ChartCard>

      <ChartCard title="Lifecycle" description="Chronological fills for this market">
        <TradesTable trades={marketTrades} filterable={false} />
      </ChartCard>
    </div>
  );
}

export default function PositionDetailPage({
  params,
}: {
  params: { conditionId: string };
}) {
  const conditionId = decodeURIComponent(params.conditionId);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Market detail"
        description="Per-market fills, price path and realized / unrealized P/L."
      />
      <Suspense fallback={<LoadingSkeleton kind="chart" />}>
        <MarketDetail conditionId={conditionId} />
      </Suspense>
    </div>
  );
}
