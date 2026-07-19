import { Suspense } from "react";

import { LoginForm } from "@/components/auth/LoginForm";
import { Skeleton } from "@/components/ui/skeleton";

export default function LoginPage() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-6 bg-background p-4">
      <div className="flex items-center gap-2.5">
        <span
          aria-hidden
          className="flex h-8 w-8 items-center justify-center rounded-md border border-brass/30 bg-brass/10"
        >
          <svg
            viewBox="0 0 24 24"
            className="h-5 w-5 text-brass"
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M3 17l5-5 4 3 8-9" />
            <path d="M20 6h-4M20 6v4" />
          </svg>
        </span>
        <span className="font-display text-xl font-semibold tracking-tight">
          ElvDiscretionaryPM
        </span>
      </div>
      <Suspense fallback={<Skeleton className="h-[380px] w-full max-w-sm" />}>
        <LoginForm />
      </Suspense>
    </main>
  );
}
