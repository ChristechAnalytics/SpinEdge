import { SearchX } from "lucide-react";

import { Card, LinkButton } from "@/components/ui";

export default function NotFound() {
  return (
    <Card className="mx-auto max-w-lg p-10 text-center">
      <SearchX className="mx-auto h-8 w-8 text-text-3" aria-hidden />
      <h1 className="mt-3 text-lg font-semibold text-text">We couldn&apos;t find that page</h1>
      <p className="mt-2 text-sm text-text-2">The match or player may no longer be in SpinEdge&apos;s data.</p>
      <div className="mt-5 flex justify-center gap-2">
        <LinkButton href="/" size="sm">
          Go home
        </LinkButton>
        <LinkButton href="/matches" variant="outline" size="sm">
          Browse matches
        </LinkButton>
      </div>
    </Card>
  );
}
