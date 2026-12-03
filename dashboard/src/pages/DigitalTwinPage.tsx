import { useMemo, useState } from "react";
import { CheckCircle2, Pause, Play, RotateCcw, Send, Truck, Zap } from "lucide-react";
import { api } from "../api/client";
import { CityTwinMap, type SelectedMapBin } from "../components/CityTwinMap";
import { PriorityBadge, RiskBadge } from "../components/StatusBadges";
import type { DashboardSnapshot } from "../hooks/useDashboardData";
import {
  formatCollectionStatus,
  formatNullableNumber,
  formatTimestamp,
  formatTruckState,
} from "../utils/format";

interface SmartCityPageProps {
  data: DashboardSnapshot;
  onRefresh: () => Promise<void>;
}

export function SmartCityPage({ data, onRefresh }: SmartCityPageProps) {
  const [selected, setSelected] = useState<SelectedMapBin | null>({
    kind: "simulated",
    binId: "SIM_06",
  });
  const [busy, setBusy] = useState(false);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);

  const sim = data.simulation;
  const activityItems = useMemo(() => {
    const items: { id: string; text: string; time: string }[] = [];
    for (const ev of data.events.slice(0, 12)) {
      if (ev.status === "completed") {
        items.push({
          id: `ev-done-${ev.id}`,
          text: `[SIMULATED] ${ev.truck_id} completed collection at ${ev.bin_id} (${
            ev.completion_method === "manual_confirmed"
              ? "Manual confirmation"
              : ev.completion_method === "telemetry_detected"
              ? "Telemetry verified"
              : "Auto collected"
          }).`,
          time: formatTimestamp(ev.completion_at ?? ev.dispatch_at),
        });
      } else if (ev.status === "awaiting_manual_collection") {
        items.push({
          id: `ev-wait-${ev.id}`,
          text: `[SIMULATED] ${ev.truck_id} arrived at ${ev.bin_id} — Awaiting manual collection.`,
          time: formatTimestamp(ev.arrival_at ?? ev.dispatch_at),
        });
      } else if (ev.status === "cancelled") {
        items.push({
          id: `ev-cancel-${ev.id}`,
          text: `[SIMULATED] Mission for ${ev.bin_id} (${ev.truck_id}) was cancelled.`,
          time: formatTimestamp(ev.completion_at ?? ev.dispatch_at),
        });
      } else {
        items.push({
          id: `ev-go-${ev.id}`,
          text: `[SIMULATED] ${ev.truck_id} dispatched to ${ev.bin_id} (${formatCollectionStatus(
            ev.status
          )}).`,
          time: formatTimestamp(ev.dispatch_at),
        });
      }
    }
    for (const t of sim?.trucks ?? []) {
      if (t.state === "RETURNING" || t.state === "UNLOADING") {
        items.unshift({
          id: `truck-ret-${t.truck_id}`,
          text: `[SIMULATED] ${t.truck_id} ${formatTruckState(t.state).toLowerCase()}.`,
          time: formatTimestamp(t.updated_at),
        });
      }
    }
    return items.slice(0, 10);
  }, [data.events, sim?.trucks]);

  if (!sim) {
    return <div className="empty-state">Loading Smart City digital twin...</div>;
  }

  async function runAction(fn: () => Promise<unknown>, okMsg?: string) {
    setBusy(true);
    setActionErr(null);
    setActionMsg(null);
    try {
      await fn();
      await onRefresh();
      if (okMsg) setActionMsg(okMsg);
    } catch (err) {
      setActionErr(err instanceof Error ? err.message : "Operation failed");
    } finally {
      setBusy(false);
    }
  }

  const selectedSimBin =
    selected?.kind === "simulated"
      ? sim.simulated_bins.find((b) => b.bin_id === selected.binId) ?? null
      : null;
  const selectedPhysDetail =
    selected?.kind === "physical" ? data.binDetails[selected.binId] ?? null : null;
  const selectedQueueItem = selected
    ? sim.unified_queue.find((q) => q.bin_id === selected.binId) ?? null
    : null;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Compact Simulation Toolbar */}
      <div className="card" style={{ padding: "12px 16px" }}>
        <div className="card-header" style={{ marginBottom: 0 }}>
          <div className="controls-row">
            <button
              className={sim.running ? "btn btn-sm" : "btn btn-success btn-sm"}
              disabled={busy || sim.running}
              onClick={() => runAction(() => api.startSimulation(), "Simulation started")}
            >
              <Play size={14} /> Start
            </button>
            <button
              className="btn btn-sm"
              disabled={busy || !sim.running}
              onClick={() => runAction(() => api.pauseSimulation(), "Simulation paused")}
            >
              <Pause size={14} /> Pause
            </button>
            <button
              className="btn btn-sm"
              disabled={busy}
              onClick={() =>
                runAction(
                  () => api.resetSimulation(),
                  "Simulated bins and fleet reset (physical data untouched)"
                )
              }
            >
              <RotateCcw size={14} /> Reset
            </button>
            <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13 }}>
              Speed:
              <select
                value={String(sim.speed)}
                disabled={busy}
                onChange={(e) =>
                  runAction(() =>
                    api.updateSimulationSettings({ speed: Number(e.target.value) })
                  )
                }
              >
                <option value="0.5">0.5x</option>
                <option value="1">1x</option>
                <option value="2">2x</option>
                <option value="5">5x</option>
              </select>
            </label>
            <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13 }}>
              <input
                type="checkbox"
                checked={sim.auto_dispatch}
                disabled={busy}
                onChange={(e) =>
                  runAction(() =>
                    api.updateSimulationSettings({ auto_dispatch: e.target.checked })
                  )
                }
              />
              Auto-dispatch
            </label>
          </div>
          <span className={sim.running ? "badge badge-green" : "badge badge-grey"}>
            {sim.running ? `Running • Step ${sim.tick_count}` : `Paused • Step ${sim.tick_count}`}
          </span>
        </div>
        {actionMsg && (
          <div style={{ marginTop: 8, fontSize: 12.5, color: "var(--green)" }}>{actionMsg}</div>
        )}
        {actionErr && (
          <div style={{ marginTop: 8, fontSize: 12.5, color: "var(--red)" }}>{actionErr}</div>
        )}
      </div>

      {/* Dominant Map + Compact Bin Inspector */}
      <div className="twin-layout">
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Smart City Digital Twin</h2>
              <p className="card-subtitle">
                Illustrative city network with 2 physical bins, 8 simulated bins, 2 simulated trucks, and Dijkstra routing
              </p>
            </div>
            <button
              className="btn btn-primary btn-sm"
              disabled={busy}
              onClick={() =>
                runAction(
                  () => api.dispatchTruck({}),
                  "Dispatched available truck to highest-priority eligible bin"
                )
              }
            >
              <Send size={13} /> Dispatch Next Eligible
            </button>
          </div>
          <CityTwinMap
            simulation={sim}
            physicalBins={data.bins}
            binDetails={data.binDetails}
            selected={selected}
            onSelect={setSelected}
          />
        </div>

        {/* Bin Interaction Panel */}
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">
                {selected ? `Selected: ${selected.binId}` : "Select a Bin"}
              </h2>
              <p className="card-subtitle">
                {selected?.kind === "physical"
                  ? "Physical ESP32 Node (Read-only)"
                  : "Simulated Digital Twin Bin"}
              </p>
            </div>
            {selected && (
              <span
                className={
                  selected.kind === "physical" ? "badge badge-blue" : "badge badge-grey"
                }
              >
                {selected.kind === "physical" ? "Physical" : "Simulated"}
              </span>
            )}
          </div>

          {selectedSimBin && (
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div className="kv-grid">
                <div className="kv-item">
                  <div className="kv-label">Fill percentage</div>
                  <div className="kv-val">{selectedSimBin.fill_percent.toFixed(1)}%</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Gas response</div>
                  <div className="kv-val">
                    {selectedSimBin.gas_relative_percent.toFixed(1)}%
                  </div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Temperature</div>
                  <div className="kv-val">{selectedSimBin.temperature_c.toFixed(1)} °C</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Collection status</div>
                  <div className="kv-val" style={{ fontSize: 13 }}>
                    {formatCollectionStatus(selectedQueueItem?.collection_status)}
                  </div>
                </div>
              </div>

              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                <RiskBadge level={selectedSimBin.risk_level} />
                <PriorityBadge
                  level={selectedSimBin.priority_level}
                  score={selectedSimBin.priority_score}
                />
              </div>

              <div
                style={{
                  borderTop: "1px solid var(--border)",
                  paddingTop: 10,
                  display: "flex",
                  flexDirection: "column",
                  gap: 8,
                }}
              >
                <div style={{ fontSize: 12.5, fontWeight: 700 }}>
                  Simulated Bin Controls
                </div>
                <label style={{ fontSize: 12 }}>
                  Fill % ({selectedSimBin.fill_percent.toFixed(0)}%)
                  <input
                    type="range"
                    min={0}
                    max={100}
                    value={Math.round(selectedSimBin.fill_percent)}
                    disabled={busy}
                    style={{ width: "100%" }}
                    onChange={(e) =>
                      runAction(() =>
                        api.updateSimulatedBin(selectedSimBin.bin_id, {
                          fill_percent: Number(e.target.value),
                        })
                      )
                    }
                  />
                </label>
                <label style={{ fontSize: 12 }}>
                  Gas response ({selectedSimBin.gas_relative_percent.toFixed(0)}%)
                  <input
                    type="range"
                    min={0}
                    max={100}
                    value={Math.round(selectedSimBin.gas_relative_percent)}
                    disabled={busy}
                    style={{ width: "100%" }}
                    onChange={(e) =>
                      runAction(() =>
                        api.updateSimulatedBin(selectedSimBin.bin_id, {
                          gas_relative_percent: Number(e.target.value),
                        })
                      )
                    }
                  />
                </label>
                <div className="controls-row">
                  <button
                    className="btn btn-danger btn-sm"
                    disabled={busy}
                    onClick={() =>
                      runAction(
                        () =>
                          api.updateSimulatedBin(selectedSimBin.bin_id, {
                            trigger_high_risk: true,
                          }),
                        `Triggered high-risk state on ${selectedSimBin.bin_id}`
                      )
                    }
                  >
                    <Zap size={13} /> Trigger High Risk
                  </button>
                  <button
                    className="btn btn-primary btn-sm"
                    disabled={busy}
                    onClick={() =>
                      runAction(
                        () => api.dispatchTruck({ bin_id: selectedSimBin.bin_id }),
                        `Dispatched truck to ${selectedSimBin.bin_id}`
                      )
                    }
                  >
                    <Send size={13} /> Dispatch
                  </button>
                </div>
              </div>
            </div>
          )}

          {selectedPhysDetail && (
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div className="kv-grid">
                <div className="kv-item">
                  <div className="kv-label">Fill percentage</div>
                  <div className="kv-val">
                    {formatNullableNumber(selectedPhysDetail.latest_telemetry?.fill_percent, "%")}
                  </div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Collection status</div>
                  <div className="kv-val" style={{ fontSize: 13 }}>
                    {formatCollectionStatus(selectedQueueItem?.collection_status)}
                  </div>
                </div>
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <span
                  className={
                    selectedPhysDetail.status === "online"
                      ? "badge badge-green"
                      : "badge badge-grey"
                  }
                >
                  {selectedPhysDetail.status === "online" ? "Online" : "Offline"}
                </span>
                <RiskBadge level={selectedPhysDetail.risk?.risk_level} />
                <PriorityBadge
                  level={selectedPhysDetail.priority?.priority_level}
                  score={selectedPhysDetail.priority?.priority_score}
                />
              </div>
              <button
                className="btn btn-primary btn-sm"
                disabled={busy || !selectedQueueItem?.eligible_for_dispatch}
                onClick={() =>
                  runAction(
                    () => api.dispatchTruck({ bin_id: selectedPhysDetail.bin_id }),
                    `Dispatched simulated truck to ${selectedPhysDetail.bin_id}`
                  )
                }
              >
                <Send size={13} /> Manual Dispatch to Physical Bin
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Collection Fleet + Live Activity Log */}
      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Simulated Collection Fleet</h2>
              <p className="card-subtitle">All truck operations below are simulated</p>
            </div>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            {sim.trucks.map((truck) => {
              const pct = truck.capacity > 0 ? (truck.current_load / truck.capacity) * 100 : 0;
              return (
                <div
                  key={truck.truck_id}
                  style={{
                    padding: 12,
                    borderRadius: 8,
                    border: "1px solid var(--border)",
                    background: "var(--surface-subtle)",
                  }}
                >
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 8,
                    }}
                  >
                    <strong style={{ display: "flex", alignItems: "center", gap: 6 }}>
                      <Truck size={15} /> {truck.truck_id}
                    </strong>
                    <span
                      className={
                        truck.state === "IDLE"
                          ? "badge badge-green"
                          : truck.state === "AWAITING_MANUAL_COLLECTION"
                          ? "badge badge-amber"
                          : "badge badge-blue"
                      }
                    >
                      {formatTruckState(truck.state)}
                    </span>
                  </div>
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      fontSize: 12.5,
                      marginTop: 6,
                      color: "var(--text-muted)",
                    }}
                  >
                    <span>Destination: {truck.assigned_bin_id ?? "Depot / Standby"}</span>
                    <span>Collections: {truck.collection_count}</span>
                  </div>
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      fontSize: 12,
                      marginTop: 6,
                    }}
                  >
                    <span>Load: {truck.current_load.toFixed(1)} / {truck.capacity.toFixed(0)}</span>
                    <span>{pct.toFixed(0)}%</span>
                  </div>
                  <div className="progress-track">
                    <div className="progress-fill" style={{ width: `${Math.min(100, pct)}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Collection Activity Log</h2>
              <p className="card-subtitle">Simulated dispatch, arrival, and collection events</p>
            </div>
          </div>
          {activityItems.length === 0 ? (
            <div className="empty-state">No collection activity recorded yet.</div>
          ) : (
            <div className="activity-log">
              {activityItems.map((item) => (
                <div className="activity-item" key={item.id}>
                  <span>{item.text}</span>
                  <span style={{ color: "var(--text-muted)", whiteSpace: "nowrap", fontSize: 11.5 }}>
                    {item.time}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Collection Event History (with physical confirmation control) */}
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Collection Event History</h2>
            <p className="card-subtitle">
              Physical collections require manual confirmation or 3 consecutive real telemetry drops
            </p>
          </div>
        </div>
        {data.events.length === 0 ? (
          <div className="empty-state">No collection events recorded yet.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Event</th>
                  <th>Bin</th>
                  <th>Type</th>
                  <th>Truck (Sim)</th>
                  <th>Fill Before → After</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {data.events.slice(0, 12).map((ev) => (
                  <tr key={ev.id}>
                    <td>#{ev.id}</td>
                    <td>
                      <strong>{ev.bin_id}</strong>
                    </td>
                    <td>
                      <span
                        className={
                          ev.bin_type === "physical" ? "badge badge-blue" : "badge badge-grey"
                        }
                      >
                        {ev.bin_type === "physical" ? "Physical" : "Simulated"}
                      </span>
                    </td>
                    <td>{ev.truck_id}</td>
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
                        {formatCollectionStatus(ev.status)}
                      </span>
                    </td>
                    <td>
                      {ev.bin_type === "physical" &&
                      ev.status === "awaiting_manual_collection" ? (
                        <button
                          className="btn btn-success btn-sm"
                          disabled={busy}
                          onClick={() =>
                            runAction(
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
