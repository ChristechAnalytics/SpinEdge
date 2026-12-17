"use client";

import { Activity, CalendarDays, Home, Moon, Sun, Target, Trophy, Users, WifiOff } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useSyncExternalStore } from "react";

import { useHealth, useScoredPicks } from "@/lib/hooks";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/", label: "Home", icon: Home },
  { href: "/matches", label: "Matches", icon: CalendarDays },
  { href: "/players", label: "Players", icon: Users },
  { href: "/me", label: "My bets", icon: Trophy },
  { href: "/accuracy", label: "Record", icon: Target },
];

function isActive(href: string, path: string | null) {
  if (path === null) return false;
  return href === "/" ? path === "/" : path.startsWith(href);
}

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
      className="inline-flex h-9 w-9 cursor-pointer items-center justify-center rounded-lg text-text-2 hover:bg-surface-2 hover:text-text"
      aria-label={`Switch to ${next} mode`}
      title={`Switch to ${next} mode`}
    >
      {theme === "dark" ? <Sun className="h-4 w-4" aria-hidden /> : <Moon className="h-4 w-4" aria-hidden />}
    </button>
  );
}

function PendingBadge({ className }: { className?: string }) {
  const { card, ready } = useScoredPicks();
  if (!ready || card.pending === 0) return null;
  return (
    <span
      className={cn("tabular rounded-full bg-accent px-1.5 text-[10px] font-semibold leading-4 text-accent-fg", className)}
      aria-label={`${card.pending} tracked bets waiting for a result`}
    >
      {card.pending}
    </span>
  );
}

function DesktopNav({ path }: { path: string | null }) {
  return (
    <nav className="hidden items-center gap-1 text-sm md:flex" aria-label="Main">
      {NAV.map((item) => {
        const active = isActive(item.href, path);
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5",
              active ? "bg-surface-2 font-medium text-text" : "text-text-2 hover:text-text",
            )}
          >
            {item.label}
            {item.href === "/me" && <PendingBadge />}
          </Link>
        );
      })}
    </nav>
  );
}

function MobileNav({ path }: { path: string | null }) {
  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-30 border-t border-border bg-background/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden"
    >
      <ul className="mx-auto grid max-w-md grid-cols-5">
        {NAV.map((item) => {
          const active = isActive(item.href, path);
          const Icon = item.icon;
          return (
            <li key={item.href}>
              <Link
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "relative flex flex-col items-center gap-0.5 py-2 text-[11px]",
                  active ? "font-medium text-accent" : "text-text-3",
                )}
              >
                <Icon className="h-5 w-5" aria-hidden />
                {item.label}
                {item.href === "/me" && <PendingBadge className="absolute right-[22%] top-1" />}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

function ActiveNav() {
  // The current URL is request-time data under Cache Components; this runs inside <Suspense>.
  const path = usePathname();
  return (
    <>
      <DesktopNav path={path} />
      <MobileNav path={path} />
    </>
  );
}

function DatasetChip() {
  const { data } = useHealth();
  if (!data) return null;
  const label = data.dataset.toLowerCase();
  const synthetic = label.includes("demo") || label.includes("synthetic");
  return (
    <span
      className={cn(
        "hidden items-center gap-1.5 rounded-full px-2.5 py-1 text-xs sm:inline-flex",
        synthetic ? "bg-warning/15 text-text" : "bg-surface-2 text-text-2",
      )}
      title={data.dataset}
    >
      <span
        className={cn("h-1.5 w-1.5 rounded-full", data.live ? "animate-pulse bg-good" : synthetic ? "bg-warning" : "bg-text-3")}
        aria-hidden
      />
      {data.live ? "WTT men's singles · live" : synthetic ? "Demo data · not WTT" : data.dataset}
    </span>
  );
}

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-30 border-b border-border bg-background/90 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-4 px-4">
        <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight text-text">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-accent text-accent-fg">
            <Activity className="h-4 w-4" aria-hidden />
          </span>
          SpinEdge
        </Link>
        <Suspense fallback={<DesktopNav path={null} />}>
          <ActiveNav />
        </Suspense>
        <div className="ml-auto flex items-center gap-2">
          <DatasetChip />
          <ThemeToggle />
        </div>
      </div>
      <OfflineBanner />
    </header>
  );
}

function OfflineBanner() {
  const { error, refetch, isFetching } = useHealth();
  if (!error) return null;
  return (
    <div role="alert" className="border-t border-border bg-surface-2">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 text-sm">
        <WifiOff className="h-4 w-4 text-text-3" aria-hidden />
        <span className="text-text">Match data is unavailable right now.</span>
        <span className="hidden text-text-3 sm:inline">Running SpinEdge yourself? Start the backend with `spinedge serve`.</span>
        <button
          type="button"
          onClick={() => refetch()}
          disabled={isFetching}
          className="ml-auto cursor-pointer font-medium text-accent hover:underline disabled:opacity-50"
        >
          {isFetching ? "Retrying…" : "Retry"}
        </button>
      </div>
    </div>
  );
}

export function SiteFooter() {
  return (
    <footer className="mt-16 border-t border-border pb-20 md:pb-0">
      <div className="mx-auto grid max-w-6xl gap-6 px-4 py-8 text-sm sm:grid-cols-[1fr_auto]">
        <div className="space-y-2 text-text-3">
          <p>
            <strong className="font-medium text-text-2">Probabilities, not certainties.</strong> SpinEdge estimates chances
            and flags prices that look too generous. Any single bet can lose, and value only shows over many bets. AI analyses
            can be wrong. Nothing here is financial or betting advice.
          </p>
          <p>
            <strong className="font-medium text-text-2">Gamble responsibly. 18+.</strong> Only stake what you can afford to
            lose, set limits, and never chase losses. If gambling stops being fun, get free, confidential help: BeGambleAware
            (UK), 1-800-GAMBLER (US), or a support service in your country.
          </p>
          <p>Tracked bets and followed players are saved on this device only. No account needed.</p>
        </div>
        <nav aria-label="Footer" className="flex gap-4 text-text-2 sm:flex-col sm:gap-1.5 sm:text-right">
          <Link href="/about" className="hover:text-text">
            How it works
          </Link>
          <Link href="/accuracy" className="hover:text-text">
            Track record
          </Link>
          <Link href="/me#settings" className="hover:text-text">
            Settings
          </Link>
        </nav>
      </div>
    </footer>
  );
}
