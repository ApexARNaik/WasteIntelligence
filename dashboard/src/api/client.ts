import type {
  AlertOut,
  BinCalibrationOut,
  BinDetailResponse,
  BinSummary,
  CollectionEventOut,
  CollectionPrioritiesResponse,
  CommunicationStatsResponse,
  HealthResponse,
  LatestTelemetryResponse,
  MLStatusResponse,
  OverviewStatsResponse,
  PaginatedTelemetryResponse,
  PriorityScoreOut,
  RiskAssessmentOut,
  RiskConfigOut,
  RiskStatsResponse,
  SimulatedBinOut,
  SimulatedTruckOut,
  SimulationStateOut,
} from "../types/api";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body?.detail) {
        detail = body.detail;
      }
    } catch {
      // ignore parse failure
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export const api = {
  getHealth: () => requestJson<HealthResponse>("/api/health"),
  getBins: () => requestJson<BinSummary[]>("/api/bins"),
  getBinDetail: (binId: string) => requestJson<BinDetailResponse>(`/api/bins/${binId}`),
  getBinLatest: (binId: string) =>
    requestJson<LatestTelemetryResponse>(`/api/bins/${binId}/latest`),
  getBinHistory: (
    binId: string,
    params?: { start?: string; end?: string; limit?: number; offset?: number }
  ) => {
    const qs = new URLSearchParams();
    if (params?.start) qs.set("start", params.start);
    if (params?.end) qs.set("end", params.end);
    if (params?.limit) qs.set("limit", String(params.limit));
    if (params?.offset) qs.set("offset", String(params.offset));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<PaginatedTelemetryResponse>(`/api/bins/${binId}/history${suffix}`);
  },
  getBinRisk: (binId: string) => requestJson<RiskAssessmentOut>(`/api/bins/${binId}/risk`),
  getBinPriority: (binId: string) =>
    requestJson<PriorityScoreOut>(`/api/bins/${binId}/priority`),
  getBinCalibration: (binId: string) =>
    requestJson<BinCalibrationOut | null>(`/api/bins/${binId}/calibration`),
  getBinAlerts: (binId: string) => requestJson<AlertOut[]>(`/api/bins/${binId}/alerts`),

  getAlerts: (params?: { bin_id?: string; status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.bin_id) qs.set("bin_id", params.bin_id);
    if (params?.status) qs.set("status", params.status);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<AlertOut[]>(`/api/alerts${suffix}`);
  },

  getOverviewStats: () => requestJson<OverviewStatsResponse>("/api/stats/overview"),
  getRiskStats: () => requestJson<RiskStatsResponse>("/api/stats/risk"),
  getCommunicationStats: () =>
    requestJson<CommunicationStatsResponse>("/api/stats/communication"),
  getCollectionPriorities: () =>
    requestJson<CollectionPrioritiesResponse>("/api/collection/priorities"),
  getMLStatus: () => requestJson<MLStatusResponse>("/api/ml/status"),
  getRiskConfig: () => requestJson<RiskConfigOut>("/api/config/risk"),

  getSimulationState: () => requestJson<SimulationStateOut>("/api/simulation/state"),
  startSimulation: () =>
    requestJson<SimulationStateOut>("/api/simulation/start", { method: "POST" }),
  pauseSimulation: () =>
    requestJson<SimulationStateOut>("/api/simulation/pause", { method: "POST" }),
  resetSimulation: () =>
    requestJson<SimulationStateOut>("/api/simulation/reset", { method: "POST" }),
  updateSimulationSettings: (payload: { speed?: number; auto_dispatch?: boolean }) =>
    requestJson<SimulationStateOut>("/api/simulation/settings", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  updateSimulatedBin: (
    binId: string,
    payload: {
      fill_percent?: number;
      gas_relative_percent?: number;
      temperature_c?: number;
      humidity?: number;
      trigger_high_risk?: boolean;
    }
  ) =>
    requestJson<SimulatedBinOut>(`/api/simulation/bins/${binId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  getTrucks: () => requestJson<SimulatedTruckOut[]>("/api/fleet/trucks"),
  dispatchTruck: (payload: { bin_id?: string; truck_id?: string }) =>
    requestJson<CollectionEventOut>("/api/fleet/dispatch", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getCollectionEvents: () =>
    requestJson<CollectionEventOut[]>("/api/collection/events?limit=100"),
  confirmCollectionEvent: (eventId: number, notes?: string) =>
    requestJson<CollectionEventOut>(`/api/collection/events/${eventId}/confirm`, {
      method: "POST",
      body: JSON.stringify({ notes: notes ?? null }),
    }),
};
