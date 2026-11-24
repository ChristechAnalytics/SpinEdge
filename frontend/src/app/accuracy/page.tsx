import type { Metadata } from "next";

import { AccuracyView } from "./accuracy";

export const metadata: Metadata = { title: "Accuracy" };

export default function AccuracyPage() {
  return <AccuracyView />;
}
