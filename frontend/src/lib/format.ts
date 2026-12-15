export function formatDate(iso: string | null): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  } catch {
    return "—";
  }
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "—";
  }
}

export function formatMomentum(pct: number | null, status: string): string {
  if (status === "measured" && pct !== null) {
    const sign = pct > 0 ? "+" : "";
    return `${sign}${pct}%`;
  }
  if (status === "new_or_insufficient_history") return "new";
  return "insufficient history";
}

export function entityDisplayName(entityIdOrName: string): string {
  return entityIdOrName.replace(/^(org|model|product|technology|topic|person)-/, "").replace(/-/g, " ");
}

// Mirrors processing/gold/build_gold.py's momentum window exactly (7-day
// current window ending on the entity's own anchor date, 7-day preceding
// window immediately before it) so the UI never implies a date range
// other than the one actually used to compute momentum_pct.
export function momentumPeriodWindow(anchorDate: string | null): { current: string; preceding: string } | null {
  if (!anchorDate) return null;
  const anchor = new Date(`${anchorDate}T00:00:00Z`);
  if (Number.isNaN(anchor.getTime())) return null;
  const addDays = (d: Date, n: number) => new Date(d.getTime() + n * 86400000);
  const currentStart = addDays(anchor, -6);
  const precedingStart = addDays(currentStart, -7);
  const precedingEnd = addDays(currentStart, -1);
  const fmt = (d: Date) => d.toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
  return {
    current: `${fmt(currentStart)}–${fmt(anchor)}`,
    preceding: `${fmt(precedingStart)}–${fmt(precedingEnd)}`,
  };
}
