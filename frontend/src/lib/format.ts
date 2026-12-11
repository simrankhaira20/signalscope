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
