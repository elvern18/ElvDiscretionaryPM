"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { toast } from "sonner";
import { Loader2 } from "lucide-react";

import { createClient } from "@/lib/supabase/client";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  // Open-redirect guard: only honor a same-origin RELATIVE path. A value like
  // "//evil.com" or "https://evil.com" is protocol-relative/absolute and would
  // navigate off-site, so fall back to "/".
  const raw = searchParams.get("redirectedFrom") ?? "/";
  const dest = raw.startsWith("/") && !raw.startsWith("//") ? raw : "/";

  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [pending, setPending] = React.useState<"password" | "magic" | null>(
    null
  );

  const supabase = React.useMemo(() => createClient(), []);

  async function signInWithPassword(e: React.FormEvent) {
    e.preventDefault();
    setPending("password");
    const { error } = await supabase.auth.signInWithPassword({
      email,
      password,
    });
    setPending(null);
    if (error) {
      toast.error("Sign-in failed", { description: error.message });
      return;
    }
    router.replace(dest);
    router.refresh();
  }

  async function signInWithMagicLink() {
    if (!email) {
      toast.error("Enter your email first");
      return;
    }
    setPending("magic");
    const { error } = await supabase.auth.signInWithOtp({
      email,
      options: {
        emailRedirectTo: `${window.location.origin}/auth/callback?next=${encodeURIComponent(
          dest
        )}`,
      },
    });
    setPending(null);
    if (error) {
      toast.error("Could not send link", { description: error.message });
      return;
    }
    toast.success("Check your email", {
      description: "A sign-in link is on its way.",
    });
  }

  const busy = pending !== null;

  return (
    <Card className="w-full max-w-sm border-border/80 shadow-2xl">
      <CardHeader>
        <CardTitle className="font-display text-2xl tracking-tight">Sign in</CardTitle>
        <CardDescription>
          Owner access to the ElvDiscretionaryPM dashboard.
        </CardDescription>
      </CardHeader>
      <form onSubmit={signInWithPassword}>
        <CardContent className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={busy}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="password">Password</Label>
            <Input
              id="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={busy}
            />
          </div>
        </CardContent>
        <CardFooter className="flex flex-col gap-3">
          <Button type="submit" variant="brass" className="w-full" disabled={busy}>
            {pending === "password" && (
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            )}
            Sign in
          </Button>
          <Button
            type="button"
            variant="outline"
            className="w-full"
            onClick={signInWithMagicLink}
            disabled={busy}
          >
            {pending === "magic" && (
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            )}
            Email me a magic link
          </Button>
        </CardFooter>
      </form>
    </Card>
  );
}
