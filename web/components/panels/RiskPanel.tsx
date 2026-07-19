"use client";

import { AlertTriangle } from "lucide-react";

import { cn } from "@/lib/utils";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { MetricTile } from "@/components/panels/MetricStat";
import {
  formatCurrency,
  formatNumber,
  formatPercent,
} from "@/lib/format";
import type { OverviewKPIs, RiskPanel as RiskPanelData } from "@/lib/types";

export interface RiskPanelProps {
  data: RiskPanelData;
  /** Risk-adjusted ratios live on OverviewKPIs (spec §7.1); pass them to fill the grid. */
  kpis?: Pick<OverviewKPIs, "sharpe" | "sortino" | "max_drawdown_pct">;
  className?: string;
}

// Risk stat grid (spec §5.2/§5.5/§5.6) with the active-exposure universe note
// and the marking-fallback caveat. Each tile carries a tooltip glossing the
// metric. VaR/CVaR are loss magnitudes → loss-colored.
export function RiskPanel({ data, kpis, className }: RiskPanelProps) {
  return (
    <div className={cn("space-y-4", className)}>
      <UniverseNote data={data} />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-4">
        <MetricTile
          label="VaR 95%"
          value={formatCurrency(data.var_95)}
          valueClassName="text-loss"
          tooltip="Historical 1-day Value-at-Risk: the loss not exceeded on 95% of active-exposure days."
          hint={`${data.var_method} · per ${data.horizon.replace(/_/g, " ")}`}
        />
        <MetricTile
          label="VaR 99%"
          value={formatCurrency(data.var_99)}
          valueClassName="text-loss"
          tooltip="1-day Value-at-Risk at the 99% confidence level."
        />
        <MetricTile
          label="CVaR 95%"
          value={formatCurrency(data.cvar_95)}
          valueClassName="text-loss"
          tooltip="Conditional VaR (Expected Shortfall): the average loss on the worst 5% of days. Coherent tail measure."
        />
        <MetricTile
          label="CVaR 99%"
          value={formatCurrency(data.cvar_99)}
          valueClassName="text-loss"
          tooltip="Average loss on the worst 1% of active-exposure days."
        />

        {kpis && (
          <>
            <MetricTile
              label="Sharpe"
              value={formatNumber(kpis.sharpe, 2)}
              tooltip="Annualized excess return per unit of volatility (rf=0), Lo autocorrelation-corrected over the active-exposure universe."
            />
            <MetricTile
              label="Sortino"
              value={formatNumber(kpis.sortino, 2)}
              tooltip="Like Sharpe but penalizes only downside deviation (MAR=0)."
            />
            <MetricTile
              label="Max Drawdown"
              value={formatPercent(kpis.max_drawdown_pct)}
              valueClassName="text-loss"
              tooltip="Largest peak-to-trough decline of flow-adjusted equity (computed on the full calendar, not the active-exposure universe)."
            />
          </>
        )}

        <MetricTile
          label="Gross Exposure"
          value={formatCurrency(data.gross_exposure)}
          tooltip="Sum of current position values (Σ currentValue)."
        />
        <MetricTile
          label="Net Exposure"
          value={formatCurrency(data.net_exposure)}
          tooltip="Signed YES-equivalent exposure summed across positions."
        />
        <MetricTile
          label="Exposure / Equity"
          value={formatPercent(data.exposure_pct_equity)}
          tooltip="Deployed capital as a share of total equity."
        />
        <MetricTile
          label="Largest Position"
          value={formatPercent(data.largest_position_pct)}
          tooltip="Share of gross exposure held in the single largest position."
        />
        <MetricTile
          label="Top-5 Concentration"
          value={formatPercent(data.top5_concentration_pct)}
          tooltip="Combined share of the five largest positions (event-weighted)."
        />
        <MetricTile
          label="HHI"
          value={formatNumber(data.herfindahl_index, 3)}
          tooltip="Herfindahl index Σ wᵢ²: 0 = perfectly diversified, 1 = a single holding."
        />
        <MetricTile
          label="Effective Positions"
          value={formatNumber(data.effective_positions, 1)}
          hint={`${data.num_positions} held`}
          tooltip="1 / HHI — the diversification-equivalent number of equal-weight positions."
        />
        <MetricTile
          label="Worst Event-Day Loss"
          value={formatCurrency(data.event_cluster_worst_day_loss)}
          valueClassName="text-loss"
          tooltip="Stress: combined value of positions resolving on the single worst event day."
        />
      </div>
    </div>
  );
}

function UniverseNote({ data }: { data: RiskPanelData }) {
  return (
    <Alert>
      <AlertTitle className="text-sm">Risk universe</AlertTitle>
      <AlertDescription className="text-xs text-muted-foreground">
        Volatility and tail metrics use the{" "}
        <strong className="text-foreground">active-exposure</strong> universe —{" "}
        <span className="font-mono tabular-nums">{data.risk_universe_n}</span> days,
        annualized by A* ={" "}
        <span className="font-mono tabular-nums">
          {formatNumber(data.annualization_factor, 1)}
        </span>
        . Idle flat-cash days are excluded so volatility is not deflated.
        {data.marking_fallback_days > 0 && (
          <span className="mt-1 flex items-center gap-1 text-warn">
            <AlertTriangle className="h-3 w-3" />
            {data.marking_fallback_days} day(s) used avg-cost-anchored marks —
            VaR/CVaR are upper-biased on those days.
          </span>
        )}
      </AlertDescription>
    </Alert>
  );
}
