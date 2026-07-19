import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { isOwnerEmail } from "@/lib/auth/owner";

// isOwnerEmail is the single source of truth for the owner gate, shared by the
// edge middleware and the server-side dashboard layout. These tests pin the
// full matrix so the two enforcement points can't silently drift and, above
// all, so a missing OWNER_EMAIL fails CLOSED in production.

const OWNER = "owner@example.com";

describe("isOwnerEmail", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  describe("when OWNER_EMAIL is set", () => {
    beforeEach(() => {
      vi.stubEnv("OWNER_EMAIL", OWNER);
      // Prove the allowlist wins regardless of environment.
      vi.stubEnv("NODE_ENV", "production");
      vi.stubEnv("VERCEL", "1");
    });

    it("accepts the exact owner email", () => {
      expect(isOwnerEmail(OWNER)).toBe(true);
    });

    it("matches case-insensitively and ignores surrounding whitespace", () => {
      expect(isOwnerEmail("  OWNER@Example.COM  ")).toBe(true);
    });

    it("rejects a different email", () => {
      expect(isOwnerEmail("intruder@example.com")).toBe(false);
    });

    it("rejects a missing or empty email", () => {
      expect(isOwnerEmail(null)).toBe(false);
      expect(isOwnerEmail(undefined)).toBe(false);
      expect(isOwnerEmail("")).toBe(false);
      expect(isOwnerEmail("   ")).toBe(false);
    });
  });

  describe("when OWNER_EMAIL is unset", () => {
    beforeEach(() => {
      vi.stubEnv("OWNER_EMAIL", undefined);
    });

    it("denies every authenticated user in production (NODE_ENV)", () => {
      vi.stubEnv("NODE_ENV", "production");
      vi.stubEnv("VERCEL", undefined);
      expect(isOwnerEmail("anyone@example.com")).toBe(false);
    });

    it("denies every authenticated user on Vercel", () => {
      vi.stubEnv("NODE_ENV", "test");
      vi.stubEnv("VERCEL", "1");
      expect(isOwnerEmail("anyone@example.com")).toBe(false);
    });

    it("allows any authenticated user in local dev", () => {
      vi.stubEnv("NODE_ENV", "development");
      vi.stubEnv("VERCEL", undefined);
      expect(isOwnerEmail("anyone@example.com")).toBe(true);
    });

    it("still denies an unauthenticated request in local dev", () => {
      vi.stubEnv("NODE_ENV", "development");
      vi.stubEnv("VERCEL", undefined);
      expect(isOwnerEmail(null)).toBe(false);
      expect(isOwnerEmail(undefined)).toBe(false);
      expect(isOwnerEmail("")).toBe(false);
    });
  });
});
