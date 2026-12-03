import type { PriorityLevel, RiskLevel, TruckState } from "../types/api";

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

export function formatRiskLabel(level: RiskLevel | string | null | undefined): string {
  switch (level) {
    case "LOW":
      return "Low";
    case "MEDIUM":
      return "Medium";
    case "HIGH":
      return "High";
    default:
      return "Unknown";
  }
}

export function formatPriorityLabel(
  level: PriorityLevel | string | null | undefined
): string {
  switch (level) {
    case "LOW":
      return "Low";
    case "MEDIUM":
      return "Medium";
    case "HIGH":
      return "High";
    default:
      return "Not available";
  }
}

export function formatTruckState(state: TruckState | string | null | undefined): string {
  switch (state) {
    case "IDLE":
      return "Available";
    case "DISPATCHED":
      return "Dispatched";
    case "EN_ROUTE":
      return "On the way";
    case "COLLECTING":
      return "Collecting";
    case "AWAITING_MANUAL_COLLECTION":
      return "Awaiting collection";
    case "RETURNING":
      return "Returning to depot";
    case "UNLOADING":
      return "Unloading";
    default:
      return state ?? "Unknown";
  }
}

export function formatCollectionStatus(status: string | null | undefined): string {
  switch (status) {
    case "completed":
      return "Completed";
    case "awaiting_manual_collection":
      return "Awaiting collection";
    case "en_route":
      return "On the way";
    case "collecting":
      return "Collecting";
    case "dispatched":
      return "Dispatched";
    case "cancelled":
      return "Cancelled";
    case "assigned":
      return "Truck assigned";
    case "queued":
      return "Queued";
    case "offline":
      return "Offline";
    default:
      return status ?? "Unknown";
  }
}

export function formatNullableNumber(
  value: number | null | undefined,
  unit = "",
  digits = 1
): string {
  if (value === null || value === undefined) {
    return "No reading";
  }
  return `${value.toFixed(digits)}${unit}`;
}

export function formatTimestamp(ts: string | null | undefined): string {
  if (!ts) return "Never";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts;
  return d.toLocaleString();
}
