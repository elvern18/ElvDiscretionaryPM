import { format, formatDistanceToNow, parseISO } from "date-fns";
import { Database } from "lucide-react";

import { PageHeader } from "@/components/layout/PageHeader";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { SNAPSHOT_META } from "@/lib/api";

import { SyncTriggerButton } from "./SyncTriggerButton";

// Settings page (spec §9.2 /settings). This deployment serves a REAL-data STATIC
// snapshot (baked by scripts/export_snapshot.py) with no running backend, so the
// account identity + data freshness are read from the snapshot metadata and the
// manual-sync control is disabled. The full address / signing key never leave the
// backend env; only the masked funder ships here.

// A configured public on-chain address (server env) wins over the masked funder
// from the snapshot when present. Addresses are public identifiers regardless.
function readAddress(name: string): string | null {
  const v = process.env[name];
  return v ? v : null;
}

export default function SettingsPage() {
  const funder = readAddress("POLYMARKET_FUNDER_ADDRESS") ?? SNAPSHOT_META.funder_masked;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Settings"
        description="Account identity and data snapshot provenance."
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <AccountCard funder={funder} />
        <SnapshotCard />
      </div>
    </div>
  );
}

function AccountCard({ funder }: { funder: string | null }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Account</CardTitle>
        <CardDescription>
          Public on-chain funder address. Read-only — no signing key is ever loaded.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="space-y-1">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              Funder (proxy / Safe)
            </span>
            <Badge variant="secondary" className="font-normal">
              public
            </Badge>
          </div>
          {funder ? (
            <p className="break-all font-mono text-sm tabular-nums">{funder}</p>
          ) : (
            <p className="text-sm text-muted-foreground">Not configured</p>
          )}
          <p className="text-xs text-muted-foreground">
            Data-api ?user= — all account data is keyed to this address.
          </p>
        </div>
      </CardContent>
    </Card>
  );
}

function SnapshotCard() {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Data snapshot</CardTitle>
        <CardDescription>
          Read-only static export of the account history. Numbers are produced by
          the verified money-math engine at export time.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex items-start gap-3">
          <Database className="mt-0.5 h-5 w-5 text-muted-foreground" aria-hidden />
          <div className="space-y-1">
            <p className="text-sm font-medium">Static snapshot</p>
            <p className="text-sm text-muted-foreground">
              Generated {formatGeneratedAt(SNAPSHOT_META.generated_at)}
            </p>
          </div>
        </div>
        <Separator />
        <SyncTriggerButton />
      </CardContent>
    </Card>
  );
}

function formatGeneratedAt(iso: string): string {
  try {
    const d = parseISO(iso);
    return `${format(d, "MMM d, yyyy 'at' HH:mm")} · ${formatDistanceToNow(d, {
      addSuffix: true,
    })}`;
  } catch {
    return "unknown";
  }
}
