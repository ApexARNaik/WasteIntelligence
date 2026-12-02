export type RiskLevel = "LOW" | "MEDIUM" | "HIGH" | "UNKNOWN";
export type PriorityLevel = "LOW" | "MEDIUM" | "HIGH" | "UNAVAILABLE";
export type AlertSeverity = "LOW" | "MEDIUM" | "HIGH";
export type AlertStatus = "active" | "resolved";
export type TransportType = "wifi" | "lora";

export interface HealthResponse {
  status: "ok" | "degraded";
  database_connected: boolean;
  mqtt_connected: boolean;
  mqtt_enabled: boolean;
  latest_ingested_at: string | null;
  version: string;
}

export interface TelemetryOut {
  id: number;
  bin_id: string;
  packet_id: number;
  uptime_ms: number;
  distance_cm: number | null;
  fill_percent: number | null;
  temperature_c: number | null;
  humidity: number | null;
  mq_type: string;
  gas_raw: number;
  transport: TransportType;
  gateway_id: string | null;
  gateway_packet_id: number | null;
  rssi_dbm: number | null;
  snr_db: number | null;
  received_at: string;
  ingested_at: string;
  payload_hash: string;
  is_synthetic: boolean;
  data_provenance: "real" | "synthetic" | "unknown";
  mq_type_confirmed: boolean;
  calibration_applied: boolean;
  calibration_mq_type: string | null;
  calibration_baseline_adc: number | null;
  gas_relative_percent: number | null;
  risk_level: string | null;
  priority_score: number | null;
}

export interface RiskAssessmentOut {
  bin_id: string;
  risk_level: RiskLevel;
  gas_severity: number | null;
  temperature_severity: number | null;
  humidity_severity: number | null;
  gas_relative_percent: number | null;
  mq_type: string | null;
  mq_type_confirmed: boolean;
  calibration_available: boolean;
  reasons: string[];
  config_version: string;
  evaluated_at: string;
  is_stale: boolean;
  ml_prediction: string | null;
  ml_model_type: string | null;
  disclaimer: string;
}

export interface PriorityScoreOut {
  bin_id: string;
  priority_level: PriorityLevel;
  priority_score: number | null;
  is_complete: boolean;
  is_offline: boolean;
  is_stale: boolean;
  fill_score: number | null;
  gas_score: number | null;
  temperature_score: number | null;
  humidity_score: number | null;
  missing_fields: string[];
  config_version: string;
  evaluated_at: string;
}

export interface BinSummary {
  bin_id: string;
  name: string;
  location: string | null;
  is_physical: boolean;
  status: "online" | "offline";
  mq_type: string | null;
  mq_type_confirmed: boolean;
  latest_fill_percent: number | null;
  latest_gas_raw: number | null;
  latest_temperature_c: number | null;
  latest_humidity: number | null;
  last_transport: TransportType | null;
  last_seen_at: string | null;
}

export interface BinDetailResponse {
  bin_id: string;
  name: string;
  location: string | null;
  is_physical: boolean;
  status: "online" | "offline";
  mq_type: string | null;
  mq_type_confirmed: boolean;
  empty_distance_cm: number | null;
  full_distance_cm: number | null;
  last_transport: TransportType | null;
  last_seen_at: string | null;
  created_at: string;
  updated_at: string;
  latest_telemetry: TelemetryOut | null;
  risk: RiskAssessmentOut | null;
  priority: PriorityScoreOut | null;
}

export interface BinCalibrationOut {
  bin_id: string;
  mq_type: string | null;
  mq_type_confirmed: boolean;
  baseline_adc: number | null;
  direction: number;
  empty_distance_cm: number | null;
  full_distance_cm: number | null;
  calibrated_at: string | null;
  updated_at: string;
}

export interface LatestTelemetryResponse {
  bin_id: string;
  has_telemetry: boolean;
  telemetry: TelemetryOut | null;
}

export interface PaginatedTelemetryResponse {
  total: number;
  limit: number;
  offset: number;
  items: TelemetryOut[];
}

