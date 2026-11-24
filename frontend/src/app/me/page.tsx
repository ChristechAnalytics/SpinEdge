import type { Metadata } from "next";

import { MyPicksView } from "./my-picks";

export const metadata: Metadata = { title: "My picks" };

export default function MyPicksPage() {
  return <MyPicksView />;
}
