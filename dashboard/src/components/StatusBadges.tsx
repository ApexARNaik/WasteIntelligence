import type { PriorityLevel, RiskLevel } from "../types/api";
import { priorityBadgeClass, riskBadgeClass } from "../utils/format";

export function RiskBadge({ level }: { level: RiskLevel | string | null | undefined }) {
  return <span className={riskBadgeClass(level)}>{level ?? "UNKNOWN"}</span>;
}

export function PriorityBadge({
  level,
  score,
}: {
  level: PriorityLevel | string | null | undefined;
  score?: number | null;
}) {
  const label =
    score !== null && score !== undefined
      ? `${level ?? "UNAVAILABLE"} (${score.toFixed(1)})`
      : level ?? "UNAVAILABLE";
  return <span className={priorityBadgeClass(level)}>{label}</span>;
}
