// Numeric sorting for table columns whose values are Decimal-precision STRINGS
// (money/size from the backend). Sorting these lexically would be wrong
// ("100" < "9"), so we parse to Number for ordering only — never for math.

import type { SortingFn } from "@tanstack/react-table";

/** Parse a Decimal-string | number | null into an orderable number; null/NaN sort first (lowest). */
export function toSortableNumber(value: unknown): number {
  if (value === null || value === undefined || value === "") {
    return Number.NEGATIVE_INFINITY;
  }
  const n = typeof value === "number" ? value : Number(value);
  return Number.isFinite(n) ? n : Number.NEGATIVE_INFINITY;
}

/** Ascending comparator over numeric/Decimal-string values. */
export function compareNumeric(a: unknown, b: unknown): number {
  const na = toSortableNumber(a);
  const nb = toSortableNumber(b);
  if (na < nb) return -1;
  if (na > nb) return 1;
  return 0;
}

/** TanStack SortingFn for Decimal-string money/size columns (reusable across row types). */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export const numericSortingFn: SortingFn<any> = (rowA, rowB, columnId) =>
  compareNumeric(rowA.getValue(columnId), rowB.getValue(columnId));
