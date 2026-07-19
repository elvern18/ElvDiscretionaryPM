import { describe, expect, it, beforeAll } from "vitest";
import { render, screen } from "@testing-library/react";

import { CumulativeReturnChart } from "@/app/(dashboard)/performance/_components/CumulativeReturnChart";
import { PeriodicReturnsChart } from "@/app/(dashboard)/performance/_components/PeriodicReturnsChart";
import { PriceHistoryChart } from "@/app/(dashboard)/positions/[conditionId]/_components/PriceHistoryChart";
import type { EquityPoint, TradeRow } from "@/lib/types";

// Recharts' ResponsiveContainer relies on ResizeObserver, absent in jsdom.
beforeAll(() => {
  class RO {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  (globalThis as unknown as { ResizeObserver: typeof RO }).ResizeObserver = RO;
});

const point = (over: Partial<EquityPoint> = {}): EquityPoint => ({
  day: "2026-01-01",
  equity: "1000",
  net_flow: "0",
  daily_return: 0.02,
  cum_return: 0.05,
  ...over,
});

const trade = (over: Partial<TradeRow> = {}): TradeRow => ({
  id: 1,
  ts: "2026-01-01T10:00:00Z",
  condition_id: "0xabc",
  title: "Will X win?",
  category: "Politics",
  outcome: "Yes",
  side: "BUY",
  price: "0.4",
  size: "10",
  usdc_amount: "4",
  realized_pnl: null,
  transaction_hash: null,
  ...over,
});

describe("CumulativeReturnChart", () => {
  it("shows an empty state when no point has a defined cumulative return", () => {
    render(<CumulativeReturnChart points={[point({ cum_return: null })]} />);
    expect(screen.getByText(/no return history yet/i)).toBeInTheDocument();
  });

  it("renders a chart container when cumulative returns are present", () => {
    const { container } = render(
      <CumulativeReturnChart
        points={[point({ day: "2026-01-01", cum_return: 0 }), point({ day: "2026-01-02", cum_return: 0.1 })]}
      />
    );
    expect(container.querySelector("[data-chart]")).toBeTruthy();
    expect(screen.queryByText(/no return history yet/i)).toBeNull();
  });
});

describe("PeriodicReturnsChart", () => {
  it("shows an empty state when no day has a defined return", () => {
    render(<PeriodicReturnsChart points={[point({ daily_return: null })]} />);
    expect(screen.getByText(/no periodic returns yet/i)).toBeInTheDocument();
  });

  it("renders a chart container when daily returns are present", () => {
    const { container } = render(
      <PeriodicReturnsChart
        points={[point({ daily_return: 0.03 }), point({ day: "2026-01-02", daily_return: -0.01 })]}
      />
    );
    expect(container.querySelector("[data-chart]")).toBeTruthy();
  });
});

describe("PriceHistoryChart", () => {
  it("shows an empty state when there are no fills", () => {
    render(<PriceHistoryChart trades={[]} />);
    expect(screen.getByText(/no fills to plot/i)).toBeInTheDocument();
  });

  it("renders a chart container when fills exist", () => {
    const { container } = render(
      <PriceHistoryChart
        trades={[trade({ side: "BUY", price: "0.4" }), trade({ id: 2, side: "SELL", price: "0.6" })]}
      />
    );
    expect(container.querySelector("[data-chart]")).toBeTruthy();
  });
});