export interface AlertOut {
  id: number;
  bin_id: string;
  alert_type: string;
  severity: AlertSeverity;
  message: string;
  observed_value: number | null;
  threshold_value: number | null;
  status: AlertStatus;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

export interface OverviewStatsResponse {
  total_physical_bins: number;
  online_bins: number;
  offline_bins: number;
  average_fill_percent: number | null;
  fill_threshold_percent: number;
  bins_above_fill_threshold: number;
  total_telemetry_records: number;
}

export interface RiskStatsResponse {
  total_physical_bins: number;
  online_bins: number;
  offline_bins: number;
  low_risk_bins: number;
  medium_risk_bins: number;
  high_risk_bins: number;
  unknown_risk_bins: number;
  active_alerts_count: number;
  config_version: string;
}

export interface BinCommunicationStats {
  bin_id: string;
  total_packets: number;
  wifi_packets: number;
  lora_packets: number;
  latest_transport: TransportType | null;
  last_seen_at: string | null;
}

export interface CommunicationStatsResponse {
  total_received_packets: number;
  wifi_packets: number;
  lora_packets: number;
  average_lora_rssi_dbm: number | null;
  average_lora_snr_db: number | null;
  last_successful_communication_at: string | null;
  per_bin: BinCommunicationStats[];
}

export interface CollectionPrioritiesResponse {
  ranked_bins: PriorityScoreOut[];
  offline_bins: PriorityScoreOut[];
  unavailable_bins: PriorityScoreOut[];
  evaluated_at: string;
}

export interface MLModelMetrics {
  accuracy: number;
  precision_macro: number;
  recall_macro: number;
  macro_f1: number;
  per_class: Record<string, Record<string, number>>;
  confusion_matrix_labels: string[];
  confusion_matrix: number[][];
  training_time_seconds: number;
  inference_time_seconds: number;
}

export interface MLMetricsSummary {
  scope: string;
  evaluated_at: string;
  train_samples: number;
  test_samples: number;
  train_distribution: Record<string, number>;
  test_distribution: Record<string, number>;
  overall_distribution: Record<string, number>;
  models: Record<string, MLModelMetrics>;
  limitation: string;
}

export interface MLStatusResponse {
  real_models_available: boolean;
  demo_models_available: boolean;
  active_model_scope: "real" | "demo" | "none";
  available_models: string[];
  metrics_summary: MLMetricsSummary | null;
  limitation_note: string;
}

export interface CityNodeOut {
  node_id: string;
  x: number;
  y: number;
  label: string;
}

export interface CityEdgeOut {
  from_node: string;
  to_node: string;
}

export interface PhysicalBinMapLocationOut {
  bin_id: string;
  sector: string;
  node_id: string;
  x: number;
  y: number;
}

export interface SimulatedBinOut {
  bin_id: string;
  name: string;
  sector: string;
  node_id: string;
  x: number;
  y: number;
  fill_percent: number;
  gas_relative_percent: number;
  temperature_c: number;
  humidity: number;
  risk_level: "LOW" | "MEDIUM" | "HIGH";
  priority_score: number;
  priority_level: "LOW" | "MEDIUM" | "HIGH";
  simulation_status: string;
  last_collection_at: string | null;
  updated_at: string;
  is_simulated: boolean;
}

export interface RouteWaypoint {
  node_id: string;
  x: number;
  y: number;
}

export type TruckState =
  | "IDLE"
  | "DISPATCHED"
  | "EN_ROUTE"
  | "COLLECTING"
  | "AWAITING_MANUAL_COLLECTION"
  | "RETURNING"
  | "UNLOADING";

export interface SimulatedTruckOut {
  truck_id: string;
  name: string;
  x: number;
  y: number;
  current_node_id: string;
  capacity: number;
  current_load: number;
  state: TruckState;
  assigned_bin_id: string | null;
  assigned_event_id: number | null;
  route: RouteWaypoint[];
  route_index: number;
  collection_count: number;
  updated_at: string;
  is_simulated: boolean;
}

export interface SimulatedAlertOut extends AlertOut {
  is_simulated: boolean;
}

export interface UnifiedQueueItemOut {
  rank: number | null;
  bin_id: string;
  bin_type: "physical" | "simulated";
  sector: string | null;
  eligible_for_dispatch: boolean;
  ineligible_reason: string | null;
  priority_score: number | null;
  priority_level: PriorityLevel;
  fill_percent: number | null;
  risk_level: RiskLevel;
  status: "online" | "offline" | "simulated";
  assigned_truck_id: string | null;
  collection_status: string;
}

export interface SimulationStateOut {
  running: boolean;
  speed: number;
  auto_dispatch: boolean;
  tick_count: number;
  seed: number;
  depot: CityNodeOut;
  road_nodes: CityNodeOut[];
  road_edges: CityEdgeOut[];
  physical_locations: PhysicalBinMapLocationOut[];
  simulated_bins: SimulatedBinOut[];
  trucks: SimulatedTruckOut[];
  simulated_alerts: SimulatedAlertOut[];
  unified_queue: UnifiedQueueItemOut[];
  active_missions_count: number;
  note: string;
}

export interface CollectionEventOut {
  id: number;
  bin_id: string;
  truck_id: string;
  bin_type: "physical" | "simulated";
  dispatch_at: string;
  arrival_at: string | null;
  completion_at: string | null;
  fill_before: number | null;
  fill_after: number | null;
  status: string;
  completion_method: string | null;
  notes: string | null;
}

export interface RiskConfigOut {
  version: string;
  thresholds: {
    fill_percent: { medium: number; high: number };
    gas_relative_percent: { medium: number; high: number };
    temperature_c: { medium: number; high: number };
    humidity: { medium: number; high: number };
  };
  priority_weights: {
    fill: number;
    gas: number;
    temperature: number;
    humidity: number;
  };
  priority_thresholds: {
    medium: number;
    high: number;
  };
  alerts: {
    hysteresis_margin: number;
  };
}
