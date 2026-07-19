import { NextResponse, type NextRequest } from "next/server";

import { createClient } from "@/lib/supabase/server";

// Magic-link / PKCE callback: exchanges the `code` for a session cookie, then
// forwards the owner to the dashboard (or the originally requested path).
export async function GET(request: NextRequest) {
  const { searchParams, origin } = request.nextUrl;
  const code = searchParams.get("code");
  // Open-redirect guard: only honor a same-origin RELATIVE path. A value like
  // "//evil.com" or "https://evil.com" is protocol-relative/absolute and would
  // navigate off-site, so fall back to "/".
  const rawNext = searchParams.get("next") ?? "/";
  const next =
    rawNext.startsWith("/") && !rawNext.startsWith("//") ? rawNext : "/";

  if (code) {
    const supabase = createClient();
    const { error } = await supabase.auth.exchangeCodeForSession(code);
    if (!error) {
      return NextResponse.redirect(`${origin}${next}`);
    }
  }

  return NextResponse.redirect(`${origin}/login?error=auth_callback_failed`);
}
