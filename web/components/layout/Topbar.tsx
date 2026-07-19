"use client";

import * as React from "react";
import Link from "next/link";
import { Menu, Wallet } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { Sidebar } from "@/components/layout/Sidebar";
import { ThemeToggle } from "@/components/layout/ThemeToggle";

export interface TopbarProps {
  /** Masked public funder address (never the full address or any secret). */
  funderMasked?: string;
}

// Persistent chrome: mobile nav Sheet on the left, then the account chip and the
// dark/light toggle on the right. Per-page range/filter controls live in each
// PageHeader (spec §3).
export function Topbar({ funderMasked }: TopbarProps) {
  const [open, setOpen] = React.useState(false);

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b bg-background/80 px-4 backdrop-blur">
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetTrigger asChild>
          <Button
            variant="ghost"
            size="icon"
            className="md:hidden"
            aria-label="Open navigation"
          >
            <Menu className="h-5 w-5" />
          </Button>
        </SheetTrigger>
        <SheetContent side="left" className="w-64 p-0">
          <SheetTitle className="px-5 pt-5 font-display">ElvPM</SheetTitle>
          <Sidebar hideBrand onNavigate={() => setOpen(false)} />
        </SheetContent>
      </Sheet>

      <Link href="/" className="font-display text-base font-semibold md:hidden">
        ElvPM
      </Link>

      <div className="ml-auto flex items-center gap-2">
        {funderMasked && (
          <span
            className="hidden items-center gap-1.5 rounded-md border border-border bg-card px-2.5 py-1 text-xs text-muted-foreground sm:inline-flex"
            title="Public funder (proxy / Safe) address"
          >
            <Wallet className="h-3.5 w-3.5 text-brass" aria-hidden />
            <span className="font-mono tabular-nums">{funderMasked}</span>
          </span>
        )}
        <ThemeToggle />
      </div>
    </header>
  );
}
