import { useState } from "react";
import { Pause, Play, RotateCcw, Send, Zap } from "lucide-react";
import { api } from "../api/client";
import { CityTwinMap, type SelectedMapBin } from "../components/CityTwinMap";
import { PriorityBadge, RiskBadge } from "../components/StatusBadges";
import { formatNullableNumber, formatTimestamp } from "../utils/format";
import type { DashboardSnapshot } from "../hooks/useDashboardData";

interface DigitalTwinPageProps {
  data: DashboardSnapshot;
  onRefresh: () => Promise<void>;
}

export function DigitalTwinPage({ data, onRefresh }: DigitalTwinPageProps) {
  const [selected, setSelected] = useState<SelectedMapBin | null>({
    kind: "simulated",
    binId: "SIM_06",
  });
  const [busy, setBusy] = useState(false);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);

  const sim = data.simulation;
  if (!sim) {
    return <div className="empty-state">Loading virtual city digital twin...</div>;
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
      setActionErr(err instanceof Error ? err.message : "Action failed");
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

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Simulation Control Bar */}
      <div className="card" style={{ padding: "14px 18px" }}>
        <div className="card-header" style={{ marginBottom: 0 }}>
          <div className="controls-row">
            <button
              className={sim.running ? "btn" : "btn btn-success"}
              disabled={busy || sim.running}
              onClick={() => runAction(() => api.startSimulation(), "Simulation started")}
            >
              <Play size={14} /> Start Simulation
            </button>
            <button
              className="btn"
              disabled={busy || !sim.running}
              onClick={() => runAction(() => api.pauseSimulation(), "Simulation paused")}
            >
              <Pause size={14} /> Pause
            </button>
            <button
              className="btn"
              disabled={busy}
              onClick={() =>
                runAction(
                  () => api.resetSimulation(),
                  "Simulated bins and trucks reset (physical telemetry untouched)"
                )
              }
            >
              <RotateCcw size={14} /> Reset Simulation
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
              Auto-dispatch trucks
            </label>
          </div>
          <div className="controls-row">
            <span className={sim.running ? "badge badge-green" : "badge badge-grey"}>
              {sim.running ? `RUNNING • Tick #${sim.tick_count}` : `PAUSED • Tick #${sim.tick_count}`}
            </span>
          </div>
        </div>
        {actionMsg && (
          <div style={{ marginTop: 8, fontSize: 12.5, color: "var(--green)" }}>{actionMsg}</div>
        )}
        {actionErr && (
          <div style={{ marginTop: 8, fontSize: 12.5, color: "var(--red)" }}>{actionErr}</div>
        )}
      </div>

      {/* Main Split: SVG Map + Inspector */}
      <div className="twin-layout">
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Smart-City Virtual Collection Map</h2>
              <p className="card-subtitle">
                Fictional city road network with 2 physical nodes, 8 simulated bins, 2 trucks, and 1 depot
              </p>
            </div>
          </div>
          <CityTwinMap
            simulation={sim}
            physicalBins={data.bins}
            binDetails={data.binDetails}
            selected={selected}
            onSelect={setSelected}
          />
        </div>

        {/* Selected Bin Detail Panel */}
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">
                {selected ? `Inspector: ${selected.binId}` : "Select a Bin"}
              </h2>
              <p className="card-subtitle">
                {selected?.kind === "physical"
                  ? "Physical ESP32 Node (Read-Only Live Telemetry)"
                  : "Simulated Digital Twin Bin"}
              </p>
            </div>
            {selected && (
              <span
                className={
                  selected.kind === "physical" ? "badge badge-blue" : "badge badge-grey"
                }
              >
                {selected.kind === "physical" ? "PHYSICAL" : "SIMULATED"}
              </span>
            )}
          </div>

          {selectedSimBin && (
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div className="kv-grid">
                <div className="kv-item">
                  <div className="kv-label">Sector</div>
                  <div className="kv-val" style={{ fontSize: 13 }}>
                    {selectedSimBin.sector}
                  </div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Last Collected</div>
                  <div className="kv-val" style={{ fontSize: 12 }}>
                    {formatTimestamp(selectedSimBin.last_collection_at)}
                  </div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Fill Level</div>
                  <div className="kv-val">{selectedSimBin.fill_percent.toFixed(1)}%</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Gas Response</div>
                  <div className="kv-val">
                    {selectedSimBin.gas_relative_percent.toFixed(1)}%
                  </div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Temperature</div>
                  <div className="kv-val">{selectedSimBin.temperature_c.toFixed(1)} °C</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Humidity</div>
                  <div className="kv-val">{selectedSimBin.humidity.toFixed(1)}%</div>
                </div>
              </div>

              <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                <RiskBadge level={selectedSimBin.risk_level} />
                <PriorityBadge
                  level={selectedSimBin.priority_level}
                  score={selectedSimBin.priority_score}
                />
              </div>

              {/* Demonstration controls for simulated bin */}
              <div
                style={{
                  borderTop: "1px solid var(--border)",
                  paddingTop: 12,
                  display: "flex",
                  flexDirection: "column",
                  gap: 10,
                }}
              >
                <div style={{ fontSize: 12.5, fontWeight: 700 }}>
                  Demonstration Controls (Simulated Only)
                </div>

                <label style={{ fontSize: 12.5 }}>
                  Set Fill % ({selectedSimBin.fill_percent.toFixed(0)}%)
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

                <label style={{ fontSize: 12.5 }}>
                  Set Gas Relative % ({selectedSimBin.gas_relative_percent.toFixed(0)}%)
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
                        `Triggered illustrative high-risk state on ${selectedSimBin.bin_id}`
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
                        `Dispatched available truck to ${selectedSimBin.bin_id}`
                      )
                    }
                  >
                    <Send size={13} /> Dispatch Truck
                  </button>
                </div>
              </div>
            </div>
          )}

          {selectedPhysDetail && (
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <span
                  className={
                    selectedPhysDetail.status === "online"
                      ? "badge badge-green"
                      : "badge badge-grey"
                  }
                >
                  {selectedPhysDetail.status.toUpperCase()}
                </span>
                <RiskBadge level={selectedPhysDetail.risk?.risk_level} />
                <PriorityBadge
                  level={selectedPhysDetail.priority?.priority_level}
                  score={selectedPhysDetail.priority?.priority_score}
                />
              </div>

              {selectedPhysDetail.status === "offline" && (
                <div className="banner banner-warn">
                  Physical bin is offline. No fabricated values are shown; any prior values are stale.
                </div>
              )}

              <div className="kv-grid">
                <div className="kv-item">
                  <div className="kv-label">Fill Level</div>
                  <div className="kv-val">
                    {formatNullableNumber(selectedPhysDetail.latest_telemetry?.fill_percent, "%")}
                  </div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Gas ADC / Model</div>
                  <div className="kv-val">
                    {selectedPhysDetail.latest_telemetry?.gas_raw ?? "Unavailable"} (
                    {selectedPhysDetail.mq_type ?? "Unknown"})
                  </div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Temperature</div>
                  <div className="kv-val">
                    {formatNullableNumber(selectedPhysDetail.latest_telemetry?.temperature_c, " °C")}
                  </div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Last Seen</div>
                  <div className="kv-val" style={{ fontSize: 12 }}>
                    {formatTimestamp(selectedPhysDetail.last_seen_at)}
                  </div>
                </div>
              </div>

              <button
                className="btn btn-primary btn-sm"
                disabled={busy || selectedPhysDetail.status === "offline"}
                onClick={() =>
                  runAction(
                    () => api.dispatchTruck({ bin_id: selectedPhysDetail.bin_id }),
                    `Dispatched truck to ${selectedPhysDetail.bin_id} (awaits manual confirmation on arrival)`
                  )
                }
              >
                <Send size={13} /> Dispatch Truck to Physical Bin
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
