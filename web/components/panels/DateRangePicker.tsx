"use client";

import * as React from "react";
import { CalendarIcon } from "lucide-react";
import { format, parseISO } from "date-fns";
import type { DateRange } from "react-day-picker";

import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Calendar } from "@/components/ui/calendar";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";

export interface DateRangePickerProps {
  /** "YYYY-MM-DD" inclusive bounds. */
  from?: string;
  to?: string;
  /** Emits ISO "YYYY-MM-DD" strings (undefined when cleared). */
  onChange: (range: { from?: string; to?: string }) => void;
  className?: string;
}

function toDate(iso?: string): Date | undefined {
  if (!iso) return undefined;
  try {
    return parseISO(iso);
  } catch {
    return undefined;
  }
}

function label(from?: string, to?: string): string {
  const f = toDate(from);
  const t = toDate(to);
  if (f && t) return `${format(f, "MMM d, yyyy")} – ${format(t, "MMM d, yyyy")}`;
  if (f) return `From ${format(f, "MMM d, yyyy")}`;
  return "All dates";
}

// Controlled date-range control (react-day-picker) in a popover. Presentational:
// emits ISO strings; the FilterBar persists them to searchParams.
export function DateRangePicker({ from, to, onChange, className }: DateRangePickerProps) {
  const selected: DateRange | undefined = React.useMemo(() => {
    const f = toDate(from);
    return f ? { from: f, to: toDate(to) } : undefined;
  }, [from, to]);

  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button
          variant="outline"
          className={cn(
            "h-9 justify-start gap-2 font-normal",
            !from && "text-muted-foreground",
            className
          )}
        >
          <CalendarIcon className="h-4 w-4" />
          {label(from, to)}
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-auto p-0" align="start">
        <Calendar
          mode="range"
          numberOfMonths={2}
          defaultMonth={selected?.from}
          selected={selected}
          onSelect={(range) =>
            onChange({
              from: range?.from ? format(range.from, "yyyy-MM-dd") : undefined,
              to: range?.to ? format(range.to, "yyyy-MM-dd") : undefined,
            })
          }
        />
      </PopoverContent>
    </Popover>
  );
}
