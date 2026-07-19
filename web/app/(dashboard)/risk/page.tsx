import { Suspense } from "react";
import { AlertTriangle } from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import { FilterBar } from "@/components/panels/FilterBar";
import { RiskPanel } from "@/components/panels/RiskPanel";
import { EmptyState } from "@/components/feedback/EmptyState";
import { LoadingSkeleton } from "@/components/feedback/LoadingSkeleton";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { getOverview, getRisk } from "@/lib/api";
import type { OverviewKPIs, RangeParam } from "@/lib/types";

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

// Risk page (spec §9.2 /risk). Tail risk (VaR/CVaR), risk-adjusted ratios,
// drawdown, exposure and concentration — rendered by the shared RiskPanel on
// the active-exposure universe (spec §5.2/§5.5/§5.6). Range filter via
// searchParams (FilterBar → ?preset); /api/risk only accepts a range preset.

function parseRange(v?: string): RangeParam {
  return v === "7d" || v === "30d" || v === "90d" || v === "ytd" ? v : "all";
}

export default function RiskPage({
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
        title="Risk"
        description="Tail risk, risk-adjusted ratios and concentration on the active-exposure universe."
        actions={<FilterBar showPresets showDateRange={false} />}
      />

      <Suspense key={range} fallback={<LoadingSkeleton kind="kpi" count={8} />}>
        <RiskLoader range={range} />
      </Suspense>
    </div>
  );
}

async function RiskLoader({ range }: { range: RangeParam }) {
  // Fetch both in parallel but isolate their failures (spec §9.5): the risk
  // payload drives the whole panel, while the overview only supplies three
  // supplementary risk-adjusted tiles. A getOverview() failure must NOT tear
  // down the risk panel, so we degrade to the panel without those tiles.
  const [riskRes, overviewRes] = await Promise.allSettled([
    getRisk({ range }),
    getOverview(range),
  ]);

  if (riskRes.status === "rejected") {
    return <PanelError message={(riskRes.reason as Error)?.message} />;
  }
  const risk = riskRes.value;

  if (risk.risk_universe_n === 0 && risk.num_positions === 0) {
    return (
      <EmptyState
        title="No risk analytics yet"
        description="Risk metrics appear once the first sync reconstructs active-exposure days."
      />
    );
  }

  const kpis: Pick<OverviewKPIs, "sharpe" | "sortino" | "max_drawdown_pct"> | undefined =
    overviewRes.status === "fulfilled"
      ? {
          sharpe: overviewRes.value.sharpe,
          sortino: overviewRes.value.sortino,
          max_drawdown_pct: overviewRes.value.max_drawdown_pct,
        }
      : undefined;

  return <RiskPanel data={risk} kpis={kpis} />;
}
