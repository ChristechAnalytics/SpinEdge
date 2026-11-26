import type { Metadata } from "next";

import { MyPicksView } from "./my-picks";

export const metadata: Metadata = { title: "My bets" };

export default function MyPicksPage() {
  return <MyPicksView />;
}
