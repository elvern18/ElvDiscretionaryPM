-- ElvDiscretionaryPM — seed.sql
-- Seeds the SINGLE owner row in app_settings so `supabase db reset` yields a usable
-- single-owner setup. Holds only PUBLIC identifiers — NO secrets/keys are ever seeded.
--
-- REPLACE the placeholders below before first real sync:
--   owner_id       -> the operator's Supabase auth.users id (the JWT auth.uid()).
--                     Until set, the `authenticated` RLS SELECT policies return zero rows.
--   funder_address -> POLYMARKET_FUNDER_ADDRESS (proxy/Safe wallet, data-api ?user=), lowercase.
--   signer_address -> POLYMARKET_WALLET_ADDRESS (signer EOA / POLY_ADDRESS), lowercase.
-- These are PUBLIC on-chain identifiers; the private key / CLOB secret are NEVER stored.

insert into app_settings (id, owner_id, funder_address, signer_address)
values (
  true,
  '00000000-0000-0000-0000-000000000000',        -- REPLACE: Supabase auth user id
  '0x0000000000000000000000000000000000000000',  -- REPLACE: POLYMARKET_FUNDER_ADDRESS (lowercase)
  '0x0000000000000000000000000000000000000000'   -- REPLACE: POLYMARKET_WALLET_ADDRESS (lowercase)
)
on conflict (id) do update set
  owner_id       = excluded.owner_id,
  funder_address = excluded.funder_address,
  signer_address = excluded.signer_address;
