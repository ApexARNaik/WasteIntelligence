import { useMemo, useState } from "react";
import {
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  Cpu,
  Radio,
  Trash2,
  Truck,
  Wifi,
} from "lucide-react";
import { BinFillGraphic } from "../components/BinFillGraphic";
import { PriorityBadge, RiskBadge } from "../components/StatusBadges";
import type { DashboardSnapshot } from "../hooks/useDashboardData";
import {
  formatCollectionStatus,
  formatNullableNumber,
  formatTimestamp,
} from "../utils/format";

interface OverviewPageProps {
  data: DashboardSnapshot;
  isDisconnected: boolean;
  onNavigate: (tab: string) => void;
}

export function OverviewPage({ data, isDisconnected, onNavigate }: OverviewPageProps) {
  const [expandedDetails, setExpandedDetails] = useState<Record<string, boolean>>({});
  const [showAllAlerts, setShowAllAlerts] = useState(false);

  const physBins = data.bins;
  const onlinePhys = isDisconnected
    ? 0
    : physBins.filter((b) => b.status === "online").length;

  const queue = useMemo(() => data.simulation?.unified_queue ?? [], [data.simulation]);
  const requiringCollection = queue.filter(
    (q) => q.priority_level === "HIGH" || q.priority_level === "MEDIUM"
  ).length;

  const trucks = data.simulation?.trucks ?? [];
  const availableTrucks = trucks.filter((t) => t.state === "IDLE").length;

  const physActiveAlerts = data.physicalAlerts.filter((a) => a.status === "active");
  const simActiveAlerts = (data.simulation?.simulated_alerts ?? []).filter(
    (a) => a.status === "active"
  );
  const totalActiveAlerts = physActiveAlerts.length + simActiveAlerts.length;

  const allAlertsSorted = useMemo(() => {
    const phys = data.physicalAlerts.map((a) => ({ ...a, origin: "Physical" as const }));
    const sim = (data.simulation?.simulated_alerts ?? []).map((a) => ({
      ...a,
      origin: "Simulated" as const,
    }));
    return [...phys, ...sim].sort((a, b) => {
      if (a.status !== b.status) return a.status === "active" ? -1 : 1;
      return new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime();
    });
  }, [data.physicalAlerts, data.simulation]);

  const displayedAlerts = showAllAlerts
    ? allAlertsSorted
    : allAlertsSorted.slice(0, 5);

  const toggleDetails = (binId: string) => {
    setExpandedDetails((prev) => ({ ...prev, [binId]: !prev[binId] }));
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {/* 4 Primary Summary Cards */}
      <div className="kpi-grid-4">
        <div className="kpi-card">
          <div className="kpi-label">
            Physical Bins Online <Cpu size={15} />
          </div>
          <div className="kpi-value">
            {onlinePhys} / {physBins.length}
          </div>
          <div className="kpi-sub">
            {isDisconnected ? "Backend disconnected" : "Live hardware nodes"}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">
            Bins Requiring Collection <Trash2 size={15} />
          </div>
          <div
            className="kpi-value"
            style={{ color: requiringCollection > 0 ? "var(--amber)" : undefined }}
          >
            {requiringCollection}
          </div>
          <div className="kpi-sub">Includes physical &amp; simulated bins</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">
            Available Collection Trucks <Truck size={15} />
          </div>
          <div className="kpi-value">
            {availableTrucks} / {trucks.length}
          </div>
          <div className="kpi-sub">Simulated municipal fleet</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">
            Active Alerts <AlertTriangle size={15} />
          </div>
          <div
            className="kpi-value"
            style={{ color: totalActiveAlerts > 0 ? "var(--red)" : undefined }}
          >
            {totalActiveAlerts}
          </div>
          <div className="kpi-sub">
            {physActiveAlerts.length} physical • {simActiveAlerts.length} simulated
          </div>
        </div>
      </div>

      {/* Live Physical Bin Monitoring (BIN_01 & BIN_02 side by side) */}
      <div className="grid-2">
        {physBins.map((b) => {
          const detail = data.binDetails[b.bin_id];
          const cal = data.calibrations[b.bin_id];
          const latest = detail?.latest_telemetry ?? null;
          const risk = detail?.risk ?? null;
          const priority = detail?.priority ?? null;
          const isOffline = isDisconnected || b.status === "offline";
          const isOpen = Boolean(expandedDetails[b.bin_id]);

          const gasDisplay =
            risk?.gas_relative_percent !== null &&
            risk?.gas_relative_percent !== undefined
              ? `${risk.gas_relative_percent.toFixed(1)}%`
              : cal?.baseline_adc
              ? "Sensor type not confirmed"
              : "Calibration required";

          return (
            <div className="card" key={b.bin_id}>
              <div className="card-header">
                <div>
                  <h2 className="card-title">
                    {b.name} ({b.bin_id})
                  </h2>
                  <p className="card-subtitle">
                    {b.location ?? "Physical ESP32 Node"} • Communication:{" "}
                    {b.last_transport ? (
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                        {b.last_transport === "lora" ? (
                          <Radio size={12} />
                        ) : (
                          <Wifi size={12} />
                        )}
                        {b.last_transport === "lora" ? "LoRa" : "Wi-Fi"}
                      </span>
                    ) : (
                      "None yet"
                    )}
                  </p>
                </div>
                <span className={isOffline ? "badge badge-grey" : "badge badge-green"}>
                  {isDisconnected ? "Disconnected" : isOffline ? "Offline" : "Online"}
                </span>
              </div>

              {isOffline && (
                <div className="banner banner-warn" style={{ marginBottom: 14 }}>
                  {isDisconnected
                    ? "Backend disconnected — cached values below are stale."
                    : latest
                    ? "Node offline — showing last recorded stale readings."
                    : "Node offline — no sensor readings received yet."}
                </div>
              )}

              <div style={{ marginBottom: 16 }}>
                <BinFillGraphic
                  fillPercent={latest?.fill_percent}
                  riskLevel={risk?.risk_level}
                  isOffline={b.status === "offline"}
                  isDisconnected={isDisconnected}
                />
              </div>

              {/* Clean Core Metrics */}
              <div className="metric-row" style={{ marginBottom: 14 }}>
                <div className="metric-box">
                  <div className="metric-box-label">Temperature</div>
                  <div className="metric-box-val">
                    {formatNullableNumber(latest?.temperature_c, " °C", 1)}
                  </div>
                </div>
                <div className="metric-box">
                  <div className="metric-box-label">Humidity</div>
                  <div className="metric-box-val">
                    {formatNullableNumber(latest?.humidity, "%", 1)}
                  </div>
                </div>
                <div className="metric-box">
                  <div className="metric-box-label">Gas response</div>
                  <div className="metric-box-val" style={{ fontSize: risk?.gas_relative_percent !== null && risk?.gas_relative_percent !== undefined ? 18 : 13 }}>
                    {gasDisplay}
                  </div>
                </div>
              </div>

              {/* Risk & Priority Row */}
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  flexWrap: "wrap",
                  gap: 10,
                  paddingTop: 12,
                  borderTop: "1px solid var(--border)",
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                  <span style={{ fontSize: 12.5, fontWeight: 600 }}>Decomposition risk:</span>
                  <RiskBadge level={risk?.risk_level} />
                  <span style={{ fontSize: 12.5, fontWeight: 600 }}>Collection priority:</span>
                  <PriorityBadge
                    level={priority?.priority_level}
                    score={priority?.priority_score}
                  />
                </div>

                <button
                  type="button"
                  className="details-toggle"
                  onClick={() => toggleDetails(b.bin_id)}
                >
                  {isOpen ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                  View Sensor Details
                </button>
              </div>

              {/* Collapsible Sensor Details */}
              {isOpen && (
                <div className="details-panel">
                  <div className="kv-grid">
                    <div className="kv-item">
                      <div className="kv-label">Ultrasonic distance</div>
                      <div className="kv-val">
                        {formatNullableNumber(latest?.distance_cm, " cm", 2)}
                      </div>
                    </div>
                    <div className="kv-item">
                      <div className="kv-label">Raw gas ADC</div>
                      <div className="kv-val">
                        {latest ? `${latest.gas_raw} ADC` : "No reading"}
                      </div>
                    </div>
                    <div className="kv-item">
                      <div className="kv-label">MQ sensor type</div>
                      <div className="kv-val" style={{ fontSize: 13 }}>
                        {latest?.mq_type ?? b.mq_type ?? "Not reported"}
                        {!b.mq_type_confirmed && (
                          <span className="badge badge-amber" style={{ marginLeft: 6 }}>
                            Sensor type not confirmed
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="kv-item">
                      <div className="kv-label">Calibration status</div>
                      <div className="kv-val" style={{ fontSize: 13 }}>
                        {cal?.baseline_adc
                          ? `Baseline ${cal.baseline_adc} (${cal.mq_type ?? "Unconfirmed"})`
                          : "Calibration required"}
                      </div>
                    </div>
                    <div className="kv-item">
                      <div className="kv-label">LoRa RSSI / SNR</div>
                      <div className="kv-val" style={{ fontSize: 13 }}>
                        {latest?.transport === "lora"
                          ? `${latest.rssi_dbm ?? "No reading"} dBm / ${
                              latest.snr_db ?? "No reading"
                            } dB`
                          : "No reading"}
                      </div>
                    </div>
                    <div className="kv-item">
                      <div className="kv-label">Last received</div>
                      <div className="kv-val" style={{ fontSize: 12 }}>
                        {formatTimestamp(b.last_seen_at)}
                      </div>
                    </div>
                  </div>

                  {risk && risk.reasons.length > 0 && (
                    <div style={{ marginTop: 10 }}>
                      <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 4 }}>
                        Risk Assessment Reasons
                      </div>
                      <ul
                        style={{
                          margin: 0,
                          paddingLeft: 18,
                          fontSize: 12,
                          color: "var(--text-muted)",
                        }}
                      >
                        {risk.reasons.map((reason, idx) => (
                          <li key={idx}>{reason}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Bottom Row: Collection Priority Queue + Recent Alerts */}
      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Collection Priority Queue</h2>
              <p className="card-subtitle">
                Unified ranking across physical and simulated bins
              </p>
            </div>
            <button className="btn btn-sm" onClick={() => onNavigate("smart-city")}>
              Open Smart City
            </button>
          </div>

          {queue.length === 0 ? (
            <div className="empty-state">No bins in collection queue.</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Rank</th>
                    <th>Bin</th>
                    <th>Type</th>
                    <th>Fill</th>
                    <th>Risk</th>
                    <th>Collection priority</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {queue.slice(0, 7).map((item) => (
                    <tr
                      key={item.bin_id}
                      className={item.priority_level === "HIGH" ? "row-urgent" : undefined}
                    >
                      <td>{item.rank ?? "—"}</td>
                      <td>
                        <strong>{item.bin_id}</strong>
                      </td>
                      <td>
                        <span
                          className={
                            item.bin_type === "physical" ? "badge badge-blue" : "badge badge-grey"
                          }
                        >
                          {item.bin_type === "physical" ? "Physical" : "Simulated"}
                        </span>
                      </td>
                      <td>{formatNullableNumber(item.fill_percent, "%")}</td>
                      <td>
                        <RiskBadge level={item.risk_level} />
                      </td>
                      <td>
                        <PriorityBadge level={item.priority_level} score={item.priority_score} />
                      </td>
                      <td style={{ fontSize: 12 }}>
                        {formatCollectionStatus(item.collection_status)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Recent Alerts</h2>
              <p className="card-subtitle">
                Physical node alerts &amp; simulated city alerts
              </p>
            </div>
            {allAlertsSorted.length > 5 && (
              <button
                className="btn btn-sm"
                onClick={() => setShowAllAlerts((prev) => !prev)}
              >
                {showAllAlerts ? "Show Fewer" : `Show All (${allAlertsSorted.length})`}
              </button>
            )}
          </div>

          {displayedAlerts.length === 0 ? (
            <div className="empty-state">No alerts recorded.</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Bin</th>
                    <th>Description</th>
                    <th>Severity</th>
                    <th>Time</th>
                  </tr>
                </thead>
                <tbody>
                  {displayedAlerts.map((a) => (
                    <tr key={`${a.origin}-${a.id}`}>
                      <td>
                        <strong>{a.bin_id}</strong>
                        <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                          {a.origin} • {a.status}
                        </div>
                      </td>
                      <td style={{ fontSize: 12.5 }}>{a.message}</td>
                      <td>
                        <RiskBadge level={a.severity} />
                      </td>
                      <td style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                        {formatTimestamp(a.updated_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
