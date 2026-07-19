#!/usr/bin/env bash
# Deploy the ElvPM dashboard (web/) to Vercel production.
# Prereq: `vercel login` (one-time). Reads env from web/.env.local.
set -uo pipefail
cd "$(dirname "$0")/../web" || exit 1

if ! vercel whoami >/dev/null 2>&1; then
  echo "NOT_AUTHED — run:  vercel login"; exit 2
fi
echo "Vercel account: $(vercel whoami 2>/dev/null)"

# Browser-safe (NEXT_PUBLIC_*) + server-only (OWNER_EMAIL) values.
set -a; . ./.env.local; set +a

# --yes creates+links the project on first run using defaults, no prompts.
# NEXT_PUBLIC_* must be present at build time; OWNER_EMAIL is read by the
# middleware + dashboard-layout gate at build (edge) and runtime.
exec vercel deploy --prod --yes \
  --build-env NEXT_PUBLIC_SUPABASE_URL="$NEXT_PUBLIC_SUPABASE_URL" \
  --build-env NEXT_PUBLIC_SUPABASE_ANON_KEY="$NEXT_PUBLIC_SUPABASE_ANON_KEY" \
  --build-env OWNER_EMAIL="$OWNER_EMAIL" \
  --env NEXT_PUBLIC_SUPABASE_URL="$NEXT_PUBLIC_SUPABASE_URL" \
  --env NEXT_PUBLIC_SUPABASE_ANON_KEY="$NEXT_PUBLIC_SUPABASE_ANON_KEY" \
  --env OWNER_EMAIL="$OWNER_EMAIL"
