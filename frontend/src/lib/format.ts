/** Display helpers. Used in Client Components after data loads, so locale/time zone are the viewer's. */

export function pct(p: number | null | undefined, digits = 0): string {
  if (p === null || p === undefined || Number.isNaN(p)) return "–";
  return `${(p * 100).toFixed(digits)}%`;
}

export function num(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  return v.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** The API sends naive UTC timestamps; mark them as UTC before formatting. */
export function asDate(iso: string): Date {
  return new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);
}

export function dateTime(iso: string): string {
  return asDate(iso).toLocaleString(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function dateOnly(iso: string): string {
  return asDate(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function timeOnly(iso: string): string {
  return asDate(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

function startOfDay(d: Date): number {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
}

/** "Today", "Tomorrow", "Yesterday" or "Tue 25 Nov", relative to the dataset's clock. */
export function dayLabel(iso: string, nowIso: string): string {
  const d = asDate(iso);
  const days = Math.round((startOfDay(d) - startOfDay(asDate(nowIso))) / 86_400_000);
  if (days === 0) return "Today";
  if (days === 1) return "Tomorrow";
  if (days === -1) return "Yesterday";
  return d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
}

/** "in 45 min", "in 3 h", "in 2 days" (or "started" when in the past). */
export function startsIn(iso: string, nowIso: string): string {
  const mins = Math.round((asDate(iso).getTime() - asDate(nowIso).getTime()) / 60_000);
  if (mins <= 0) return "started";
  if (mins < 60) return `in ${mins} min`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `in ${hours} h`;
  const days = Math.round(hours / 24);
  return `in ${days} day${days === 1 ? "" : "s"}`;
}

/** First letters of the first two name parts: "Polasek, Radovan" -> "PR". */
export function initials(name: string): string {
  const parts = name.replace(/[,.]/g, " ").split(/\s+/).filter(Boolean);
  return (parts[0]?.[0] ?? "?").toUpperCase() + (parts[1]?.[0] ?? "").toUpperCase();
}

/** "Polasek, Radovan" -> "Radovan Polasek" for friendlier display; other names unchanged. */
export function displayName(name: string): string {
  const m = name.match(/^([^,]+),\s*(.+)$/);
  return m ? `${m[2]} ${m[1]}` : name;
}

/** Short name for tight spaces: "Radovan Polasek" -> "R. Polasek". */
export function shortName(name: string): string {
  const full = displayName(name).trim().split(/\s+/);
  if (full.length < 2) return full[0] ?? name;
  return `${full[0][0]}. ${full.slice(1).join(" ")}`;
}

/** Decimal odds: 2.1 -> "2.10". */
export function odds(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  return v.toFixed(2);
}

/** Probability points, signed: 0.042 -> "+4.2 pts". */
export function pts(p: number | null | undefined, digits = 1): string {
  if (p === null || p === undefined || Number.isNaN(p)) return "–";
  const v = p * 100;
  return `${v > 0 ? "+" : ""}${v.toFixed(digits)} pts`;
}

/** Signed percentage: 0.081 -> "+8.1%". */
export function signedPct(p: number | null | undefined, digits = 1): string {
  if (p === null || p === undefined || Number.isNaN(p)) return "–";
  const v = p * 100;
  return `${v > 0 ? "+" : ""}${v.toFixed(digits)}%`;
}

/** Profit in units: 1.25 -> "+1.25u". */
export function units(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  return `${v > 0 ? "+" : ""}${v.toFixed(2)}u`;
}
