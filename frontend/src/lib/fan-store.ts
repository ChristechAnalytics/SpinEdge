"use client";

/**
 * The fan's own data (picks, followed players, preferences), saved in this
 * browser's localStorage. No account, nothing sent to a server except an
 * anonymous "someone picked match X" so live results get fetched first.
 *
 * Picks and follows are namespaced by dataset id, so picks made on synthetic
 * data never mix with picks on live data.
 */
import { useCallback, useSyncExternalStore } from "react";

export type Side = "A" | "B";

export type Pick = {
  matchId: number;
  side: Side;
  pickedAt: string;
  /** SpinEdge's probability for player A when the pick was made. */
  probA: number | null;
  source: "model" | "rating" | null;
  /** Best price for the picked player when the bet was tracked (null = no odds). */
  odds?: number | null;
  /** Margin-free market probability for player A when tracked. */
  marketA?: number | null;
  playerA: string;
  playerB: string;
  startTime: string;
  competition: string;
};

export type FollowedPlayer = { id: number; name: string; since: string };

export type Prefs = {
  /** Show SpinEdge's prediction before you pick (on by default; off hides it until you pick). */
  showBeforePick: boolean;
  /** The welcome guide was dismissed. */
  welcomeDismissed: boolean;
};

type DatasetData = { picks: Record<string, Pick>; following: Record<string, FollowedPlayer> };

type FanData = { version: 1; datasets: Record<string, DatasetData>; prefs: Prefs };

const KEY = "spinedge.fan.v1";
const EMPTY_DATASET: DatasetData = { picks: {}, following: {} };
const DEFAULT_PREFS: Prefs = { showBeforePick: true, welcomeDismissed: false };
const EMPTY: FanData = { version: 1, datasets: {}, prefs: DEFAULT_PREFS };

let cache: FanData | null = null;
const listeners = new Set<() => void>();

function read(): FanData {
  if (cache) return cache;
  try {
    const raw = localStorage.getItem(KEY);
    const parsed = raw ? (JSON.parse(raw) as FanData) : EMPTY;
    cache = parsed.version === 1 ? { ...EMPTY, ...parsed, prefs: { ...DEFAULT_PREFS, ...parsed.prefs } } : EMPTY;
  } catch {
    cache = EMPTY;
  }
  return cache;
}

function write(next: FanData) {
  cache = next;
  try {
    localStorage.setItem(KEY, JSON.stringify(next));
  } catch {
    // Storage full or blocked (private mode): keep working in memory for this visit.
  }
  listeners.forEach((l) => l());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  const onStorage = (e: StorageEvent) => {
    if (e.key === KEY) {
      cache = null;
      listener();
    }
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

function update(fn: (d: FanData) => FanData) {
  write(fn(read()));
}

function updateDataset(datasetId: string, fn: (d: DatasetData) => DatasetData) {
  update((d) => ({ ...d, datasets: { ...d.datasets, [datasetId]: fn(d.datasets[datasetId] ?? EMPTY_DATASET) } }));
}

/** null on the server and during hydration; the stored data once in the browser. */
function useFanData(): FanData | null {
  return useSyncExternalStore(subscribe, read, () => null);
}

export type Fan = {
  /** False until the browser's saved data has been read. */
  ready: boolean;
  picks: Pick[];
  pickFor: (matchId: number) => Pick | undefined;
  makePick: (pick: Omit<Pick, "pickedAt">) => void;
  removePick: (matchId: number) => void;
  following: FollowedPlayer[];
  isFollowing: (playerId: number) => boolean;
  toggleFollow: (player: { id: number; name: string }) => boolean;
  prefs: Prefs;
  setPref: <K extends keyof Prefs>(key: K, value: Prefs[K]) => void;
  resetAll: () => void;
};

export function useFan(datasetId: string | undefined): Fan {
  const data = useFanData();
  const ds = (datasetId && data?.datasets[datasetId]) || EMPTY_DATASET;
  const id = datasetId ?? "";

  const makePick = useCallback(
    (pick: Omit<Pick, "pickedAt">) =>
      updateDataset(id, (d) => ({
        ...d,
        picks: { ...d.picks, [pick.matchId]: { ...pick, pickedAt: new Date().toISOString() } },
      })),
    [id],
  );
  const removePick = useCallback(
    (matchId: number) =>
      updateDataset(id, (d) => {
        const picks = { ...d.picks };
        delete picks[matchId];
        return { ...d, picks };
      }),
    [id],
  );
  const toggleFollow = useCallback(
    (player: { id: number; name: string }) => {
      const now = !(read().datasets[id]?.following[player.id] !== undefined);
      updateDataset(id, (d) => {
        const following = { ...d.following };
        if (now) following[player.id] = { id: player.id, name: player.name, since: new Date().toISOString() };
        else delete following[player.id];
        return { ...d, following };
      });
      return now;
    },
    [id],
  );
  const setPref = useCallback(
    <K extends keyof Prefs>(key: K, value: Prefs[K]) => update((d) => ({ ...d, prefs: { ...d.prefs, [key]: value } })),
    [],
  );
  const resetAll = useCallback(() => updateDataset(id, () => EMPTY_DATASET), [id]);

  return {
    ready: data !== null && datasetId !== undefined,
    picks: Object.values(ds.picks).sort((a, b) => b.startTime.localeCompare(a.startTime)),
    pickFor: (matchId) => ds.picks[matchId],
    makePick,
    removePick,
    following: Object.values(ds.following).sort((a, b) => a.name.localeCompare(b.name)),
    isFollowing: (playerId) => ds.following[playerId] !== undefined,
    toggleFollow,
    prefs: data?.prefs ?? DEFAULT_PREFS,
    setPref,
    resetAll,
  };
}
