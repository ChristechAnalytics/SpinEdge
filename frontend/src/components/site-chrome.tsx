"use client";

import { Activity, Moon, Sun } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useSyncExternalStore } from "react";

import { cn } from "@/lib/utils";

const NAV = [
  { href: "/", label: "Matches" },
  { href: "/track-record", label: "Track record" },
  { href: "/about", label: "Methodology" },
];

function subscribe(onChange: () => void) {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  return () => observer.disconnect();
}

function ThemeToggle() {
  // The inline script in layout.tsx sets data-theme before paint; read it from the DOM.
  const theme = useSyncExternalStore(
    subscribe,
    () => document.documentElement.getAttribute("data-theme") ?? "dark",
    () => "dark",
  );
  const next = theme === "dark" ? "light" : "dark";
  return (
    <button
      type="button"
      onClick={() => {
        document.documentElement.setAttribute("data-theme", next);
        try {
          localStorage.setItem("theme", next);
        } catch {}
      }}
      className="inline-flex h-9 w-9 cursor-pointer items-center justify-center rounded-md text-text-2 hover:bg-surface-2 hover:text-text"
      aria-label={`Switch to ${next} mode`}
      title={`Switch to ${next} mode`}
    >
      {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
    </button>
  );
}

function NavLinks({ path }: { path: string | null }) {
  return (
    <nav className="flex items-center gap-1 overflow-x-auto text-sm" aria-label="Main">
      {NAV.map((item) => {
        const active =
          path !== null &&
          (item.href === "/" ? path === "/" || path.startsWith("/matches") : path.startsWith(item.href));
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "whitespace-nowrap rounded-md px-3 py-1.5",
              active ? "bg-surface-2 text-text" : "text-text-2 hover:text-text",
            )}
          >
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}

function ActiveNavLinks() {
  // The current URL is request-time data under Cache Components; this runs inside <Suspense>.
  return <NavLinks path={usePathname()} />;
}

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-20 border-b border-border bg-background/85 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-4 px-4">
        <Link href="/" className="flex items-center gap-2 font-semibold text-text">
          <Activity className="h-5 w-5 text-accent" aria-hidden />
          SpinEdge
        </Link>
        <Suspense fallback={<NavLinks path={null} />}>
          <ActiveNavLinks />
        </Suspense>
        <div className="ml-auto">
          <ThemeToggle />
        </div>
      </div>
    </header>
  );
}

export function SiteFooter() {
  return (
    <footer className="mt-12 border-t border-border">
      <div className="mx-auto max-w-6xl space-y-2 px-4 py-6 text-xs text-text-3">
        <p>
          <strong className="text-text-2">Probabilities, not certainties.</strong> SpinEdge estimates win
          chances; no match outcome is ever guaranteed. Analyst views are AI-generated and may be wrong.
          Nothing here is betting advice.
        </p>
        <p>
          <strong className="text-text-2">Gamble responsibly.</strong> Betting involves financial risk. Only
          stake what you can afford to lose. If gambling stops being fun, get help from a support service in
          your country (for example BeGambleAware in the UK or 1-800-GAMBLER in the US). 18+.
        </p>
      </div>
    </footer>
  );
}
