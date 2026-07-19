import { describe, expect, it } from "vitest";

import {
  MIN_BIN_N,
  toCalibrationPoints,
  wilsonInterval,
} from "@/components/charts/calibration-utils";
import type { CalibrationBin } from "@/lib/types";

describe("wilsonInterval", () => {
  it("matches the known 95% interval for 50/100", () => {
    const { low, high } = wilsonInterval(50, 100);
    expect(low).toBeCloseTo(0.4038, 3);
    expect(high).toBeCloseTo(0.5962, 3);
  });

  it("stays within [0,1] and brackets the point estimate at small n", () => {
    const { low, high } = wilsonInterval(2, 10); // p = 0.2
    expect(low).toBeGreaterThanOrEqual(0);
    expect(high).toBeLessThanOrEqual(1);
    expect(low).toBeLessThan(0.2);
    expect(high).toBeGreaterThan(0.2);
  });

  it("returns a degenerate interval for n=0", () => {
    expect(wilsonInterval(0, 0)).toEqual({ low: 0, high: 0 });
  });
});

const bin = (
  mean_pred: number,
  empirical_freq: number,
  n: number,
  wilson_low: number,
  wilson_high: number
): CalibrationBin => ({
  p_lower: mean_pred - 0.05,
  p_upper: mean_pred + 0.05,
  mean_pred,
  empirical_freq,
  n,
  wilson_low,
  wilson_high,
});

describe("toCalibrationPoints", () => {
  it("maps bins to points with asymmetric CI offsets", () => {
    const [p] = toCalibrationPoints([bin(0.3, 0.25, 40, 0.18, 0.34)]);
    expect(p.x).toBe(0.3);
    expect(p.y).toBe(0.25);
    expect(p.errorY[0]).toBeCloseTo(0.07, 5); // y - wilson_low
    expect(p.errorY[1]).toBeCloseTo(0.09, 5); // wilson_high - y
    expect(p.lowSample).toBe(false);
  });

  it("drops empty (n=0) bins and flags low-sample bins", () => {
    const pts = toCalibrationPoints([
      bin(0.5, 0.5, 0, 0, 0),
      bin(0.7, 0.6, MIN_BIN_N - 1, 0.4, 0.8),
    ]);
    expect(pts).toHaveLength(1);
    expect(pts[0].lowSample).toBe(true);
  });

  it("clamps a negative CI offset to 0", () => {
    const [p] = toCalibrationPoints([bin(0.2, 0.1, 30, 0.15, 0.25)]);
    expect(p.errorY[0]).toBe(0); // max(0, 0.1 - 0.15)
    expect(p.errorY[1]).toBeCloseTo(0.15, 5);
  });
});
