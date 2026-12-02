import {
  Activity,
  AlertTriangle,
  Cpu,
  Radio,
  Trash2,
  Truck,
  Wifi,
} from "lucide-react";
import { PriorityBadge, RiskBadge } from "../components/StatusBadges";
import { formatNullableNumber, formatTimestamp } from "../utils/format";
import type { DashboardSnapshot } from "../hooks/useDashboardData";

interface OverviewPageProps {
  data: DashboardSnapshot;
  onNavigate: (tab: string) => void;
}

export function OverviewPage({ data, onNavigate }: OverviewPageProps) {
  const physBins = data.bins;
  const simBins = data.simulation?.simulated_bins ?? [];
  const onlinePhys = physBins.filter((b) => b.status === "online").length;
  const offlinePhys = physBins.length - onlinePhys;

  const queue = data.simulation?.unified_queue ?? [];
  const highPriorityCount = queue.filter((q) => q.priority_level === "HIGH").length;

  const physActiveAlerts = data.physicalAlerts.filter((a) => a.status === "active");
  const simActiveAlerts = (data.simulation?.simulated_alerts ?? []).filter(
    (a) => a.status === "active"
  );
  const totalActiveAlerts = physActiveAlerts.length + simActiveAlerts.length;

  const trucks = data.simulation?.trucks ?? [];
  const availableTrucks = trucks.filter((t) => t.state === "IDLE").length;
  const activeMissions = data.simulation?.active_missions_count ?? 0;

  const simAvgFill =
    simBins.length > 0
      ? simBins.reduce((acc, b) => acc + b.fill_percent, 0) / simBins.length
      : null;

  const simRiskCounts = {
    LOW: simBins.filter((b) => b.risk_level === "LOW").length,
    MEDIUM: simBins.filter((b) => b.risk_level === "MEDIUM").length,
    HIGH: simBins.filter((b) => b.risk_level === "HIGH").length,
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {/* KPI Cards */}
      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-label">
            Physical Bins <Cpu size={15} />
          </div>
          <div className="kpi-value">{physBins.length}</div>
          <div className="kpi-sub">
            {onlinePhys} online • {offlinePhys} offline
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">
            Simulated Bins <Trash2 size={15} />
          </div>
          <div className="kpi-value">{simBins.length}</div>
          <div className="kpi-sub">
            Avg simulated fill: {formatNullableNumber(simAvgFill, "%")}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">
            High-Priority Bins <Activity size={15} />
          </div>
          <div className="kpi-value" style={{ color: highPriorityCount > 0 ? "var(--red)" : undefined }}>
            {highPriorityCount}
          </div>
          <div className="kpi-sub">Across eligible queue</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">
            Active Alerts <AlertTriangle size={15} />
          </div>
          <div className="kpi-value" style={{ color: totalActiveAlerts > 0 ? "var(--amber)" : undefined }}>
            {totalActiveAlerts}
          </div>
          <div className="kpi-sub">
            {physActiveAlerts.length} physical • {simActiveAlerts.length} simulated
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">
            Available Trucks <Truck size={15} />
          </div>
          <div className="kpi-value">
            {availableTrucks} / {trucks.length}
          </div>
          <div className="kpi-sub">{activeMissions} active missions</div>
        </div>
      </div>

      {/* Middle 2-Column Section: Connectivity + Risk Distribution */}
      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Physical Network & Telemetry Summary</h2>
              <p className="card-subtitle">
                Live physical-node metrics (kept separate from simulated bins)
              </p>
            </div>
            <span className={data.health?.mqtt_connected ? "badge badge-green" : "badge badge-amber"}>
              <Wifi size={12} />
              MQTT {data.health?.mqtt_connected ? "Connected" : "Disconnected"}
            </span>
          </div>

          <div className="kv-grid">
            <div className="kv-item">
              <div className="kv-label">Avg Valid Physical Fill</div>
              <div className="kv-val">
                {formatNullableNumber(data.overviewStats?.average_fill_percent, "%")}
              </div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Physical Telemetry Records</div>
              <div className="kv-val">{data.overviewStats?.total_telemetry_records ?? 0}</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Wi-Fi Received Packets</div>
              <div className="kv-val">{data.commStats?.wifi_packets ?? 0}</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">LoRa Received Packets</div>
              <div className="kv-val">
                {data.commStats?.lora_packets ?? 0}
                {data.commStats?.average_lora_rssi_dbm !== null &&
                data.commStats?.average_lora_rssi_dbm !== undefined
                  ? ` (${data.commStats.average_lora_rssi_dbm} dBm)`
                  : ""}
              </div>
            </div>
          </div>

          <div style={{ marginTop: 12, fontSize: 12, color: "var(--text-muted)", display: "flex", alignItems: "center", gap: 6 }}>
            <Radio size={13} />
            Last physical packet: {formatTimestamp(data.commStats?.last_successful_communication_at)}
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Decomposition Risk Distribution</h2>
              <p className="card-subtitle">
                Prototype threshold classification (physical online vs simulated)
              </p>
            </div>
            <button className="btn btn-sm" onClick={() => onNavigate("twin")}>
              Open Digital Twin
            </button>
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Scope</th>
                  <th>LOW</th>
                  <th>MEDIUM</th>
                  <th>HIGH</th>
                  <th>UNKNOWN / Offline</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>
                    <strong>Physical (Online)</strong>
                  </td>
                  <td>
                    <span className="badge badge-green">{data.riskStats?.low_risk_bins ?? 0}</span>
                  </td>
                  <td>
                    <span className="badge badge-amber">{data.riskStats?.medium_risk_bins ?? 0}</span>
                  </td>
                  <td>
                    <span className="badge badge-red">{data.riskStats?.high_risk_bins ?? 0}</span>
                  </td>
                  <td>
                    <span className="badge badge-grey">
                      {data.riskStats?.unknown_risk_bins ?? 0} unknown / {data.riskStats?.offline_bins ?? 0} offline
                    </span>
                  </td>
                </tr>
                <tr>
                  <td>
                    <strong>Simulated (SIM_01–08)</strong>
                  </td>
                  <td>
                    <span className="badge badge-green">{simRiskCounts.LOW}</span>
                  </td>
                  <td>
                    <span className="badge badge-amber">{simRiskCounts.MEDIUM}</span>
                  </td>
                  <td>
                    <span className="badge badge-red">{simRiskCounts.HIGH}</span>
                  </td>
                  <td>
                    <span className="badge badge-grey">0</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Bottom 2-Column Section: Collection Queue Preview + Recent Alerts */}
      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Top Collection Priority Queue</h2>
              <p className="card-subtitle">Weighted 45% fill • 35% gas • 10% temp • 10% humidity</p>
            </div>
            <button className="btn btn-sm" onClick={() => onNavigate("fleet")}>
              Manage Fleet
            </button>
          </div>

          {queue.length === 0 ? (
            <div className="empty-state">No bins registered in collection queue.</div>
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
                    <th>Priority</th>
                  </tr>
                </thead>
                <tbody>
                  {queue.slice(0, 6).map((item) => (
                    <tr key={item.bin_id}>
                      <td>{item.rank ?? "—"}</td>
                      <td>
                        <strong>{item.bin_id}</strong>
                      </td>
                      <td>
                        <span className={item.bin_type === "physical" ? "badge badge-blue" : "badge badge-grey"}>
                          {item.bin_type}
                        </span>
                      </td>
                      <td>{formatNullableNumber(item.fill_percent, "%")}</td>
                      <td>
                        <RiskBadge level={item.risk_level} />
                      </td>
                      <td>
                        <PriorityBadge level={item.priority_level} score={item.priority_score} />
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
              <h2 className="card-title">Recent Active Alerts</h2>
              <p className="card-subtitle">Physical and simulated alerts are clearly distinguished</p>
            </div>
            <button className="btn btn-sm" onClick={() => onNavigate("alerts")}>
              View All Alerts
            </button>
          </div>

          {physActiveAlerts.length === 0 && simActiveAlerts.length === 0 ? (
            <div className="empty-state">No active alerts at this time.</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Origin</th>
                    <th>Bin</th>
                    <th>Severity</th>
                    <th>Message</th>
                  </tr>
                </thead>
                <tbody>
                  {[
                    ...physActiveAlerts.map((a) => ({ ...a, origin: "Physical" })),
                    ...simActiveAlerts.map((a) => ({ ...a, origin: "Simulated" })),
                  ]
                    .slice(0, 6)
                    .map((a) => (
                      <tr key={`${a.origin}-${a.id}`}>
                        <td>
                          <span className={a.origin === "Physical" ? "badge badge-blue" : "badge badge-grey"}>
                            {a.origin}
                          </span>
                        </td>
                        <td>
                          <strong>{a.bin_id}</strong>
                        </td>
                        <td>
                          <RiskBadge level={a.severity} />
                        </td>
                        <td style={{ fontSize: 12.5 }}>{a.message}</td>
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
