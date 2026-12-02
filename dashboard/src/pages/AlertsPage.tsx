import { useMemo, useState } from "react";
import { RiskBadge } from "../components/StatusBadges";
import { formatNullableNumber, formatTimestamp } from "../utils/format";
import type { DashboardSnapshot } from "../hooks/useDashboardData";

interface AlertsPageProps {
  data: DashboardSnapshot;
}

export function AlertsPage({ data }: AlertsPageProps) {
  const [originFilter, setOriginFilter] = useState<"all" | "physical" | "simulated">("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "resolved">("active");
  const [severityFilter, setSeverityFilter] = useState<"all" | "LOW" | "MEDIUM" | "HIGH">("all");
  const [binFilter, setBinFilter] = useState<string>("all");

  const combinedAlerts = useMemo(() => {
    const phys = data.physicalAlerts.map((a) => ({ ...a, origin: "physical" as const }));
    const sim = (data.simulation?.simulated_alerts ?? []).map((a) => ({
      ...a,
      origin: "simulated" as const,
    }));
    return [...phys, ...sim].sort(
      (a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime()
    );
  }, [data.physicalAlerts, data.simulation]);

  const binOptions = useMemo(() => {
    const ids = new Set(combinedAlerts.map((a) => a.bin_id));
    return Array.from(ids).sort();
  }, [combinedAlerts]);

  const filtered = combinedAlerts.filter((a) => {
    if (originFilter !== "all" && a.origin !== originFilter) return false;
    if (statusFilter !== "all" && a.status !== statusFilter) return false;
    if (severityFilter !== "all" && a.severity !== severityFilter) return false;
    if (binFilter !== "all" && a.bin_id !== binFilter) return false;
    return true;
  });

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Rule-Based Alerts Console</h2>
            <p className="card-subtitle">
              Physical alerts are evaluated independently from simulated alerts and never auto-resolved by virtual truck visits
            </p>
          </div>
          <div className="controls-row">
            <select
              value={originFilter}
              onChange={(e) => setOriginFilter(e.target.value as "all" | "physical" | "simulated")}
            >
              <option value="all">All Origins</option>
              <option value="physical">Physical Only</option>
              <option value="simulated">Simulated Only</option>
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as "all" | "active" | "resolved")}
            >
              <option value="active">Active</option>
              <option value="resolved">Resolved</option>
              <option value="all">All Statuses</option>
            </select>
            <select
              value={severityFilter}
              onChange={(e) =>
                setSeverityFilter(e.target.value as "all" | "LOW" | "MEDIUM" | "HIGH")
              }
            >
              <option value="all">All Severities</option>
              <option value="HIGH">HIGH</option>
              <option value="MEDIUM">MEDIUM</option>
              <option value="LOW">LOW</option>
            </select>
            <select value={binFilter} onChange={(e) => setBinFilter(e.target.value)}>
              <option value="all">All Bins</option>
              {binOptions.map((id) => (
                <option key={id} value={id}>
                  {id}
                </option>
              ))}
            </select>
          </div>
        </div>

        {filtered.length === 0 ? (
          <div className="empty-state">No alerts match the selected filters.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Origin</th>
                  <th>Bin</th>
                  <th>Type</th>
                  <th>Severity</th>
                  <th>Message</th>
                  <th>Observed / Threshold</th>
                  <th>Status</th>
                  <th>Created</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((a) => (
                  <tr key={`${a.origin}-${a.id}`}>
                    <td>
                      <span
                        className={
                          a.origin === "physical" ? "badge badge-blue" : "badge badge-grey"
                        }
                      >
                        {a.origin.toUpperCase()}
                      </span>
                    </td>
                    <td>
                      <strong>{a.bin_id}</strong>
                    </td>
                    <td style={{ fontSize: 12 }}>{a.alert_type}</td>
                    <td>
                      <RiskBadge level={a.severity} />
                    </td>
                    <td>{a.message}</td>
                    <td style={{ fontSize: 12 }}>
                      {formatNullableNumber(a.observed_value)} /{" "}
                      {a.threshold_value !== null ? a.threshold_value : "N/A"}
                    </td>
                    <td>
                      <span
                        className={
                          a.status === "active" ? "badge badge-red" : "badge badge-green"
                        }
                      >
                        {a.status}
                      </span>
                    </td>
                    <td style={{ fontSize: 12 }}>{formatTimestamp(a.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
