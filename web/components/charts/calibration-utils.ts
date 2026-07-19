// Pure helpers for the calibration / reliability plot (spec §5.8). Backend
// supplies per-bin Wilson CI bounds; `wilsonInterval` is provided so callers
// can recompute bands client-side when needed and is the natural unit-test seam.

import type { CalibrationBin } from "@/lib/types";

/** §5 display gate: calibration bins with n<10 are shown muted (low confidence). */
export const MIN_BIN_N = 10;

export interface CalibrationPoint {
  /** Mean predicted probability (entry price of the side taken). */
  x: number;
  /** Empirical realized frequency. */
  y: number;
  /** Asymmetric y-error offsets [below, above] for a Recharts <ErrorBar>. */
  errorY: [number, number];
  ciLow: number;
  ciHigh: number;
  n: number;
  /** n < MIN_BIN_N — render in a muted color, not the headline accent. */
  lowSample: boolean;
}

/**
 * Wilson score interval for a binomial proportion. Far better than the normal
 * approximation at the small samples / extreme probabilities common here.
 */
export function wilsonInterval(
  successes: number,
  n: number,
  z = 1.96
): { low: number; high: number } {
  if (n <= 0) return { low: 0, high: 0 };
  const p = successes / n;
  const z2 = z * z;
  const denom = 1 + z2 / n;
  const center = p + z2 / (2 * n);
  const margin = z * Math.sqrt((p * (1 - p) + z2 / (4 * n)) / n);
  return { low: (center - margin) / denom, high: (center + margin) / denom };
}

/** Map backend calibration bins to plottable points with CI error offsets. */
export function toCalibrationPoints(bins: CalibrationBin[]): CalibrationPoint[] {
  return bins
    .filter((b) => b.n > 0)
    .map((b) => ({
      x: b.mean_pred,
      y: b.empirical_freq,
      errorY: [
        Math.max(0, b.empirical_freq - b.wilson_low),
        Math.max(0, b.wilson_high - b.empirical_freq),
      ],
      ciLow: b.wilson_low,
      ciHigh: b.wilson_high,
      n: b.n,
      lowSample: b.n < MIN_BIN_N,
    }));
}

/** The perfect-calibration diagonal (predicted == realized). */
export const DIAGONAL = [
  { x: 0, y: 0 },
  { x: 1, y: 1 },
] as const;
