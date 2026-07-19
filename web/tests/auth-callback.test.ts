import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";

// Mock the Supabase server client so the callback exchanges the code without a
// live call. The default resolves success; individual tests can override.
type ExchangeResult = { error: { message: string } | null };
const exchangeCodeForSession = vi.fn(
  async (): Promise<ExchangeResult> => ({ error: null })
);
vi.mock("@/lib/supabase/server", () => ({
  createClient: () => ({ auth: { exchangeCodeForSession } }),
}));

import { GET } from "@/app/(auth)/auth/callback/route";

const ORIGIN = "https://app.example.com";

function callbackRequest(params: Record<string, string>): NextRequest {
  const url = new URL(`${ORIGIN}/auth/callback`);
  for (const [key, value] of Object.entries(params)) {
    url.searchParams.set(key, value);
  }
  return new NextRequest(url);
}

async function redirectLocation(params: Record<string, string>): Promise<string> {
  const response = await GET(callbackRequest(params));
  return response.headers.get("location") ?? "";
}

describe("auth callback open-redirect guard", () => {
  afterEach(() => {
    exchangeCodeForSession.mockClear();
    exchangeCodeForSession.mockResolvedValue({ error: null });
  });

  it("honors a same-origin relative next path", async () => {
    expect(await redirectLocation({ code: "ok", next: "/trades" })).toBe(
      `${ORIGIN}/trades`
    );
  });

  it("defaults to / when next is absent", async () => {
    expect(await redirectLocation({ code: "ok" })).toBe(`${ORIGIN}/`);
  });

  it("rejects a protocol-relative next (//evil.com)", async () => {
    expect(await redirectLocation({ code: "ok", next: "//evil.com" })).toBe(
      `${ORIGIN}/`
    );
  });

  it("rejects an absolute-URL next", async () => {
    expect(
      await redirectLocation({ code: "ok", next: "https://evil.com/steal" })
    ).toBe(`${ORIGIN}/`);
  });

  it("redirects to /login on a failed code exchange", async () => {
    exchangeCodeForSession.mockResolvedValueOnce({
      error: { message: "bad code" },
    });
    expect(await redirectLocation({ code: "bad", next: "/trades" })).toBe(
      `${ORIGIN}/login?error=auth_callback_failed`
    );
  });
});
