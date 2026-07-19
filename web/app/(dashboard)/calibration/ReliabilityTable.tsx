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
import { MIN_BIN_N } from "@/components/charts/calibration-utils";
import { formatPercent } from "@/lib/format";
import type { CalibrationBin } from "@/lib/types";

// Per-decile reliability table (spec §5.8): predicted vs realized frequency with
// Wilson 95% CIs. Bins below the §5 display gate (n<10) are shown muted.
export function ReliabilityTable({ bins }: { bins: CalibrationBin[] }) {
  const rows = bins.filter((b) => b.n > 0);

  if (rows.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">No populated probability bins.</p>
    );
  }

  return (
    <Table aria-label="Reliability by probability decile">
      <TableHeader>
        <TableRow>
          <TableHead>Probability bin</TableHead>
          <TableHead className="text-right">n</TableHead>
          <TableHead className="text-right">Mean predicted</TableHead>
          <TableHead className="text-right">Realized</TableHead>
          <TableHead className="text-right">Wilson 95% CI</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((b, i) => {
          const lowSample = b.n < MIN_BIN_N;
          return (
            <TableRow key={i} className={cn(lowSample && "text-muted-foreground")}>
              <TableCell className="font-mono tabular-nums">
                <span className="inline-flex items-center gap-2">
                  {formatPercent(b.p_lower * 100, { digits: 0 })}&ndash;
                  {formatPercent(b.p_upper * 100, { digits: 0 })}
                  {lowSample && (
                    <Badge variant="outline" className="font-normal">
                      low n
                    </Badge>
                  )}
                </span>
              </TableCell>
              <TableCell className="text-right font-mono tabular-nums">{b.n}</TableCell>
              <TableCell className="text-right font-mono tabular-nums">
                {formatPercent(b.mean_pred * 100)}
              </TableCell>
              <TableCell className="text-right font-mono tabular-nums">
                {formatPercent(b.empirical_freq * 100)}
              </TableCell>
              <TableCell className="text-right font-mono tabular-nums">
                {formatPercent(b.wilson_low * 100)} &ndash;{" "}
                {formatPercent(b.wilson_high * 100)}
              </TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}
