import { notFound } from "next/navigation";
import { Suspense } from "react";

import { PlayerProfileView, PlayerSkeleton } from "./player-profile";

async function Content({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const playerId = Number(id);
  if (!Number.isInteger(playerId) || playerId <= 0) notFound();
  return <PlayerProfileView id={playerId} />;
}

export default function PlayerPage({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense fallback={<PlayerSkeleton />}>
      <Content params={params} />
    </Suspense>
  );
}
