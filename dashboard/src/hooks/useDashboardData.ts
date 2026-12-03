import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type {
  AlertOut,
  BinCalibrationOut,
  BinDetailResponse,
  BinSummary,
  CollectionEventOut,
  CollectionPrioritiesResponse,
  CommunicationStatsResponse,
  HealthResponse,
  MLStatusResponse,
  OverviewStatsResponse,
  RiskConfigOut,
  RiskStatsResponse,
  SimulationStateOut,
} from "../types/api";

export interface DashboardSnapshot {
  health: HealthResponse | null;
  bins: BinSummary[];
  binDetails: Record<string, BinDetailResponse>;
  calibrations: Record<string, BinCalibrationOut | null>;
  overviewStats: OverviewStatsResponse | null;
  riskStats: RiskStatsResponse | null;
  commStats: CommunicationStatsResponse | null;
  physicalPriorities: CollectionPrioritiesResponse | null;
  physicalAlerts: AlertOut[];
  simulation: SimulationStateOut | null;
  events: CollectionEventOut[];
  mlStatus: MLStatusResponse | null;
  riskConfig: RiskConfigOut | null;
}

const EMPTY_SNAPSHOT: DashboardSnapshot = {
  health: null,
  bins: [],
  binDetails: {},
  calibrations: {},
  overviewStats: null,
  riskStats: null,
  commStats: null,
  physicalPriorities: null,
  physicalAlerts: [],
  simulation: null,
  events: [],
  mlStatus: null,
  riskConfig: null,
};

export function useDashboardData(pollMs = 3000) {
  const [data, setData] = useState<DashboardSnapshot>(EMPTY_SNAPSHOT);
  const [loading, setLoading] = useState<boolean>(true);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const inFlightRef = useRef<boolean>(false);

  const refresh = useCallback(async () => {
    if (inFlightRef.current) {
      return;
    }
    inFlightRef.current = true;
    try {
      const [
        health,
        bins,
        overviewStats,
        riskStats,
        commStats,
        physicalPriorities,
        physicalAlerts,
        simulation,
        events,
        mlStatus,
        riskConfig,
      ] = await Promise.all([
        api.getHealth(),
        api.getBins(),
        api.getOverviewStats(),
        api.getRiskStats(),
        api.getCommunicationStats(),
        api.getCollectionPriorities(),
        api.getAlerts(),
        api.getSimulationState(),
        api.getCollectionEvents(),
        api.getMLStatus(),
        api.getRiskConfig(),
      ]);

      const detailEntries = await Promise.all(
        bins.map(async (b) => {
          const [detail, cal] = await Promise.all([
            api.getBinDetail(b.bin_id),
            api.getBinCalibration(b.bin_id),
          ]);
          return [b.bin_id, detail, cal] as const;
        })
      );

      const binDetails: Record<string, BinDetailResponse> = {};
      const calibrations: Record<string, BinCalibrationOut | null> = {};
      for (const [id, detail, cal] of detailEntries) {
        binDetails[id] = detail;
        calibrations[id] = cal;
      }

      setData({
        health,
        bins,
        binDetails,
        calibrations,
        overviewStats,
        riskStats,
        commStats,
        physicalPriorities,
        physicalAlerts,
        simulation,
        events,
        mlStatus,
        riskConfig,
      });
      setBackendError(null);
      setLastUpdated(new Date());
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Unable to reach FastAPI backend";
      setBackendError(message);
    } finally {
      inFlightRef.current = false;
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => {
      void refresh();
    }, pollMs);
    return () => window.clearInterval(timer);
  }, [pollMs, refresh]);

  return { data, loading, backendError, lastUpdated, refresh };
}
