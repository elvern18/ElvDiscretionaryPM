// Single source of truth for the owner-authorization rule, shared by BOTH the
// edge middleware and the server-side dashboard layout so the gate can't drift
// between the two enforcement points.
//
// This module intentionally has NO imports (no Supabase client, no next/*) so
// it stays safe to import from the edge middleware runtime and from React
// Server Components alike.

// Treat Vercel deployments and any explicit production build as "production".
function isProduction(): boolean {
  return process.env.NODE_ENV === "production" || Boolean(process.env.VERCEL);
}

/**
 * Returns true when `email` belongs to the configured account owner.
 *
 * - OWNER_EMAIL set   → the email must match it exactly (case-insensitive).
 * - OWNER_EMAIL unset → fail CLOSED in production (deny everyone, since Supabase
 *   signups are open); in local dev, allow any authenticated user.
 *
 * A missing/empty email is never the owner.
 */
export function isOwnerEmail(email: string | null | undefined): boolean {
  const ownerEmail = process.env.OWNER_EMAIL?.trim().toLowerCase();
  const candidate = email?.trim().toLowerCase();

  if (ownerEmail) {
    return Boolean(candidate) && candidate === ownerEmail;
  }

  // No allowlist configured: deny everyone in production, allow any signed-in
  // user only in local dev.
  return !isProduction() && Boolean(candidate);
}
