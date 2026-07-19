import { Suspense } from "react";
import { format, parseISO } from "date-fns";
import { AlertTriangle } from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import { KpiCard } from "@/components/kpi/KpiCard";
import { ChartCard } from "@/components/charts/ChartCard";
import { LoadingSkeleton } from "@/components/feedback/LoadingSkeleton";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { EquityCurveChart } from "@/components/charts/EquityCurveChart";
import { DrawdownChart } from "@/components/charts/DrawdownChart";
import { PnlCalendarHeatmap } from "@/components/charts/PnlCalendarHeatmap";
import { TradesTable } from "@/components/tables/TradesTable";
import { FilterBar } from "@/components/panels/FilterBar";
import { getCalendar, getDrawdown, getEquity, getOverview, getTrades } from "@/lib/api";
import {
  formatCurrency,
  formatPercent,
  formatSignedPercent,
  pnlColorClass,
  pnlGlyph,
  type Numeric,
} from "@/lib/format";
import type { RangeParam } from "@/lib/types";

const RANGES: RangeParam[] = ["7d", "30d", "90d", "ytd", "all"];

function parseRange(v: string | string[] | undefined): RangeParam {
  const s = Array.isArray(v) ? v[0] : v;
  return RANGES.includes(s as RangeParam) ? (s as RangeParam) : "all";
}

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

/** P/L headline with a11y-safe color + directional glyph (spec §9.4). */
function PnlValue({ value }: { value: Numeric }) {
  return (
    <span className={pnlColorClass(value)}>
      <span aria-hidden>{pnlGlyph(value)}</span> {formatCurrency(value)}
    </span>
  );
}

async function KpiPanel({ range }: { range: RangeParam }) {
  let k;
  try {
    k = await getOverview(range);
  } catch (e) {
    return <PanelError message={(e as Error).message} />;
  }

  let asOf = "";
  try {
    asOf = format(parseISO(k.as_of), "MMM d, HH:mm");
  } catch {
    asOf = "";
  }

  return (
    <section
      aria-label="Key performance indicators"
      className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6"
    >
      <KpiCard
        label="Equity"
        value={formatCurrency(k.equity)}
        emphasis
        hint={asOf ? `as of ${asOf}` : undefined}
      />
      <KpiCard
        label="Total return"
        value={formatPercent(k.total_return_pct)}
        deltaValue={k.total_return_pct}
        deltaText={formatSignedPercent(k.total_return_pct)}
      />
      <KpiCard label="Realized P/L" value={<PnlValue value={k.total_realized_pnl} />} />
      <KpiCard label="Unrealized P/L" value={<PnlValue value={k.total_unrealized_pnl} />} />
      <KpiCard
        label="TWR"
        value={formatPercent(k.twr_pct)}
        deltaValue={k.twr_pct}
        deltaText={formatSignedPercent(k.twr_pct)}
        hint={k.xirr_pct != null ? `XIRR ${formatPercent(k.xirr_pct)}` : undefined}
      />
      <KpiCard
        label="Open positions"
        value={String(k.open_positions)}
        hint={`${k.trades_count} trades · ${k.markets_traded} markets`}
      />
    </section>
  );
}

async function EquityPanel({ range }: { range: RangeParam }) {
  let curve;
  try {
    curve = await getEquity(range);
  } catch (e) {
    return (
      <ChartCard title="Equity curve" description="Flow-adjusted equity">
        <PanelError message={(e as Error).message} />
      </ChartCard>
    );
  }
  return (
    <ChartCard title="Equity curve" description="Flow-adjusted equity (TWR-chained)">
      <EquityCurveChart points={curve.points} />
    </ChartCard>
  );
}

async function DrawdownPanel({ range }: { range: RangeParam }) {
  let dd;
  try {
    dd = await getDrawdown(range);
  } catch (e) {
    return (
      <ChartCard title="Drawdown" description="Underwater curve">
        <PanelError message={(e as Error).message} />
      </ChartCard>
    );
  }
  return (
    <ChartCard
      title="Drawdown"
      description={`Max ${formatPercent(dd.max_drawdown_pct)} · current ${formatPercent(dd.current_drawdown_pct)}`}
    >
      <DrawdownChart points={dd.points} />
    </ChartCard>
  );
}

async function CalendarPanel() {
  let cal;
  try {
    cal = await getCalendar();
  } catch (e) {
    return (
      <ChartCard title="Daily P/L">
        <PanelError message={(e as Error).message} />
      </ChartCard>
    );
  }
  return (
    <ChartCard title="Daily P/L" description={`Realized PnL · ${cal.year}`}>
      <PnlCalendarHeatmap data={cal} />
    </ChartCard>
  );
}

async function RecentTradesPanel() {
  let res;
  try {
    res = await getTrades({ limit: 8 });
  } catch (e) {
    return (
      <ChartCard title="Recent trades">
        <PanelError message={(e as Error).message} />
      </ChartCard>
    );
  }
  return (
    <ChartCard
      title="Recent trades"
      description="Latest fills"
      action={
        <a
          href="/trades"
          className="text-xs text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
        >
          View all
        </a>
      }
    >
      <TradesTable trades={res.items} filterable={false} />
    </ChartCard>
  );
}

export default function OverviewPage({
  searchParams,
}: {
  searchParams: Record<string, string | string[] | undefined>;
}) {
  const range = parseRange(searchParams.preset);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Overview"
        description="Portfolio snapshot, equity curve, drawdown and activity."
        actions={<FilterBar showDateRange={false} />}
      />

      <Suspense fallback={<LoadingSkeleton kind="kpi" count={6} />}>
        <KpiPanel range={range} />
      </Suspense>

      <section className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Suspense fallback={<LoadingSkeleton kind="chart" />}>
          <EquityPanel range={range} />
        </Suspense>
        <Suspense fallback={<LoadingSkeleton kind="chart" />}>
          <DrawdownPanel range={range} />
        </Suspense>
      </section>

      <Suspense fallback={<LoadingSkeleton kind="chart" />}>
        <CalendarPanel />
      </Suspense>

      <Suspense fallback={<LoadingSkeleton kind="table" />}>
        <RecentTradesPanel />
      </Suspense>
    </div>
  );
}
