import type { PriorityLevel, RiskLevel } from "../types/api";

export function riskBadgeClass(level: RiskLevel | string | null | undefined): string {
  switch (level) {
    case "LOW":
      return "badge badge-green";
    case "MEDIUM":
      return "badge badge-amber";
    case "HIGH":
      return "badge badge-red";
    default:
      return "badge badge-grey";
  }
}

export function priorityBadgeClass(
  level: PriorityLevel | string | null | undefined
): string {
  switch (level) {
    case "LOW":
      return "badge badge-blue";
    case "MEDIUM":
      return "badge badge-amber";
    case "HIGH":
      return "badge badge-red";
    default:
      return "badge badge-grey";
  }
}

export function formatNullableNumber(
  value: number | null | undefined,
  unit = "",
  digits = 1
): string {
  if (value === null || value === undefined) {
    return "Unavailable (null)";
  }
  return `${value.toFixed(digits)}${unit}`;
}

export function formatTimestamp(ts: string | null | undefined): string {
  if (!ts) return "Never";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts;
  return d.toLocaleString();
}
