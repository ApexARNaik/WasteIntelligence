import { useState } from "react";
import { Pause, Play, RotateCcw, Send } from "lucide-react";
import { api } from "../api/client";
import type { DashboardSnapshot } from "../hooks/useDashboardData";

interface SettingsPageProps {
  data: DashboardSnapshot;
  onRefresh: () => Promise<void>;
}

export function SettingsPage({ data, onRefresh }: SettingsPageProps) {
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [dispatchBin, setDispatchBin] = useState<string>("");

  const sim = data.simulation;
  const cfg = data.riskConfig;

  async function act(fn: () => Promise<unknown>, msg: string) {
    setBusy(true);
    setFeedback(null);
    try {
      await fn();
      await onRefresh();
      setFeedback(msg);
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Operation failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {feedback && <div className="banner banner-info">{feedback}</div>}

      <div className="grid-2">
        {/* Simulation & Dispatch Controls */}
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Simulation & Dispatch Controls</h2>
              <p className="card-subtitle">
                Demonstration mode runs locally without hardware; physical offline bins remain offline
              </p>
            </div>
          </div>

          {sim ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <div className="controls-row">
                <button
                  className="btn btn-success btn-sm"
                  disabled={busy || sim.running}
                  onClick={() => act(() => api.startSimulation(), "Simulation started")}
                >
                  <Play size={13} /> Start
                </button>
                <button
                  className="btn btn-sm"
                  disabled={busy || !sim.running}
                  onClick={() => act(() => api.pauseSimulation(), "Simulation paused")}
                >
                  <Pause size={13} /> Pause
                </button>
                <button
                  className="btn btn-sm"
                  disabled={busy}
                  onClick={() =>
                    act(() => api.resetSimulation(), "Reset simulated entities only")
                  }
                >
                  <RotateCcw size={13} /> Reset
                </button>
              </div>

              <label style={{ fontSize: 13, display: "flex", alignItems: "center", gap: 8 }}>
                Simulation Speed:
                <select
                  value={String(sim.speed)}
                  disabled={busy}
                  onChange={(e) =>
                    act(
                      () => api.updateSimulationSettings({ speed: Number(e.target.value) }),
                      `Simulation speed updated to ${e.target.value}x`
                    )
                  }
                >
                  <option value="0.5">0.5x</option>
                  <option value="1">1x</option>
                  <option value="2">2x</option>
                  <option value="5">5x</option>
                </select>
              </label>

              <label style={{ fontSize: 13, display: "flex", alignItems: "center", gap: 8 }}>
                <input
                  type="checkbox"
                  checked={sim.auto_dispatch}
                  disabled={busy}
                  onChange={(e) =>
                    act(
                      () => api.updateSimulationSettings({ auto_dispatch: e.target.checked }),
                      `Automatic dispatch ${e.target.checked ? "enabled" : "disabled"}`
                    )
                  }
                />
                Automatic Truck Dispatch
              </label>

              <div
                style={{
                  borderTop: "1px solid var(--border)",
                  paddingTop: 12,
                  display: "flex",
                  gap: 8,
                  alignItems: "center",
                  flexWrap: "wrap",
                }}
              >
                <select
                  value={dispatchBin}
                  onChange={(e) => setDispatchBin(e.target.value)}
                >
                  <option value="">Highest-Priority Eligible Bin</option>
                  {sim.unified_queue
                    .filter((q) => q.eligible_for_dispatch)
                    .map((q) => (
                      <option key={q.bin_id} value={q.bin_id}>
                        {q.bin_id} ({q.bin_type})
                      </option>
                    ))}
                </select>
                <button
                  className="btn btn-primary btn-sm"
                  disabled={busy}
                  onClick={() =>
                    act(
                      () =>
                        api.dispatchTruck(dispatchBin ? { bin_id: dispatchBin } : {}),
                      `Manual dispatch triggered`
                    )
                  }
                >
                  <Send size={13} /> Manual Truck Dispatch
                </button>
              </div>
            </div>
          ) : (
            <div className="empty-state">Simulation state unavailable.</div>
          )}
        </div>

        {/* Connection & Physical Calibration Status */}
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">System Connectivity & Calibration</h2>
              <p className="card-subtitle">Backend, SQLite, MQTT, and physical sensor status</p>
            </div>
          </div>

          <div className="kv-grid" style={{ marginBottom: 14 }}>
            <div className="kv-item">
              <div className="kv-label">FastAPI / SQLite</div>
              <div className="kv-val">
                {data.health?.database_connected ? "Connected" : "Disconnected"} (v
                {data.health?.version ?? "—"})
              </div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Mosquitto MQTT</div>
              <div className="kv-val">
                {data.health?.mqtt_connected
                  ? "Connected"
                  : data.health?.mqtt_enabled
                  ? "Disconnected (Degraded)"
                  : "Disabled"}
              </div>
            </div>
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Physical Bin</th>
                  <th>MQ Sensor</th>
                  <th>Baseline ADC</th>
                  <th>Direction</th>
                </tr>
              </thead>
              <tbody>
                {data.bins.map((b) => {
                  const cal = data.calibrations[b.bin_id];
                  return (
                    <tr key={b.bin_id}>
                      <td>
                        <strong>{b.bin_id}</strong>
                      </td>
                      <td>
                        {cal?.mq_type ?? b.mq_type ?? "Unconfirmed"}{" "}
                        {!cal?.mq_type_confirmed && (
                          <span className="badge badge-amber">Unconfirmed</span>
                        )}
                      </td>
                      <td>{cal?.baseline_adc ?? "Not Calibrated"}</td>
                      <td>{cal ? (cal.direction > 0 ? "+1" : "-1") : "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Prototype Risk & Priority Weights Display */}
      {cfg && (
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">
                Experimental Risk Thresholds & Priority Weights (Config v{cfg.version})
              </h2>
              <p className="card-subtitle">
                Prototype thresholds from configs/risk_config.yaml — not scientifically validated exposure limits
              </p>
            </div>
          </div>

          <div className="grid-2">
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Parameter</th>
                    <th>Medium Threshold</th>
                    <th>High Threshold</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>Fill Level (%)</td>
                    <td>{cfg.thresholds.fill_percent.medium}%</td>
                    <td>{cfg.thresholds.fill_percent.high}%</td>
                  </tr>
                  <tr>
                    <td>Normalized Gas Response (%)</td>
                    <td>{cfg.thresholds.gas_relative_percent.medium}%</td>
                    <td>{cfg.thresholds.gas_relative_percent.high}%</td>
                  </tr>
                  <tr>
                    <td>Temperature (°C)</td>
                    <td>{cfg.thresholds.temperature_c.medium} °C</td>
                    <td>{cfg.thresholds.temperature_c.high} °C</td>
                  </tr>
                  <tr>
                    <td>Humidity (%)</td>
                    <td>{cfg.thresholds.humidity.medium}%</td>
                    <td>{cfg.thresholds.humidity.high}%</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div className="kv-grid">
              <div className="kv-item">
                <div className="kv-label">Fill Weight</div>
                <div className="kv-val">{(cfg.priority_weights.fill * 100).toFixed(0)}%</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Gas Weight</div>
                <div className="kv-val">{(cfg.priority_weights.gas * 100).toFixed(0)}%</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Temperature Weight</div>
                <div className="kv-val">{(cfg.priority_weights.temperature * 100).toFixed(0)}%</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Humidity Weight</div>
                <div className="kv-val">{(cfg.priority_weights.humidity * 100).toFixed(0)}%</div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
