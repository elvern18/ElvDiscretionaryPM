"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/utils";
import { navItems } from "@/components/layout/nav";

function isActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}

// Brass-on-surface brand mark: a small ascending equity-tick glyph replacing the
// retired gradient swatch (spec §1).
function BrandMark() {
  return (
    <span
      aria-hidden
      className="flex h-7 w-7 items-center justify-center rounded-md border border-brass/30 bg-brass/10"
    >
      <svg
        viewBox="0 0 24 24"
        className="h-4 w-4 text-brass"
        fill="none"
        stroke="currentColor"
        strokeWidth={2}
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M3 17l5-5 4 3 8-9" />
        <path d="M20 6h-4M20 6v4" />
      </svg>
    </span>
  );
}

export interface SidebarProps {
  /** Hide brand header (mobile Sheet provides its own). */
  hideBrand?: boolean;
  onNavigate?: () => void;
}

export function Sidebar({ hideBrand = false, onNavigate }: SidebarProps) {
  const pathname = usePathname();

  return (
    <nav
      aria-label="Primary"
      className="flex h-full flex-col gap-1 p-3"
    >
      {!hideBrand && (
        <Link
          href="/"
          onClick={onNavigate}
          className="mb-4 flex items-center gap-2.5 px-2 py-1"
        >
          <BrandMark />
          <span className="font-display text-lg font-semibold tracking-tight">
            ElvPM
          </span>
        </Link>
      )}
      {navItems.map(({ title, href, icon: Icon }) => {
        const active = isActive(pathname, href);
        return (
          <Link
            key={href}
            href={href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={cn(
              "relative flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors",
              active
                ? "bg-brass/10 text-brass before:absolute before:left-0 before:top-1/2 before:h-5 before:w-0.5 before:-translate-y-1/2 before:rounded-full before:bg-brass"
                : "text-muted-foreground hover:bg-secondary/60 hover:text-foreground"
            )}
          >
            <Icon className="h-4 w-4 shrink-0" aria-hidden />
            <span>{title}</span>
          </Link>
        );
      })}
    </nav>
  );
}
