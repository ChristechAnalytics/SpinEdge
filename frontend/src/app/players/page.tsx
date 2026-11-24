import type { Metadata } from "next";

import { PlayersList } from "./players-list";

export const metadata: Metadata = { title: "Players" };

export default function PlayersPage() {
  return <PlayersList />;
}
