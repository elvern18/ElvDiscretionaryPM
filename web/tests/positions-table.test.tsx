import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";

import { PositionsTable } from "@/components/tables/PositionsTable";
import type { OpenPosition } from "@/lib/types";

const position = (over: Partial<OpenPosition> = {}): OpenPosition => ({
  token_id: "t1",
  condition_id: "0xabc",
  title: "Will X win the election?",
  category: "Politics",
  outcome: "Yes",
  size: "10",
  avg_price: "0.4",
  cur_price: "0.6",
  current_value: "6",
  cash_pnl: "2",
  percent_pnl: "50",
  redeemable: false,
  end_date: null,
  ...over,
});

describe("PositionsTable", () => {
  it("shows an empty state when there are no positions", () => {
    render(<PositionsTable positions={[]} />);
    expect(screen.getByText(/no open positions/i)).toBeInTheDocument();
  });

  it("formats current value as USD and links the market title to its detail page", () => {
    render(<PositionsTable positions={[position()]} />);
    expect(screen.getByText("$6.00")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: /will x win/i });
    expect(link).toHaveAttribute("href", "/positions/0xabc");
  });

  it("colors a positive P/L with the profit class and the ▲ glyph", () => {
    render(<PositionsTable positions={[position({ cash_pnl: "2" })]} />);
    const pnl = screen.getByText("$2.00");
    expect(pnl).toHaveClass("text-profit");
    expect(screen.getAllByText("▲").length).toBeGreaterThan(0);
  });

  it("colors a negative P/L with the loss class and the ▼ glyph", () => {
    render(
      <PositionsTable
        positions={[position({ cash_pnl: "-3", percent_pnl: "-25" })]}
      />
    );
    const pnl = screen.getByText("-$3.00");
    expect(pnl).toHaveClass("text-loss");
    expect(screen.getAllByText("▼").length).toBeGreaterThan(0);
  });

  it("renders a plain (unlinked) title when the condition id is unknown", () => {
    render(<PositionsTable positions={[position({ condition_id: null })]} />);
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText(/will x win/i)).toBeInTheDocument();
  });
});
