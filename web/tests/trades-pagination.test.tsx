import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";

const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
  usePathname: () => "/trades",
  useSearchParams: () => new URLSearchParams(""),
}));

import { TradesPagination } from "@/app/(dashboard)/trades/_components/TradesPagination";

describe("TradesPagination", () => {
  it("summarizes the current page range against the total", () => {
    render(<TradesPagination total={120} limit={50} offset={0} />);
    expect(screen.getByText("1–50 of 120")).toBeInTheDocument();
  });

  it("disables Previous on the first page and enables Next when more rows remain", () => {
    render(<TradesPagination total={120} limit={50} offset={0} />);
    expect(screen.getByRole("button", { name: /previous/i })).toBeDisabled();
    expect(screen.getByRole("button", { name: /next/i })).toBeEnabled();
  });

  it("disables Next on the final page", () => {
    render(<TradesPagination total={120} limit={50} offset={100} />);
    expect(screen.getByText("101–120 of 120")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /next/i })).toBeDisabled();
    expect(screen.getByRole("button", { name: /previous/i })).toBeEnabled();
  });
});
