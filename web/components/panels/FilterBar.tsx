"use client";

import * as React from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Search } from "lucide-react";

import { cn } from "@/lib/utils";
import { Input } from "@/components/ui/input";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { DateRangePicker } from "@/components/panels/DateRangePicker";

const PRESETS = ["7d", "30d", "90d", "ytd", "all"] as const;

export interface FilterBarProps {
  showPresets?: boolean;
  showDateRange?: boolean;
  showSide?: boolean;
  showStatus?: boolean;
  showSearch?: boolean;
  className?: string;
}

const ALL = "all";

// Cross-cutting filters written to searchParams (spec §9.2) — server-readable,
// shareable, no client refetch waterfall. Each control patches one param and
// preserves the rest.
export function FilterBar({
  showPresets = true,
  showDateRange = true,
  showSide = false,
  showStatus = false,
  showSearch = false,
  className,
}: FilterBarProps) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const setParams = React.useCallback(
    (patch: Record<string, string | undefined>) => {
      const next = new URLSearchParams(searchParams.toString());
      for (const [key, value] of Object.entries(patch)) {
        if (!value || value === ALL) next.delete(key);
        else next.set(key, value);
      }
      const qs = next.toString();
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [pathname, router, searchParams]
  );

  const preset = searchParams.get("preset") ?? "all";
  const [search, setSearch] = React.useState(searchParams.get("search") ?? "");

  // Debounce free-text search so each keystroke doesn't push history.
  React.useEffect(() => {
    const id = setTimeout(() => {
      if (search !== (searchParams.get("search") ?? "")) {
        setParams({ search: search || undefined });
      }
    }, 300);
    return () => clearTimeout(id);
  }, [search, searchParams, setParams]);

  return (
    <div className={cn("flex flex-wrap items-center gap-2", className)}>
      {showPresets && (
        <ToggleGroup
          type="single"
          variant="outline"
          size="sm"
          value={preset}
          onValueChange={(v) => v && setParams({ preset: v, from: undefined, to: undefined })}
          aria-label="Date range preset"
        >
          {PRESETS.map((p) => (
            <ToggleGroupItem key={p} value={p} className="uppercase">
              {p}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      )}

      {showDateRange && (
        <DateRangePicker
          from={searchParams.get("from") ?? undefined}
          to={searchParams.get("to") ?? undefined}
          onChange={({ from, to }) => setParams({ from, to, preset: undefined })}
        />
      )}

      {showSide && (
        <Select
          value={searchParams.get("side") ?? ALL}
          onValueChange={(v) => setParams({ side: v })}
        >
          <SelectTrigger className="h-9 w-[120px]" aria-label="Side">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>All sides</SelectItem>
            <SelectItem value="BUY">Buy</SelectItem>
            <SelectItem value="SELL">Sell</SelectItem>
          </SelectContent>
        </Select>
      )}

      {showStatus && (
        <Select
          value={searchParams.get("status") ?? ALL}
          onValueChange={(v) => setParams({ status: v })}
        >
          <SelectTrigger className="h-9 w-[130px]" aria-label="Status">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>All status</SelectItem>
            <SelectItem value="open">Open</SelectItem>
            <SelectItem value="closed">Closed</SelectItem>
          </SelectContent>
        </Select>
      )}

      {showSearch && (
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search markets…"
            aria-label="Search markets"
            className="h-9 w-[200px] pl-8"
          />
        </div>
      )}
    </div>
  );
}
