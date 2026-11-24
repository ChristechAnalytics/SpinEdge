/** Display helpers. Only used in Client Components after data loads, so locale/time zone are the viewer's. */

export function pct(p: number | null | undefined, digits = 1): string {
  if (p === null || p === undefined || Number.isNaN(p)) return "–";
  return `${(p * 100).toFixed(digits)}%`;
}

/** Probability points, signed: 0.042 -> "+4.2". */
export function pts(p: number | null | undefined, digits = 1): string {
  if (p === null || p === undefined || Number.isNaN(p)) return "–";
  const v = p * 100;
  return `${v > 0 ? "+" : ""}${v.toFixed(digits)}`;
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
    day: "numeric",
    month: "short",
    year: "numeric",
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

export const EDGE_HIGHLIGHT = 0.03;
