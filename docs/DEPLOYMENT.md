# Deployment — ElvDiscretionaryPM dashboard

Status: **deploy-ready.** Everything below is done and verified; the only remaining step is a
one-time `vercel login` (a credential only the owner can provide), after which deploy is one command.

## What was built for the public deploy
- **Backend-free frontend.** `web/` no longer needs the FastAPI backend. The verified money-math
  engine is run locally by `scripts/export_snapshot.py`, which bakes a REAL-data snapshot into
  `web/lib/snapshot/*.json`; `web/lib/api.ts` (server-only) reads it. Money-math validated 15/15 exact
  vs `scripts/live_smoke.py`.
- **Data completeness.** All 212 trades titled (0 blanks), 8 real categories, open/closed status
  filter, 13 open positions. Enriched from `/closed-positions` + `/activity` (gamma only serves the
  active markets).
- **UI ("Ink & Brass").** Dark+light theme-aware design system, brass accent, IBM Plex Mono tabular
  figures, restyled KPIs/charts/tables/shell/login. Gates green.
- **Security-hardened** (pre-exposure audit): Next.js upgraded to **14.2.35** (clears
  CVE-2025-29927 middleware auth-bypass); owner gate **fails closed in production**
  (`web/lib/auth/owner.ts`, shared by middleware + `(dashboard)/layout.tsx` server check);
  open-redirect guard in the auth callback. No secrets in `web/` or the snapshot (audited against
  real `.env` values). Read-only guarantee holds.
- Gates: `pnpm typecheck` · `pnpm lint` · `pnpm test` (59) · `pnpm build` (13 routes) — all pass.

## Cloud resources (already provisioned)
- **Supabase** (free): project `elv-discretionary-pm` / ref `hgtttvmwkzhzrjwljooz` (us-east-1),
  `https://hgtttvmwkzhzrjwljooz.supabase.co`. Used for the **login gate only** (data is bundled JSON).
- **Owner login:** `elvern18@gmail.com` (email pre-confirmed, password login verified). Change the
  password anytime in Supabase → Authentication.
- Env values live in `web/.env.local` (gitignored): `NEXT_PUBLIC_SUPABASE_URL`,
  `NEXT_PUBLIC_SUPABASE_ANON_KEY` (browser-safe anon key), `OWNER_EMAIL`.

## Deploy (one-time login, then one command)
```bash
vercel login            # device flow — approve in browser (only the owner can do this)
bash scripts/deploy_web.sh   # creates the project (root web/), injects env, deploys to prod, prints URL
```
`scripts/deploy_web.sh` passes the three env vars via `--build-env`/`--env` (NEXT_PUBLIC_* must exist
at build time; OWNER_EMAIL gates middleware + layout). For a persistent project also add them under
Vercel → Project → Settings → Environment Variables so future git-triggered builds have them.

## Verify after deploy
1. Open the URL → should show the **login** page (not the dashboard).
2. Sign in as `elvern18@gmail.com` → dashboard renders with real data.
3. Confirm a logged-out visitor / a different Supabase account is redirected to `/login` (owner gate).

## Refresh the data later
```bash
uv run --directory backend python scripts/export_snapshot.py   # re-bakes web/lib/snapshot/*.json
bash scripts/deploy_web.sh                                      # redeploy
```
(Optional: a scheduled GitHub Action can run both to keep the snapshot fresh — free.)

## Notes
- Privacy: the site is public-URL but **owner-gated**; real financial data renders only after the
  owner logs in, and is never shipped in a client bundle (`web/lib/api.ts` is `server-only`).
- The working tree is **uncommitted** (repo has no commits yet). Recommend running `/commit` to
  snapshot this work before/after deploy.
