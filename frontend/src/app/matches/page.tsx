import type { Metadata } from "next";
import { Suspense } from "react";

import { MatchCardSkeleton } from "@/components/match-card";
import { Skeleton } from "@/components/ui";

import { MatchesList } from "./matches-list";

export const metadata: Metadata = { title: "Matches" };

function Fallback() {
  return (
    <div className="space-y-6" aria-busy>
      <Skeleton className="h-10 w-48" />
      <Skeleton className="h-10 w-72" />
      <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
        {Array.from({ length: 6 }).map((_, i) => (
          <MatchCardSkeleton key={i} />
        ))}
      </div>
    </div>
  );
}

// The selected tab comes from the URL (?view=results), which is request-time data: read it inside Suspense.
export default function MatchesPage() {
  return (
    <Suspense fallback={<Fallback />}>
      <MatchesList />
    </Suspense>
  );
}
