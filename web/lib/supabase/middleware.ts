import { createServerClient, type CookieOptions } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";

import { isOwnerEmail } from "@/lib/auth/owner";

type CookieToSet = { name: string; value: string; options: CookieOptions };

// Paths reachable WITHOUT an authenticated session (single-owner auth).
const PUBLIC_PREFIXES = ["/login", "/auth"];

function isPublicPath(pathname: string): boolean {
  return PUBLIC_PREFIXES.some(
    (p) => pathname === p || pathname.startsWith(`${p}/`)
  );
}

/**
 * Refreshes the Supabase session cookie on every request and gates the
 * (dashboard) routes: unauthenticated users are redirected to /login, and an
 * already-authenticated user hitting /login is sent to the dashboard root.
 *
 * Follows the @supabase/ssr middleware contract — the response object MUST be
 * the one whose cookies the client mutated, so tokens stay in sync.
 */
export async function updateSession(
  request: NextRequest
): Promise<NextResponse> {
  let response = NextResponse.next({ request });

  const supabase = createServerClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!,
    {
      cookies: {
        getAll() {
          return request.cookies.getAll();
        },
        setAll(cookiesToSet: CookieToSet[]) {
          cookiesToSet.forEach(({ name, value }) =>
            request.cookies.set(name, value)
          );
          response = NextResponse.next({ request });
          cookiesToSet.forEach(({ name, value, options }) =>
            response.cookies.set(name, value, options)
          );
        },
      },
    }
  );

  // IMPORTANT: getUser() (not getSession) revalidates the token server-side.
  const {
    data: { user },
  } = await supabase.auth.getUser();

  const { pathname } = request.nextUrl;

  // Single-owner allowlist: only the configured owner email clears the gate, so
  // an open Supabase signup can't grant dashboard access. The rule (including
  // fail-closed-in-production when OWNER_EMAIL is unset) lives in isOwnerEmail so
  // it can't drift from the server-side layout check.
  const owner = user && isOwnerEmail(user.email) ? user : null;

  if (!owner && !isPublicPath(pathname)) {
    const url = request.nextUrl.clone();
    url.pathname = "/login";
    url.searchParams.set("redirectedFrom", pathname);
    return NextResponse.redirect(url);
  }

  if (owner && pathname === "/login") {
    const url = request.nextUrl.clone();
    url.pathname = "/";
    url.search = "";
    return NextResponse.redirect(url);
  }

  return response;
}
