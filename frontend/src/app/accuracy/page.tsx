import type { Metadata } from "next";

import { AccuracyView } from "./accuracy";

export const metadata: Metadata = { title: "Track record" };

export default function AccuracyPage() {
  return <AccuracyView />;
}
