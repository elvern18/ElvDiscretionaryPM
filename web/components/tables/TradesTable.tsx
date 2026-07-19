"use client";

import * as React from "react";
import {
  type ColumnDef,
  type SortingState,
  flexRender,
  getCoreRowModel,
  getFilteredRowModel,
  getSortedRowModel,
  useReactTable,
} from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import { format, parseISO } from "date-fns";
import { Search } from "lucide-react";

import { cn } from "@/lib/utils";
import { Input } from "@/components/ui/input";
import { EmptyState } from "@/components/feedback/EmptyState";
import { formatCurrency, formatNumber } from "@/lib/format";
import { numericSortingFn } from "@/components/tables/sorting";
import {
  MarketLink,
  OutcomeTag,
  PnlText,
  SideChip,
  SortableHeader,
} from "@/components/tables/cells";
import type { TradeRow } from "@/lib/types";

export interface TradesTableProps {
  trades: TradeRow[];
  /** Show the client-side search box (default on). */
  filterable?: boolean;
  className?: string;
}

const GRID = "7rem minmax(9rem,1fr) 3.5rem 6rem 4.5rem 5rem 6rem 6rem";
const RIGHT = new Set(["price", "size", "usdc_amount", "realized_pnl"]);

function tradeTime(ts: string): string {
  try {
    return format(parseISO(ts), "MMM d, HH:mm");
  } catch {
    return ts;
  }
}

const columns: ColumnDef<TradeRow>[] = [
  {
    accessorKey: "ts",
    header: ({ column }) => <SortableHeader column={column}>Time</SortableHeader>,
    cell: ({ row }) => (
      <span className="font-mono tabular-nums text-muted-foreground">
        {tradeTime(row.original.ts)}
      </span>
    ),
  },
  {
    accessorKey: "title",
    header: "Market",
    cell: ({ row }) => (
      <div className="min-w-0">
        <MarketLink conditionId={row.original.condition_id} title={row.original.title} />
        {row.original.category && (
          <span className="block truncate text-[11px] text-muted-foreground">
            {row.original.category}
          </span>
        )}
      </div>
    ),
  },
  {
    accessorKey: "side",
    header: ({ column }) => <SortableHeader column={column}>Side</SortableHeader>,
    cell: ({ row }) => <SideChip side={row.original.side} />,
  },
  {
    accessorKey: "outcome",
    header: "Outcome",
    cell: ({ row }) => <OutcomeTag outcome={row.original.outcome} />,
  },
  {
    accessorKey: "price",
    sortingFn: numericSortingFn,
    header: ({ column }) => (
      <SortableHeader column={column} align="right">Price</SortableHeader>
    ),
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">{formatNumber(row.original.price, 3)}</span>
    ),
  },
  {
    accessorKey: "size",
    sortingFn: numericSortingFn,
    header: ({ column }) => (
      <SortableHeader column={column} align="right">Size</SortableHeader>
    ),
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">{formatNumber(row.original.size, 2)}</span>
    ),
  },
  {
    accessorKey: "usdc_amount",
    sortingFn: numericSortingFn,
    header: ({ column }) => (
      <SortableHeader column={column} align="right">Amount</SortableHeader>
    ),
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">{formatCurrency(row.original.usdc_amount)}</span>
    ),
  },
  {
    accessorKey: "realized_pnl",
    sortingFn: numericSortingFn,
    header: ({ column }) => (
      <SortableHeader column={column} align="right">P/L</SortableHeader>
    ),
    cell: ({ row }) =>
      row.original.realized_pnl == null ? (
        <span className="text-muted-foreground">—</span>
      ) : (
        <PnlText value={row.original.realized_pnl} />
      ),
  },
];

// Virtualized trade/activity log (spec §9.3 — TradeLog). Rows are windowed via
// @tanstack/react-virtual so the full lifetime ledger stays smooth.
export function TradesTable({ trades, filterable = true, className }: TradesTableProps) {
  const [sorting, setSorting] = React.useState<SortingState>([{ id: "ts", desc: true }]);
  const [globalFilter, setGlobalFilter] = React.useState("");
  const parentRef = React.useRef<HTMLDivElement>(null);

  const table = useReactTable({
    data: trades,
    columns,
    state: { sorting, globalFilter },
    onSortingChange: setSorting,
    onGlobalFilterChange: setGlobalFilter,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
  });

  const rows = table.getRowModel().rows;
  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => 40,
    overscan: 12,
  });

  if (trades.length === 0) {
    return (
      <EmptyState
        title="No trades yet"
        description="The activity ledger populates after the first sync."
      />
    );
  }

  return (
    <div className={cn("space-y-3", className)}>
      {filterable && (
        <div className="relative max-w-xs">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
          <Input
            value={globalFilter}
            onChange={(e) => setGlobalFilter(e.target.value)}
            placeholder="Filter trades…"
            aria-label="Filter trades"
            className="pl-8"
          />
        </div>
      )}

      {/*
        Virtualized div-grid carrying explicit ARIA table semantics (spec §9.5):
        role="table" wraps rowgroups → rows → cells so screen readers expose the
        structure that the CSS-grid layout otherwise hides. aria-rowcount/-rowindex
        report the true row total even though only a window is in the DOM.
      */}
      <div
        className="rounded-lg border"
        role="table"
        aria-label="Trades"
        aria-rowcount={rows.length + 1}
        aria-colcount={columns.length}
      >
        <div role="rowgroup">
          <div
            role="row"
            aria-rowindex={1}
            className="grid items-center gap-2 border-b bg-card px-3 py-2"
            style={{ gridTemplateColumns: GRID }}
          >
            {table.getHeaderGroups()[0]?.headers.map((header) => (
              <div
                key={header.id}
                role="columnheader"
                className={RIGHT.has(header.column.id) ? "text-right" : undefined}
              >
                {flexRender(header.column.columnDef.header, header.getContext())}
              </div>
            ))}
          </div>
        </div>

        <div ref={parentRef} role="rowgroup" className="max-h-[28rem] overflow-auto">
          <div
            role="presentation"
            style={{ height: virtualizer.getTotalSize(), position: "relative" }}
          >
            {virtualizer.getVirtualItems().map((vItem) => {
              const row = rows[vItem.index];
              return (
                <div
                  key={row.id}
                  role="row"
                  aria-rowindex={vItem.index + 2}
                  className="grid items-center gap-2 border-b border-border/60 px-3 text-sm transition-colors hover:bg-secondary"
                  style={{
                    gridTemplateColumns: GRID,
                    position: "absolute",
                    top: 0,
                    left: 0,
                    width: "100%",
                    height: vItem.size,
                    transform: `translateY(${vItem.start}px)`,
                  }}
                >
                  {row.getVisibleCells().map((cell) => (
                    <div
                      key={cell.id}
                      role="cell"
                      className={cn(
                        "min-w-0 truncate",
                        RIGHT.has(cell.column.id) && "text-right"
                      )}
                    >
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </div>
                  ))}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
