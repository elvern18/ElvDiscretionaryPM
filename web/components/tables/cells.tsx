"use client";

import * as React from "react";
import { ArrowDown, ArrowUp, ChevronsUpDown } from "lucide-react";
import type { Column } from "@tanstack/react-table";

import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import {
  pnlColorClass,
  pnlGlyph,
  formatCurrency,
  formatPercent,
  type Numeric,
} from "@/lib/format";

/** P/L value with a11y-safe color + directional glyph + tabular mono numerals. */
export function PnlText({
  value,
  kind = "currency",
}: {
  value: Numeric;
  kind?: "currency" | "percent";
}) {
  const text = kind === "currency" ? formatCurrency(value) : formatPercent(value);
  return (
    <span
      className={cn(
        "inline-flex items-center gap-0.5 font-mono tabular-nums",
        pnlColorClass(value)
      )}
    >
      <span aria-hidden>{pnlGlyph(value)}</span>
      {text}
    </span>
  );
}

/** Market title that links to the per-market detail page when we know its condition. */
export function MarketLink({
  conditionId,
  title,
}: {
  conditionId: string | null;
  title: string | null;
}) {
  const label = title ?? "Untitled market";
  if (!conditionId) {
    return <span className="block max-w-[24rem] truncate">{label}</span>;
  }
  return (
    <a
      href={`/positions/${conditionId}`}
      className="block max-w-[24rem] truncate text-foreground underline-offset-4 hover:text-brass hover:underline"
    >
      {label}
    </a>
  );
}

// Outcome chip: Yes → gain-soft, No → loss-soft, other multi-outcomes → neutral.
export function OutcomeTag({ outcome }: { outcome: string | null }) {
  if (!outcome) return <span className="text-muted-foreground">—</span>;
  const norm = outcome.trim().toLowerCase();
  const variant = norm === "yes" ? "profit" : norm === "no" ? "loss" : "secondary";
  return (
    <Badge variant={variant} className="font-medium uppercase tracking-wide">
      {outcome}
    </Badge>
  );
}

// Trade-side chip: BUY → gain-soft, SELL → loss-soft.
export function SideChip({ side }: { side: "BUY" | "SELL" }) {
  return (
    <Badge
      variant={side === "BUY" ? "profit" : "loss"}
      className="font-medium tracking-wide"
    >
      {side}
    </Badge>
  );
}

/** Sortable column header button used across the data tables. */
export function SortableHeader<TData>({
  column,
  children,
  align = "left",
}: {
  column: Column<TData, unknown>;
  children: React.ReactNode;
  align?: "left" | "right";
}) {
  const sorted = column.getIsSorted();
  return (
    <button
      type="button"
      onClick={() => column.toggleSorting(sorted === "asc")}
      className={cn(
        "inline-flex items-center gap-1 text-xs font-medium text-muted-foreground hover:text-foreground",
        align === "right" && "flex-row-reverse"
      )}
    >
      {children}
      {sorted === "asc" ? (
        <ArrowUp className="h-3 w-3" />
      ) : sorted === "desc" ? (
        <ArrowDown className="h-3 w-3" />
      ) : (
        <ChevronsUpDown className="h-3 w-3 opacity-50" />
      )}
    </button>
  );
}
