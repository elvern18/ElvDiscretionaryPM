import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { PnlText } from "@/components/tables/cells";
import { formatCurrency, formatNumber, formatPercent } from "@/lib/format";
import type { CategoryBreakdown } from "@/lib/types";

// Per-category performance breakdown (spec §5.5). Trades, volume, realized P/L,
// win rate, exposure and the share of total P/L each category contributed.
export function CategoryTable({ items }: { items: CategoryBreakdown[] }) {
  const rows = [...items].sort(
    (a, b) => Number(b.realized_pnl) - Number(a.realized_pnl)
  );

  return (
    <Table aria-label="Per-category performance breakdown">
      <TableHeader>
        <TableRow>
          <TableHead>Category</TableHead>
          <TableHead className="text-right">Trades</TableHead>
          <TableHead className="text-right">Volume</TableHead>
          <TableHead className="text-right">Realized P/L</TableHead>
          <TableHead className="text-right">Win rate</TableHead>
          <TableHead className="text-right">Exposure</TableHead>
          <TableHead className="text-right">P/L share</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((c) => (
          <TableRow key={c.category}>
            <TableCell className="font-medium">{c.category}</TableCell>
            <TableCell className="text-right font-mono tabular-nums">
              {formatNumber(c.trades, 0)}
            </TableCell>
            <TableCell className="text-right font-mono tabular-nums">
              {formatCurrency(c.volume)}
            </TableCell>
            <TableCell className="text-right">
              <span className="flex justify-end">
                <PnlText value={c.realized_pnl} />
              </span>
            </TableCell>
            <TableCell className="text-right font-mono tabular-nums">
              {formatPercent(c.win_rate, { isRatio: true })}
            </TableCell>
            <TableCell className="text-right font-mono tabular-nums">
              {formatCurrency(c.exposure)}
            </TableCell>
            <TableCell className="text-right font-mono tabular-nums">
              {formatPercent(c.pnl_share_pct)}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
