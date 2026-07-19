import { Suspense } from "react";
import { AlertTriangle } from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import { ChartCard } from "@/components/charts/ChartCard";
import { MetricTile } from "@/components/panels/MetricStat";
import { LoadingSkeleton } from "@/components/feedback/LoadingSkeleton";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { ReturnsHistogram } from "@/components/charts/ReturnsHistogram";
import { FilterBar } from "@/components/panels/FilterBar";
import { getEquity, getOverview, getReturnsHistogram } from "@/lib/api";
import {
  formatNumber,
  formatPercent,
  formatSignedPercent,
  pnlColorClass,
} from "@/lib/format";
import type { RangeParam } from "@/lib/types";
import { CumulativeReturnChart } from "./_components/CumulativeReturnChart";
import { PeriodicReturnsChart } from "./_components/PeriodicReturnsChart";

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

async function ReturnStats({ range }: { range: RangeParam }) {
  let k;
  try {
    k = await getOverview(range);
  } catch (e) {
    return <PanelError message={(e as Error).message} />;
  }
  return (
    <section
      aria-label="Return statistics"
      className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6"
    >
      <MetricTile
        label="TWR"
        value={formatPercent(k.twr_pct)}
        valueClassName={pnlColorClass(k.twr_pct)}
        tooltip="Time-weighted return: geometrically-chained daily Modified-Dietz returns (flow-neutral skill measure)."
      />
      <MetricTile
        label="XIRR"
        value={k.xirr_pct == null ? "—" : formatPercent(k.xirr_pct)}
        valueClassName={k.xirr_pct == null ? undefined : pnlColorClass(k.xirr_pct)}
        tooltip="Dollar-weighted internal rate of return — reflects the timing of deposits and withdrawals."
      />
      <MetricTile
        label="Total return"
        value={formatPercent(k.total_return_pct)}
        valueClassName={pnlColorClass(k.total_return_pct)}
      />
      <MetricTile
        label="ROI"
        value={formatPercent(k.roi_pct)}
        valueClassName={pnlColorClass(k.roi_pct)}
        tooltip="Total PnL over average capital at risk (avoids idle-cash distortion)."
      />
      <MetricTile
        label="Sharpe"
        value={formatNumber(k.sharpe, 2)}
        tooltip="Lo (2002) autocorrelation-corrected annualized Sharpe over the active-exposure universe."
      />
      <MetricTile
        label="Sortino"
        value={formatNumber(k.sortino, 2)}
        tooltip="Downside-deviation analogue of Sharpe (MAR = 0)."
      />
    </section>
  );
}

async function CumulativeReturnPanel({ range }: { range: RangeParam }) {
  let curve;
  try {
    curve = await getEquity(range);
  } catch (e) {
    return (
      <ChartCard title="Cumulative return" description="Chained daily returns">
        <PanelError message={(e as Error).message} />
      </ChartCard>
    );
  }
  return (
    <ChartCard title="Cumulative return" description="TWR-chained, flow-adjusted">
      <CumulativeReturnChart points={curve.points} />
    </ChartCard>
  );
}

async function PeriodicReturnsPanel({ range }: { range: RangeParam }) {
  let curve;
  try {
    curve = await getEquity(range);
  } catch (e) {
    return (
      <ChartCard title="Periodic returns" description="Daily return r_d">
        <PanelError message={(e as Error).message} />
      </ChartCard>
    );
  }
  return (
    <ChartCard title="Periodic returns" description="Daily Modified-Dietz return r_d">
      <PeriodicReturnsChart points={curve.points} />
    </ChartCard>
  );
}

async function HistogramPanel({ range }: { range: RangeParam }) {
  let hist;
  try {
    hist = await getReturnsHistogram({ range, basis: "daily" });
  } catch (e) {
    return (
      <ChartCard title="Returns distribution" description="Daily return histogram">
        <PanelError message={(e as Error).message} />
      </ChartCard>
    );
  }
  return (
    <ChartCard
      title="Returns distribution"
      description={`μ ${formatSignedPercent(hist.mean, { isRatio: true })} · σ ${formatPercent(hist.std, { isRatio: true })} · skew ${formatNumber(hist.skew, 2)}`}
    >
      <ReturnsHistogram data={hist} />
    </ChartCard>
  );
}

export default function PerformancePage({
  searchParams,
}: {
  searchParams: Record<string, string | string[] | undefined>;
}) {
  const range = parseRange(searchParams.preset);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Performance"
        description="Returns, risk-adjusted ratios and the daily-return distribution."
        actions={<FilterBar showDateRange={false} />}
      />

      <Suspense fallback={<LoadingSkeleton kind="kpi" count={6} />}>
        <ReturnStats range={range} />
      </Suspense>

      <Suspense fallback={<LoadingSkeleton kind="chart" />}>
        <CumulativeReturnPanel range={range} />
      </Suspense>

      <section className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Suspense fallback={<LoadingSkeleton kind="chart" />}>
          <PeriodicReturnsPanel range={range} />
        </Suspense>
        <Suspense fallback={<LoadingSkeleton kind="chart" />}>
          <HistogramPanel range={range} />
        </Suspense>
      </section>
    </div>
  );
}
