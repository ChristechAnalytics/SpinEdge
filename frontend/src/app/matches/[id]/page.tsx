import { notFound } from "next/navigation";
import { Suspense } from "react";

import { MatchDetailView, MatchSkeleton } from "./match-detail";

// Params are request-time data under Cache Components, so read them inside Suspense.
async function Content({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const matchId = Number(id);
  if (!Number.isInteger(matchId) || matchId <= 0) notFound();
  return <MatchDetailView id={matchId} />;
}

export default function MatchPage({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense fallback={<MatchSkeleton />}>
      <Content params={params} />
    </Suspense>
  );
}
