import type { PriorityLevel, RiskLevel } from "../types/api";
import {
  formatPriorityLabel,
  formatRiskLabel,
  priorityBadgeClass,
  riskBadgeClass,
} from "../utils/format";

export function RiskBadge({ level }: { level: RiskLevel | string | null | undefined }) {
  return <span className={riskBadgeClass(level)}>{formatRiskLabel(level)}</span>;
}

export function PriorityBadge({
  level,
  score,
}: {
  level: PriorityLevel | string | null | undefined;
  score?: number | null;
}) {
  const baseLabel = formatPriorityLabel(level);
  const label =
    score !== null && score !== undefined
      ? `${baseLabel} (${score.toFixed(0)})`
      : baseLabel;
  return <span className={priorityBadgeClass(level)}>{label}</span>;
}
