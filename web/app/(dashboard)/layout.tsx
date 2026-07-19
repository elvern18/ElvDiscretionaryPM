import { redirect } from "next/navigation";

import { AppShell } from "@/components/layout/AppShell";
import { isOwnerEmail } from "@/lib/auth/owner";
import { createClient } from "@/lib/supabase/server";

// Defense-in-depth: even if the edge middleware is bypassed (e.g. via
// CVE-2025-29927), this server component re-verifies the owner server-side
// before any dashboard data is rendered. Rendering this async check also opts
// the dashboard out of static generation, so the gate always runs per request.
export default async function DashboardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const supabase = createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();

  if (!user || !isOwnerEmail(user.email)) {
    redirect("/login");
  }

  return <AppShell>{children}</AppShell>;
}
