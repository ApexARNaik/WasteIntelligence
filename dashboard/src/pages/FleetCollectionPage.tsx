import { useState } from "react";
import { CheckCircle2, Send, Truck } from "lucide-react";
import { api } from "../api/client";
import { PriorityBadge, RiskBadge } from "../components/StatusBadges";
import { formatNullableNumber, formatTimestamp } from "../utils/format";
import type { DashboardSnapshot } from "../hooks/useDashboardData";

interface FleetCollectionPageProps {
  data: DashboardSnapshot;
  onRefresh: () => Promise<void>;
}

export function FleetCollectionPage({ data, onRefresh }: FleetCollectionPageProps) {
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const trucks = data.simulation?.trucks ?? [];
  const queue = data.simulation?.unified_queue ?? [];
  const events = data.events;

  async function handleAction(fn: () => Promise<unknown>, okText: string) {
    setBusy(true);
    setStatusMsg(null);
    setErrorMsg(null);
    try {
      await fn();
      await onRefresh();
      setStatusMsg(okText);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Operation failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {statusMsg && <div className="banner banner-info">{statusMsg}</div>}
      {errorMsg && <div className="banner banner-error">{errorMsg}</div>}

      {/* Simulated Trucks */}
      <div className="grid-2">
        {trucks.map((truck) => {
          const loadPct = truck.capacity > 0 ? (truck.current_load / truck.capacity) * 100 : 0;
          return (
            <div className="card" key={truck.truck_id}>
              <div className="card-header">
                <div>
                  <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <Truck size={17} /> {truck.truck_id} — {truck.name}
                  </h2>
                  <p className="card-subtitle">
                    Virtual Location: ({truck.x.toFixed(0)}, {truck.y.toFixed(0)}) • Node {truck.current_node_id}
                  </p>
                </div>
                <span
                  className={
                    truck.state === "IDLE"
                      ? "badge badge-green"
                      : truck.state === "AWAITING_MANUAL_COLLECTION"
                      ? "badge badge-amber"
                      : "badge badge-blue"
                  }
                >
                  {truck.state}
                </span>
              </div>

              <div className="kv-grid">
                <div className="kv-item">
                  <div className="kv-label">Current Load / Capacity</div>
                  <div className="kv-val">
                    {truck.current_load.toFixed(1)} / {truck.capacity.toFixed(0)} ({loadPct.toFixed(0)}%)
                  </div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Assigned Bin</div>
                  <div className="kv-val">{truck.assigned_bin_id ?? "None"}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Completed Collections</div>
                  <div className="kv-val">{truck.collection_count}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Active Route Waypoints</div>
                  <div className="kv-val">
                    {truck.route.length > 0
                      ? truck.route.map((w) => w.node_id).join(" → ")
                      : "At stand-by"}
                  </div>
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {/* Unified Collection Priority Queue */}
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Unified Collection Priority Queue</h2>
            <p className="card-subtitle">
              Offline physical bins and incomplete-score bins are excluded from automatic dispatch
            </p>
          </div>
          <button
            className="btn btn-primary btn-sm"
            disabled={busy}
            onClick={() =>
              handleAction(
                () => api.dispatchTruck({}),
                "Dispatched available truck to highest-priority eligible bin"
              )
            }
          >
            <Send size={13} /> Dispatch Next Eligible
          </button>
        </div>

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Rank</th>
                <th>Bin ID</th>
                <th>Type</th>
                <th>Fill %</th>
                <th>Risk</th>
                <th>Priority</th>
                <th>Assigned Truck</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {queue.map((item) => (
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
                  <td>{item.assigned_truck_id ?? "—"}</td>
                  <td style={{ fontSize: 12 }}>
                    {item.ineligible_reason ?? item.collection_status}
                  </td>
                  <td>
                    <button
                      className="btn btn-sm"
                      disabled={busy || !item.eligible_for_dispatch}
                      onClick={() =>
                        handleAction(
                          () => api.dispatchTruck({ bin_id: item.bin_id }),
                          `Dispatched truck to ${item.bin_id}`
                        )
                      }
                    >
                      Dispatch
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Collection Event History */}
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Collection Event History</h2>
            <p className="card-subtitle">
              Physical bin visits require manual confirmation or sustained real telemetry fill drop
            </p>
          </div>
        </div>

        {events.length === 0 ? (
          <div className="empty-state">No collection events recorded yet.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Event</th>
                  <th>Bin</th>
                  <th>Type</th>
                  <th>Truck</th>
                  <th>Dispatched</th>
                  <th>Fill Before → After</th>
                  <th>Status</th>
                  <th>Method</th>
                  <th>Confirm</th>
                </tr>
              </thead>
              <tbody>
                {events.map((ev) => (
                  <tr key={ev.id}>
                    <td>#{ev.id}</td>
                    <td>
                      <strong>{ev.bin_id}</strong>
                    </td>
                    <td>
                      <span className={ev.bin_type === "physical" ? "badge badge-blue" : "badge badge-grey"}>
                        {ev.bin_type}
                      </span>
                    </td>
                    <td>{ev.truck_id}</td>
                    <td style={{ fontSize: 12 }}>{formatTimestamp(ev.dispatch_at)}</td>
                    <td>
                      {formatNullableNumber(ev.fill_before, "%")} →{" "}
                      {formatNullableNumber(ev.fill_after, "%")}
                    </td>
                    <td>
                      <span
                        className={
                          ev.status === "completed"
                            ? "badge badge-green"
                            : ev.status === "awaiting_manual_collection"
                            ? "badge badge-amber"
                            : "badge badge-blue"
                        }
                      >
                        {ev.status}
                      </span>
                    </td>
                    <td style={{ fontSize: 12 }}>{ev.completion_method ?? "pending"}</td>
                    <td>
                      {ev.bin_type === "physical" &&
                      ev.status === "awaiting_manual_collection" ? (
                        <button
                          className="btn btn-success btn-sm"
                          disabled={busy}
                          onClick={() =>
                            handleAction(
                              () => api.confirmCollectionEvent(ev.id),
                              `Confirmed physical collection #${ev.id}`
                            )
                          }
                        >
                          <CheckCircle2 size={13} /> Confirm Emptied
                        </button>
                      ) : (
                        "—"
                      )}
                    </td>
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
