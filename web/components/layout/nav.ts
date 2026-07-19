import {
  ArrowLeftRight,
  Gauge,
  LayoutDashboard,
  Settings,
  Tags,
  Target,
  TrendingUp,
  Wallet,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  title: string;
  href: string;
  icon: LucideIcon;
}

// The dashboard sections (spec §9.2). The positions/[conditionId] detail page
// is reached from the Positions table, not the primary nav.
export const navItems: NavItem[] = [
  { title: "Overview", href: "/", icon: LayoutDashboard },
  { title: "Performance", href: "/performance", icon: TrendingUp },
  { title: "Positions", href: "/positions", icon: Wallet },
  { title: "Trades", href: "/trades", icon: ArrowLeftRight },
  { title: "Markets", href: "/markets", icon: Tags },
  { title: "Calibration", href: "/calibration", icon: Target },
  { title: "Risk", href: "/risk", icon: Gauge },
  { title: "Settings", href: "/settings", icon: Settings },
];
