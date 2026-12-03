import { useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api/client";
import type { DashboardSnapshot } from "../hooks/useDashboardData";
import type { TelemetryOut } from "../types/api";

interface AnalyticsMLPageProps {
  data: DashboardSnapshot;
}

type RangeKey = "1h" | "24h" | "7d" | "all";

export function AnalyticsMLPage({ data }: AnalyticsMLPageProps) {
  const [selectedBin, setSelectedBin] = useState<string>("BIN_01");
  const [range, setRange] = useState<RangeKey>("24h");
  const [history, setHistory] = useState<TelemetryOut[]>([]);
  const [loadingHist, setLoadingHist] = useState(false);
  const [histError, setHistError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoadingHist(true);
      setHistError(null);
      try {
        let start: string | undefined;
        const now = Date.now();
        if (range === "1h") start = new Date(now - 3600 * 1000).toISOString();
        if (range === "24h") start = new Date(now - 24 * 3600 * 1000).toISOString();
        if (range === "7d") start = new Date(now - 7 * 24 * 3600 * 1000).toISOString();

        const res = await api.getBinHistory(selectedBin, { start, limit: 200 });
        if (!cancelled) {
          setHistory([...res.items].reverse());
        }
      } catch (err) {
        if (!cancelled) {
          setHistError(err instanceof Error ? err.message : "Failed to load history");
        }
      } finally {
        if (!cancelled) setLoadingHist(false);
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, [selectedBin, range, data.overviewStats?.total_telemetry_records]);

  const chartData = useMemo(
    () =>
      history.map((item) => ({
        time: new Date(item.ingested_at).toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        }),
        fill_percent: item.fill_percent,
        gas_raw: item.gas_raw,
        gas_relative_percent: item.gas_relative_percent,
        temperature_c: item.temperature_c,
        humidity: item.humidity,
        rssi_dbm: item.rssi_dbm,
        snr_db: item.snr_db,
      })),
    [history]
  );

  const loraData = useMemo(
    () => chartData.filter((d) => d.rssi_dbm !== null || d.snr_db !== null),
    [chartData]
  );

  const commChartData = useMemo(
    () =>
      (data.commStats?.per_bin ?? []).map((b) => ({
        bin_id: b.bin_id,
        WiFi: b.wifi_packets,
        LoRa: b.lora_packets,
      })),
    [data.commStats]
  );

  const ml = data.mlStatus;
  const mlComparisonData = useMemo(() => {
    const models = ml?.metrics_summary?.models;
    if (!models) return [];
    return Object.entries(models).map(([name, m]) => ({
      model: name === "random_forest" ? "Random Forest" : "ANN (MLP)",
      Accuracy: Number((m.accuracy * 100).toFixed(1)),
      Precision: Number((m.precision_macro * 100).toFixed(1)),
      Recall: Number((m.recall_macro * 100).toFixed(1)),
      MacroF1: Number((m.macro_f1 * 100).toFixed(1)),
    }));
  }, [ml]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {/* Telemetry History Controls */}
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Physical Telemetry Analytics</h2>
            <p className="card-subtitle">
              Real SQLite sensor history (synthetic packets excluded; empty states never fabricated)
            </p>
          </div>
          <div className="controls-row">
            <select value={selectedBin} onChange={(e) => setSelectedBin(e.target.value)}>
              {data.bins.map((b) => (
                <option key={b.bin_id} value={b.bin_id}>
                  {b.bin_id} ({b.name})
                </option>
              ))}
            </select>
            <select value={range} onChange={(e) => setRange(e.target.value as RangeKey)}>
              <option value="1h">Last 1 Hour</option>
              <option value="24h">Last 24 Hours</option>
              <option value="7d">Last 7 Days</option>
              <option value="all">All Recorded History</option>
            </select>
          </div>
        </div>

        {histError && <div className="banner banner-error">{histError}</div>}

        {loadingHist ? (
          <div className="empty-state">Loading telemetry history...</div>
        ) : chartData.length === 0 ? (
          <div className="empty-state">
            No real telemetry recorded for {selectedBin} in this time window.
          </div>
        ) : (
          <div className="grid-2">
            <div>
              <h3 style={{ fontSize: 13.5, margin: "0 0 8px" }}>Fill Percentage Over Time (%)</h3>
              <ResponsiveContainer width="100%" height={220}>
                <LineChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="time" fontSize={11} />
                  <YAxis domain={[0, 100]} fontSize={11} />
                  <Tooltip />
                  <Line type="monotone" dataKey="fill_percent" name="Fill %" stroke="#2563eb" dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>

            <div>
              <h3 style={{ fontSize: 13.5, margin: "0 0 8px" }}>Gas Raw ADC & Normalized Gas (%)</h3>
              <ResponsiveContainer width="100%" height={220}>
                <LineChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="time" fontSize={11} />
                  <YAxis yAxisId="left" fontSize={11} />
                  <YAxis yAxisId="right" orientation="right" fontSize={11} />
                  <Tooltip />
                  <Legend />
                  <Line yAxisId="left" type="monotone" dataKey="gas_raw" name="Gas ADC" stroke="#d97706" dot={false} />
                  <Line yAxisId="right" type="monotone" dataKey="gas_relative_percent" name="Normalized %" stroke="#dc2626" dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>

            <div>
              <h3 style={{ fontSize: 13.5, margin: "0 0 8px" }}>Temperature (°C) & Humidity (%)</h3>
              <ResponsiveContainer width="100%" height={220}>
                <LineChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="time" fontSize={11} />
                  <YAxis fontSize={11} />
                  <Tooltip />
                  <Legend />
                  <Line type="monotone" dataKey="temperature_c" name="Temp (°C)" stroke="#dc2626" dot={false} />
                  <Line type="monotone" dataKey="humidity" name="Humidity (%)" stroke="#16a34a" dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>

            <div>
              <h3 style={{ fontSize: 13.5, margin: "0 0 8px" }}>LoRa Signal (RSSI dBm & SNR dB)</h3>
              {loraData.length === 0 ? (
                <div className="empty-state">No LoRa packets in this time window.</div>
              ) : (
                <ResponsiveContainer width="100%" height={220}>
                  <LineChart data={loraData}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="time" fontSize={11} />
                    <YAxis fontSize={11} />
                    <Tooltip />
                    <Legend />
                    <Line type="monotone" dataKey="rssi_dbm" name="RSSI (dBm)" stroke="#7c3aed" dot={false} />
                    <Line type="monotone" dataKey="snr_db" name="SNR (dB)" stroke="#0284c7" dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Communication Packet Counts */}
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Received Packet Counts (Wi-Fi vs LoRa)</h2>
            <p className="card-subtitle">
              Counts represent received packets only (not packet delivery ratios without TX counters)
            </p>
          </div>
        </div>
        {commChartData.length === 0 ? (
          <div className="empty-state">No communication statistics available.</div>
        ) : (
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={commChartData}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="bin_id" fontSize={12} />
              <YAxis allowDecimals={false} fontSize={12} />
              <Tooltip />
              <Legend />
              <Bar dataKey="WiFi" fill="#2563eb" />
              <Bar dataKey="LoRa" fill="#7c3aed" />
            </BarChart>
          </ResponsiveContainer>
        )}
      </div>

      {/* Supplementary ML Models Section */}
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Supplementary ML Model Evaluation (Random Forest vs ANN)</h2>
            <p className="card-subtitle">
              Optional academic comparison; operational risk and priority use deterministic threshold rules
            </p>
          </div>
          <div className="controls-row">
            <span className={ml?.real_models_available ? "badge badge-green" : "badge badge-grey"}>
              Real Models: {ml?.real_models_available ? "Trained" : "Not Trained"}
            </span>
            <span className={ml?.demo_models_available ? "badge badge-amber" : "badge badge-grey"}>
              Demo Models: {ml?.demo_models_available ? "Available" : "None"}
            </span>
          </div>
        </div>

        <div className="banner banner-info" style={{ marginBottom: 14 }}>
          {ml?.limitation_note ??
            "ML models are trained against threshold-derived labels and measure agreement with prototype threshold rules, not real-world biological decomposition accuracy."}
        </div>

        {!ml || ml.active_model_scope === "none" || !ml.metrics_summary ? (
          <div className="empty-state">
            <strong>No model trained yet.</strong> Real calibrated dataset collection is required
            before training real models (<code>python -m ml.train --mode real</code>), or you may run
            the isolated demonstration script (<code>python -m ml.train --mode demo</code>).
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            {ml.active_model_scope === "demo" && (
              <div className="banner banner-warn">
                <strong>Synthetic Demonstration Results:</strong> The metrics below were
                generated from an isolated synthetic demonstration dataset (not real sensor
                measurements) and do not validate real-world performance.
              </div>
            )}
            <div style={{ fontSize: 13 }}>
              Active evaluation scope:{" "}
              <span
                className={
                  ml.active_model_scope === "real" ? "badge badge-green" : "badge badge-amber"
                }
              >
                {ml.active_model_scope === "real"
                  ? "REAL CALIBRATED DATASET"
                  : "SYNTHETIC DEMONSTRATION DATASET"}
              </span>{" "}
              (Train: {ml.metrics_summary.train_samples} • Test: {ml.metrics_summary.test_samples})
            </div>

            <div className="grid-2">
              <ResponsiveContainer width="100%" height={230}>
                <BarChart data={mlComparisonData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="model" />
                  <YAxis domain={[0, 100]} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="Accuracy" fill="#2563eb" />
                  <Bar dataKey="Precision" fill="#16a34a" />
                  <Bar dataKey="Recall" fill="#d97706" />
                  <Bar dataKey="MacroF1" fill="#7c3aed" />
                </BarChart>
              </ResponsiveContainer>

              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Model</th>
                      <th>Accuracy</th>
                      <th>Macro F1</th>
                      <th>Train (s)</th>
                      <th>Infer (s)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(ml.metrics_summary.models).map(([name, m]) => (
                      <tr key={name}>
                        <td>
                          <strong>{name === "random_forest" ? "Random Forest" : "ANN (MLP)"}</strong>
                        </td>
                        <td>{(m.accuracy * 100).toFixed(2)}%</td>
                        <td>{(m.macro_f1 * 100).toFixed(2)}%</td>
                        <td>{m.training_time_seconds.toFixed(4)}</td>
                        <td>{m.inference_time_seconds.toFixed(5)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Confusion Matrices */}
            <div className="grid-2">
              {Object.entries(ml.metrics_summary.models).map(([name, m]) => (
                <div key={`cm-${name}`} className="kv-item">
                  <div className="kv-label" style={{ marginBottom: 6, fontWeight: 700 }}>
                    Confusion Matrix — {name === "random_forest" ? "Random Forest" : "ANN (MLP)"}
                  </div>
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Actual \ Pred</th>
                          {m.confusion_matrix_labels.map((lbl) => (
                            <th key={lbl}>{lbl}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {m.confusion_matrix.map((row, rIdx) => (
                          <tr key={rIdx}>
                            <td>
                              <strong>{m.confusion_matrix_labels[rIdx]}</strong>
                            </td>
                            {row.map((val, cIdx) => (
                              <td key={cIdx}>{val}</td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
