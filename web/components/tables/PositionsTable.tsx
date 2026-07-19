"use client";

import * as React from "react";
import {
  type ColumnDef,
  type SortingState,
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
} from "@tanstack/react-table";

import { cn } from "@/lib/utils";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { EmptyState } from "@/components/feedback/EmptyState";
import { formatCurrency, formatNumber } from "@/lib/format";
import { numericSortingFn } from "@/components/tables/sorting";
import {
  MarketLink,
  OutcomeTag,
  PnlText,
  SortableHeader,
} from "@/components/tables/cells";
import type { OpenPosition } from "@/lib/types";

export interface PositionsTableProps {
  positions: OpenPosition[];
  className?: string;
}

const columns: ColumnDef<OpenPosition>[] = [
  {
    accessorKey: "title",
    header: ({ column }) => <SortableHeader column={column}>Market</SortableHeader>,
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
    accessorKey: "outcome",
    header: "Outcome",
    cell: ({ row }) => <OutcomeTag outcome={row.original.outcome} />,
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
    accessorKey: "avg_price",
    sortingFn: numericSortingFn,
    header: ({ column }) => (
      <SortableHeader column={column} align="right">Avg</SortableHeader>
    ),
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">{formatNumber(row.original.avg_price, 3)}</span>
    ),
  },
  {
    accessorKey: "cur_price",
    sortingFn: numericSortingFn,
    header: ({ column }) => (
      <SortableHeader column={column} align="right">Mark</SortableHeader>
    ),
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">{formatNumber(row.original.cur_price, 3)}</span>
    ),
  },
  {
    accessorKey: "current_value",
    sortingFn: numericSortingFn,
    header: ({ column }) => (
      <SortableHeader column={column} align="right">Value</SortableHeader>
    ),
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">{formatCurrency(row.original.current_value)}</span>
    ),
  },
  {
    accessorKey: "cash_pnl",
    sortingFn: numericSortingFn,
    header: ({ column }) => (
      <SortableHeader column={column} align="right">P/L</SortableHeader>
    ),
    cell: ({ row }) => <PnlText value={row.original.cash_pnl} />,
  },
  {
    accessorKey: "percent_pnl",
    sortingFn: numericSortingFn,
    header: ({ column }) => (
      <SortableHeader column={column} align="right">P/L %</SortableHeader>
    ),
    cell: ({ row }) => <PnlText value={row.original.percent_pnl} kind="percent" />,
  },
  {
    accessorKey: "redeemable",
    header: "Status",
    cell: ({ row }) =>
      row.original.redeemable ? (
        <Badge variant="brass">Redeemable</Badge>
      ) : (
        <Badge variant="secondary">Open</Badge>
      ),
  },
];

const RIGHT_ALIGNED = new Set([
  "size",
  "avg_price",
  "cur_price",
  "current_value",
  "cash_pnl",
  "percent_pnl",
]);

export function PositionsTable({ positions, className }: PositionsTableProps) {
  const [sorting, setSorting] = React.useState<SortingState>([
    { id: "current_value", desc: true },
  ]);

  const table = useReactTable({
    data: positions,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  if (positions.length === 0) {
    return (
      <EmptyState
        title="No open positions"
        description="Open inventory will appear here after the next sync."
      />
    );
  }

  return (
    <div className={cn("rounded-lg border", className)}>
      <Table>
        <TableHeader>
          {table.getHeaderGroups().map((group) => (
            <TableRow key={group.id}>
              {group.headers.map((header) => (
                <TableHead
                  key={header.id}
                  className={RIGHT_ALIGNED.has(header.column.id) ? "text-right" : undefined}
                >
                  {flexRender(header.column.columnDef.header, header.getContext())}
                </TableHead>
              ))}
            </TableRow>
          ))}
        </TableHeader>
        <TableBody>
          {table.getRowModel().rows.map((row) => (
            <TableRow key={row.id}>
              {row.getVisibleCells().map((cell) => (
                <TableCell
                  key={cell.id}
                  className={RIGHT_ALIGNED.has(cell.column.id) ? "text-right" : undefined}
                >
                  {flexRender(cell.column.columnDef.cell, cell.getContext())}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
