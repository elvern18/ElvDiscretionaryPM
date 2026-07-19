import { Suspense } from "react";
import { AlertTriangle } from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import { FilterBar } from "@/components/panels/FilterBar";
import { ChartCard } from "@/components/charts/ChartCard";
import { CalibrationPlot } from "@/components/charts/CalibrationPlot";
import { MetricTile } from "@/components/panels/MetricStat";
import { EmptyState } from "@/components/feedback/EmptyState";
import { LoadingSkeleton } from "@/components/feedback/LoadingSkeleton";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { getCalibration } from "@/lib/api";
import { formatNumber, formatPercent } from "@/lib/format";
import type { RangeParam } from "@/lib/types";
import { ReliabilityTable } from "./ReliabilityTable";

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

// Calibration page (spec §9.2 /calibration, §5.8). Reliability diagram, the
// forecasting-skill scores (Brier / log-loss / ECE / mean edge) and a per-decile
// reliability table with Wilson CIs. Held-to-resolution positions only.

function parseRange(v?: string): RangeParam {
  return v === "7d" || v === "30d" || v === "90d" || v === "ytd" ? v : "all";
}

export default function CalibrationPage({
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
        title="Calibration"
        description="Forecasting skill on resolved positions: reliability, Brier, log-loss and ECE."
        actions={<FilterBar showPresets showDateRange={false} />}
      />

      <Suspense key={range} fallback={<CalibrationSkeleton />}>
        <CalibrationLoader range={range} />
      </Suspense>
    </div>
  );
}

function CalibrationSkeleton() {
  return (
    <div className="space-y-6">
      <LoadingSkeleton kind="kpi" count={5} />
      <LoadingSkeleton kind="chart" />
    </div>
  );
}

async function CalibrationLoader({ range }: { range: RangeParam }) {
  let data;
  try {
    data = await getCalibration(range);
  } catch (e) {
    return <PanelError message={(e as Error).message} />;
  }

  if (data.n_resolved === 0 || data.bins.length === 0) {
    return (
      <EmptyState
        title="No resolved forecasts yet"
        description="Calibration needs positions held to resolution. It populates after markets settle."
      />
    );
  }

  return (
    <div className="space-y-6">
      <section
        aria-label="Forecasting skill scores"
        className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5"
      >
        <MetricTile
          label="Brier score"
          value={formatNumber(data.brier_score, 4)}
          tooltip="Mean squared forecast error (1/N · Σ(p − y)²). Lower is better; 0.25 is the coin-flip baseline."
        />
        <MetricTile
          label="Log loss"
          value={formatNumber(data.log_loss, 4)}
          tooltip="Negative log-likelihood of outcomes (p clipped to [1e-3, 1−1e-3]). Lower is better; punishes confident misses."
        />
        <MetricTile
          label="ECE"
          value={formatNumber(data.ece, 4)}
          tooltip="Expected Calibration Error: bin-weighted average gap between predicted probability and realized frequency."
        />
        <MetricTile
          label="Mean edge"
          value={formatPercent(data.mean_edge * 100)}
          valueClassName={data.mean_edge >= 0 ? "text-profit" : "text-loss"}
          tooltip="Forecasting alpha: mean of (y − p). Positive means outcomes resolved above the entry price paid."
        />
        <MetricTile
          label="Resolved"
          value={formatNumber(data.n_resolved, 0)}
          hint="held to resolution"
          tooltip="Number of resolved forecasts in the calibration sample."
        />
      </section>

      <ChartCard
        title="Reliability diagram"
        description="Predicted probability (entry price) vs realized frequency, with the perfect-calibration diagonal and per-bin Wilson CIs."
      >
        <CalibrationPlot data={data} />
      </ChartCard>

      <ChartCard
        title="Reliability table"
        description="Per-decile calibration with Wilson 95% intervals. Bins with n < 10 are shown muted."
      >
        <ReliabilityTable bins={data.bins} />
      </ChartCard>
    </div>
  );
}
