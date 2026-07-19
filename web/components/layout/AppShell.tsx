import { Sidebar } from "@/components/layout/Sidebar";
import { Topbar } from "@/components/layout/Topbar";
import { SNAPSHOT_META } from "@/lib/api";

// Persistent dashboard chrome: fixed sidebar on >=md, Topbar (with the mobile
// Sheet nav) above a scrolling main region. Spec §9.4 responsive rules. The
// masked public funder is surfaced in the Topbar account chip.
export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen">
      <aside className="hidden w-60 shrink-0 border-r md:block">
        <div className="sticky top-0 h-screen overflow-y-auto">
          <Sidebar />
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar funderMasked={SNAPSHOT_META.funder_masked} />
        <main className="flex-1 px-4 py-6 md:px-8">{children}</main>
      </div>
    </div>
  );
}
