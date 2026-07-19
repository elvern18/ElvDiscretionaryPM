"""Persistence layer (Supabase service-role) for ElvDiscretionaryPM.

Service-role writes BYPASS RLS, so every read/write in `repository` filters
`owner_id` explicitly rather than relying on the owner-scoped SELECT policies.
Secrets (service-role key) are read from config only at client construction and
never stored on any row.
"""

from __future__ import annotations

from elvpm_backend.db.repository import Repository, build_repository, get_supabase

__all__ = ["Repository", "build_repository", "get_supabase"]
