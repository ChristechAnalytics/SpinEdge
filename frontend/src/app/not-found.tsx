import Link from "next/link";

import { Card } from "@/components/ui";

export default function NotFound() {
  return (
    <Card className="mx-auto max-w-lg p-8 text-center">
      <h1 className="text-lg font-semibold text-text">Page not found</h1>
      <p className="mt-2 text-sm text-text-2">That match or player doesn&apos;t exist in this dataset.</p>
      <Link href="/" className="mt-4 inline-block text-sm text-accent hover:underline">
        Back to matches
      </Link>
    </Card>
  );
}
