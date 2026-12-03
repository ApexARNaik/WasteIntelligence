import { useState } from "react";
import { Pause, Play, RotateCcw } from "lucide-react";
import { api } from "../api/client";
import type { DashboardSnapshot } from "../hooks/useDashboardData";
import { formatNullableNumber, formatTimestamp } from "../utils/format";

interface SettingsPageProps {
  data: DashboardSnapshot;
  onRefresh: () => Promise<void>;
}

export function SettingsPage({ data, onRefresh }: SettingsPageProps) {
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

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
        {/* 1. Sensor Calibration */}
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Sensor Calibration</h2>
              <p className="card-subtitle">
                Clean-air ADC baselines and ultrasonic reference distances per physical bin
              </p>
            </div>
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Bin</th>
                  <th>MQ Sensor</th>
                  <th>Clean-Air Baseline</th>
                  <th>Ultrasonic Empty / Full</th>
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
                        {cal?.mq_type ?? b.mq_type ?? "Not reported"}
                        {!cal?.mq_type_confirmed && (
                          <div style={{ fontSize: 11, color: "var(--amber)" }}>
                            Sensor type not confirmed
                          </div>
                        )}
                      </td>
                      <td>
                        {cal?.baseline_adc
                          ? `${cal.baseline_adc} ADC (dir ${cal.direction > 0 ? "+1" : "-1"})`
                          : "Calibration required"}
                      </td>
                      <td style={{ fontSize: 12 }}>
                        {formatNullableNumber(cal?.empty_distance_cm, " cm")} /{" "}
                        {formatNullableNumber(cal?.full_distance_cm, " cm")}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div style={{ marginTop: 10, fontSize: 12, color: "var(--text-muted)" }}>
            Run <code>scripts/calibrate_bin.py</code> with stable clean-air readings to record a
            hardware baseline.
          </div>
        </div>

        {/* 2. System Information */}
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">System Information</h2>
              <p className="card-subtitle">Backend, MQTT broker, database, and telemetry status</p>
            </div>
          </div>

          <div className="kv-grid">
            <div className="kv-item">
              <div className="kv-label">Backend &amp; Version</div>
              <div className="kv-val" style={{ fontSize: 14 }}>
                {data.health ? `Online (v${data.health.version})` : "Disconnected"}
              </div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Database (SQLite)</div>
              <div className="kv-val" style={{ fontSize: 14 }}>
                {data.health?.database_connected ? "Connected" : "Disconnected"}
              </div>
            </div>
            <div className="kv-item">
              <div className="kv-label">MQTT Broker</div>
              <div className="kv-val" style={{ fontSize: 14 }}>
                {data.health?.mqtt_connected
                  ? "Connected"
                  : data.health?.mqtt_enabled
                  ? "Disconnected"
                  : "Disabled"}
              </div>
            </div>
            <div className="kv-item">
              <div className="kv-label">MQTT Topic &amp; Timeout</div>
              <div className="kv-val" style={{ fontSize: 13 }}>
                waste/bins/telemetry • 35s offline timeout
              </div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Registered Physical Bins</div>
              <div className="kv-val" style={{ fontSize: 14 }}>
                {data.bins.map((b) => b.bin_id).join(", ") || "None"}
              </div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Sensor readings received</div>
              <div className="kv-val" style={{ fontSize: 14 }}>
                {data.overviewStats?.total_telemetry_records ?? 0} (Latest:{" "}
                {formatTimestamp(data.health?.latest_ingested_at)})
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="grid-2">
        {/* 3. Risk and Collection Configuration */}
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">
                Risk &amp; Collection Configuration {cfg ? `(v${cfg.version})` : ""}
              </h2>
              <p className="card-subtitle">
                Prototype thresholds &amp; priority weights from configs/risk_config.yaml
              </p>
            </div>
          </div>

          {cfg ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Parameter</th>
                      <th>Medium</th>
                      <th>High</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>Fill percentage</td>
                      <td>{cfg.thresholds.fill_percent.medium}%</td>
                      <td>{cfg.thresholds.fill_percent.high}%</td>
                    </tr>
                    <tr>
                      <td>Gas response</td>
                      <td>{cfg.thresholds.gas_relative_percent.medium}%</td>
                      <td>{cfg.thresholds.gas_relative_percent.high}%</td>
                    </tr>
                    <tr>
                      <td>Temperature</td>
                      <td>{cfg.thresholds.temperature_c.medium} °C</td>
                      <td>{cfg.thresholds.temperature_c.high} °C</td>
                    </tr>
                    <tr>
                      <td>Humidity</td>
                      <td>{cfg.thresholds.humidity.medium}%</td>
                      <td>{cfg.thresholds.humidity.high}%</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className="kv-grid">
                <div className="kv-item">
                  <div className="kv-label">Collection priority weights</div>
                  <div className="kv-val" style={{ fontSize: 13 }}>
                    Fill {(cfg.priority_weights.fill * 100).toFixed(0)}% • Gas{" "}
                    {(cfg.priority_weights.gas * 100).toFixed(0)}% • Temp{" "}
                    {(cfg.priority_weights.temperature * 100).toFixed(0)}% • Hum{" "}
                    {(cfg.priority_weights.humidity * 100).toFixed(0)}%
                  </div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Collection priority thresholds</div>
                  <div className="kv-val" style={{ fontSize: 13 }}>
                    Medium ≥ {cfg.priority_thresholds.medium} • High ≥{" "}
                    {cfg.priority_thresholds.high}
                  </div>
                </div>
              </div>
            </div>
          ) : (
            <div className="empty-state">Configuration unavailable.</div>
          )}
        </div>

        {/* 4. Simulation Configuration */}
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Simulation Configuration</h2>
              <p className="card-subtitle">
                Isolated virtual city parameters (never modifies real telemetry)
              </p>
            </div>
          </div>

          {sim ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <div className="kv-grid">
                <div className="kv-item">
                  <div className="kv-label">Simulation Speed</div>
                  <div className="kv-val">{sim.speed}x</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Truck Capacity</div>
                  <div className="kv-val">
                    {sim.trucks[0]?.capacity.toFixed(0) ?? "200"} units
                  </div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Seed</div>
                  <div className="kv-val">{sim.seed}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Automatic Dispatch</div>
                  <div className="kv-val">
                    {sim.auto_dispatch ? "Enabled" : "Disabled"}
                  </div>
                </div>
              </div>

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
                    act(
                      () => api.resetSimulation(),
                      "Simulated environment reset (physical data preserved)"
                    )
                  }
                >
                  <RotateCcw size={13} /> Reset Simulation
                </button>
                <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13 }}>
                  <input
                    type="checkbox"
                    checked={sim.auto_dispatch}
                    disabled={busy}
                    onChange={(e) =>
                      act(
                        () =>
                          api.updateSimulationSettings({ auto_dispatch: e.target.checked }),
                        `Auto-dispatch ${e.target.checked ? "enabled" : "disabled"}`
                      )
                    }
                  />
                  Auto-dispatch
                </label>
              </div>
            </div>
          ) : (
            <div className="empty-state">Simulation configuration unavailable.</div>
          )}
        </div>
      </div>
    </div>
  );
}
