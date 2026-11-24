"use client";

import { Star } from "lucide-react";

import { useToast } from "@/components/toast";
import { displayName } from "@/lib/format";
import { useFanState } from "@/lib/hooks";
import { cn } from "@/lib/utils";

export function FollowButton({
  player,
  size = "md",
  className,
}: {
  player: { id: number; name: string };
  size?: "sm" | "md";
  className?: string;
}) {
  const { fan } = useFanState();
  const toast = useToast();
  const following = fan.isFollowing(player.id);
  const name = displayName(player.name);

  if (size === "sm") {
    return (
      <button
        type="button"
        disabled={!fan.ready}
        onClick={() => {
          const now = fan.toggleFollow(player);
          toast.show({ title: now ? `Following ${name}` : `Unfollowed ${name}` });
        }}
        aria-pressed={following}
        aria-label={following ? `Unfollow ${name}` : `Follow ${name}`}
        title={following ? "Unfollow" : "Follow"}
        className={cn(
          "inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg transition-colors hover:bg-surface-2 disabled:opacity-40",
          className,
        )}
      >
        <Star className={cn("h-4 w-4", following ? "fill-warning text-warning" : "text-text-3")} aria-hidden />
      </button>
    );
  }

  return (
    <button
      type="button"
      disabled={!fan.ready}
      onClick={() => {
        const now = fan.toggleFollow(player);
        toast.show({
          title: now ? `Following ${name}` : `Unfollowed ${name}`,
          body: now ? "Their matches now show up on your home page." : undefined,
        })
      }}
      aria-pressed={following}
      className={cn(
        "inline-flex h-10 cursor-pointer items-center gap-2 rounded-lg px-4 text-sm font-medium transition-colors disabled:opacity-40",
        following ? "border border-border bg-surface-2 text-text hover:bg-surface" : "bg-accent text-accent-fg hover:opacity-90",
        className,
      )}
    >
      <Star className={cn("h-4 w-4", following && "fill-warning text-warning")} aria-hidden />
      {following ? "Following" : "Follow"}
    </button>
  );
}
