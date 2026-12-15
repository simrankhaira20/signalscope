import type { GrowthCategory } from "../types";

const BADGE_CLASS: Record<GrowthCategory, string> = {
  insufficient_history: "neutral",
  early_signal: "neutral",
  low_baseline: "warn",
  stable: "neutral",
  rising: "ok",
  sustained_growth: "ok",
  declining: "error",
};

// Every growth category comes with a backend-computed explanation
// (processing/analytics/growth.py) -- this component only chooses a
// color and renders what the API already said, never re-derives the
// judgment itself.
export function GrowthBadge({ category, label }: { category: GrowthCategory; label: string }) {
  return <span className={`badge ${BADGE_CLASS[category]}`}>{label}</span>;
}
