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
import { formatNullableNumber, formatTimestamp } from "../utils/format";

interface AnalyticsPageProps {
  data: DashboardSnapshot;
}

type AnalyticsTab = "sensors" | "communication" | "intelligence";
type RangeKey = "1h" | "24h" | "7d" | "all";

export function AnalyticsPage({ data }: AnalyticsPageProps) {
  const [subTab, setSubTab] = useState<AnalyticsTab>("sensors");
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

  const queue = useMemo(() => data.simulation?.unified_queue ?? [], [data.simulation]);
  const riskDistData = useMemo(
    () => [
      {
        category: "Low",
        Physical: data.riskStats?.low_risk_bins ?? 0,
        Simulated: queue.filter((q) => q.bin_type === "simulated" && q.risk_level === "LOW")
          .length,
      },
      {
        category: "Medium",
        Physical: data.riskStats?.medium_risk_bins ?? 0,
        Simulated: queue.filter((q) => q.bin_type === "simulated" && q.risk_level === "MEDIUM")
          .length,
      },
      {
        category: "High",
        Physical: data.riskStats?.high_risk_bins ?? 0,
        Simulated: queue.filter((q) => q.bin_type === "simulated" && q.risk_level === "HIGH")
          .length,
      },
      {
        category: "Unknown",
        Physical: data.riskStats?.unknown_risk_bins ?? 0,
        Simulated: 0,
      },
    ],
    [data.riskStats, queue]
  );

  const prioDistData = useMemo(
    () => [
      {
        level: "Low",
        Count: queue.filter((q) => q.priority_level === "LOW").length,
      },
      {
        level: "Medium",
        Count: queue.filter((q) => q.priority_level === "MEDIUM").length,
      },
      {
        level: "High",
        Count: queue.filter((q) => q.priority_level === "HIGH").length,
      },
      {
        level: "Not available",
        Count: queue.filter((q) => q.priority_level === "UNAVAILABLE").length,
      },
    ],
    [queue]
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
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Sub-navigation Tabs */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 12,
        }}
      >
        <div className="tab-bar" role="tablist">
          <button
            className={`tab-btn ${subTab === "sensors" ? "active" : ""}`}
            onClick={() => setSubTab("sensors")}
          >
            Sensor Analytics
          </button>
          <button
            className={`tab-btn ${subTab === "communication" ? "active" : ""}`}
            onClick={() => setSubTab("communication")}
          >
            Communication Analytics
          </button>
          <button
            className={`tab-btn ${subTab === "intelligence" ? "active" : ""}`}
            onClick={() => setSubTab("intelligence")}
          >
            Intelligence &amp; ML
          </button>
        </div>

        {(subTab === "sensors" || subTab === "communication") && (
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
        )}
      </div>

      {/* A. Sensor Analytics */}
      {subTab === "sensors" && (
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Physical Sensor History — {selectedBin}</h2>
              <p className="card-subtitle">
                Measured telemetry from SQLite (synthetic records excluded)
              </p>
            </div>
          </div>

          {histError && <div className="banner banner-error">{histError}</div>}

          {loadingHist ? (
            <div className="empty-state">Loading sensor history...</div>
          ) : chartData.length === 0 ? (
            <div className="empty-state">
              No sensor readings received for {selectedBin} in this time range.
            </div>
          ) : (
            <div className="grid-2">
              <div>
                <h3 style={{ fontSize: 13.5, margin: "0 0 8px" }}>Waste Fill Percentage (%)</h3>
                <ResponsiveContainer width="100%" height={230}>
                  <LineChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="time" fontSize={11} />
                    <YAxis domain={[0, 100]} fontSize={11} />
                    <Tooltip />
                    <Line
                      type="monotone"
                      dataKey="fill_percent"
                      name="Fill %"
                      stroke="#2563eb"
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>

              <div>
                <h3 style={{ fontSize: 13.5, margin: "0 0 8px" }}>Gas Sensor Response</h3>
                <ResponsiveContainer width="100%" height={230}>
                  <LineChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="time" fontSize={11} />
                    <YAxis yAxisId="left" fontSize={11} />
                    <YAxis yAxisId="right" orientation="right" fontSize={11} />
                    <Tooltip />
                    <Legend />
                    <Line
                      yAxisId="left"
                      type="monotone"
                      dataKey="gas_raw"
                      name="Raw ADC"
                      stroke="#d97706"
                      dot={false}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="gas_relative_percent"
                      name="Gas response (%)"
                      stroke="#dc2626"
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>

              <div>
                <h3 style={{ fontSize: 13.5, margin: "0 0 8px" }}>Temperature (°C)</h3>
                <ResponsiveContainer width="100%" height={230}>
                  <LineChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="time" fontSize={11} />
                    <YAxis fontSize={11} />
                    <Tooltip />
                    <Line
                      type="monotone"
                      dataKey="temperature_c"
                      name="Temperature (°C)"
                      stroke="#dc2626"
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>

              <div>
                <h3 style={{ fontSize: 13.5, margin: "0 0 8px" }}>Humidity (%)</h3>
                <ResponsiveContainer width="100%" height={230}>
                  <LineChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="time" fontSize={11} />
                    <YAxis domain={[0, 100]} fontSize={11} />
                    <Tooltip />
                    <Line
                      type="monotone"
                      dataKey="humidity"
                      name="Humidity (%)"
                      stroke="#16a34a"
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}
        </div>
      )}

      {/* B. Communication Analytics */}
      {subTab === "communication" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div className="kpi-grid-4">
            <div className="kpi-card">
              <div className="kpi-label">Total Packets Received</div>
              <div className="kpi-value">{data.commStats?.total_received_packets ?? 0}</div>
              <div className="kpi-sub">Received counts only</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Wi-Fi Packets</div>
              <div className="kpi-value">{data.commStats?.wifi_packets ?? 0}</div>
              <div className="kpi-sub">Direct MQTT delivery</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">LoRa Packets</div>
              <div className="kpi-value">{data.commStats?.lora_packets ?? 0}</div>
              <div className="kpi-sub">Via ESP8266 gateway</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Avg LoRa RSSI / SNR</div>
              <div className="kpi-value" style={{ fontSize: 20 }}>
                {formatNullableNumber(data.commStats?.average_lora_rssi_dbm, " dBm")}
              </div>
              <div className="kpi-sub">
                SNR: {formatNullableNumber(data.commStats?.average_lora_snr_db, " dB")}
              </div>
            </div>
          </div>

          <div className="grid-2">
            <div className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">Communication Method Distribution</h2>
                  <p className="card-subtitle">
                    Received packet counts per physical node (not packet delivery ratios)
                  </p>
                </div>
              </div>
              {commChartData.length === 0 ? (
                <div className="empty-state">No packets received yet.</div>
              ) : (
                <ResponsiveContainer width="100%" height={230}>
                  <BarChart data={commChartData}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="bin_id" />
                    <YAxis allowDecimals={false} />
                    <Tooltip />
                    <Legend />
                    <Bar dataKey="WiFi" name="Wi-Fi" fill="#2563eb" />
                    <Bar dataKey="LoRa" name="LoRa" fill="#16a34a" />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </div>

            <div className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">LoRa Signal History — {selectedBin}</h2>
                  <p className="card-subtitle">
                    Last communication: {formatTimestamp(data.commStats?.last_successful_communication_at)}
                  </p>
                </div>
              </div>
              {loraData.length === 0 ? (
                <div className="empty-state">
                  No LoRa signal measurements for {selectedBin} in this time range.
                </div>
              ) : (
                <ResponsiveContainer width="100%" height={230}>
                  <LineChart data={loraData}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="time" fontSize={11} />
                    <YAxis fontSize={11} />
                    <Tooltip />
                    <Legend />
                    <Line
                      type="monotone"
                      dataKey="rssi_dbm"
                      name="RSSI (dBm)"
                      stroke="#2563eb"
                      dot={false}
                    />
                    <Line
                      type="monotone"
                      dataKey="snr_db"
                      name="SNR (dB)"
                      stroke="#16a34a"
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>
        </div>
      )}

      {/* C. Intelligence & ML */}
      {subTab === "intelligence" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div className="grid-2">
            <div className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">Threshold-Based Risk Distribution</h2>
                  <p className="card-subtitle">
                    Primary operational risk engine (online physical vs simulated)
                  </p>
                </div>
              </div>
              <ResponsiveContainer width="100%" height={220}>
                <BarChart data={riskDistData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="category" />
                  <YAxis allowDecimals={false} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="Physical" fill="#2563eb" />
                  <Bar dataKey="Simulated" fill="#16a34a" />
                </BarChart>
              </ResponsiveContainer>
            </div>

            <div className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">Collection Priority Distribution</h2>
                  <p className="card-subtitle">Unified queue across all bins</p>
                </div>
              </div>
              <ResponsiveContainer width="100%" height={220}>
                <BarChart data={prioDistData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="level" />
                  <YAxis allowDecimals={false} />
                  <Tooltip />
                  <Bar dataKey="Count" fill="#2563eb" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Supplementary ML Model Comparison</h2>
                <p className="card-subtitle">
                  Academic comparison (Random Forest &amp; ANN); operational decisions use threshold rules
                </p>
              </div>
              <div className="controls-row">
                <span className={ml?.real_models_available ? "badge badge-green" : "badge badge-grey"}>
                  Real Models: {ml?.real_models_available ? "Available" : "Not Trained"}
                </span>
                <span className={ml?.demo_models_available ? "badge badge-amber" : "badge badge-grey"}>
                  Demo Models: {ml?.demo_models_available ? "Available" : "None"}
                </span>
              </div>
            </div>

            <div className="banner banner-info" style={{ marginBottom: 14 }}>
              {ml?.limitation_note ??
                "ML models are trained against threshold-derived labels and measure agreement with threshold rules, not real-world biological decomposition accuracy."}
            </div>

            {!ml || ml.active_model_scope === "none" || !ml.metrics_summary ? (
              <div className="empty-state">
                <strong>No model trained yet.</strong> Collect calibrated real telemetry before
                training real models (<code>python -m ml.train --mode real</code>), or run the
                isolated synthetic demonstration (<code>python -m ml.train --mode demo</code>).
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                {ml.active_model_scope === "demo" && (
                  <div className="banner banner-warn">
                    <strong>Synthetic Demonstration Results:</strong> Metrics below come from an
                    isolated demonstration dataset and do not validate real-world decomposition accuracy.
                  </div>
                )}

                <div className="grid-2">
                  <ResponsiveContainer width="100%" height={220}>
                    <BarChart data={mlComparisonData}>
                      <CartesianGrid strokeDasharray="3 3" />
                      <XAxis dataKey="model" />
                      <YAxis domain={[0, 100]} />
                      <Tooltip />
                      <Legend />
                      <Bar dataKey="Accuracy" fill="#2563eb" />
                      <Bar dataKey="Precision" fill="#16a34a" />
                      <Bar dataKey="Recall" fill="#d97706" />
                      <Bar dataKey="MacroF1" fill="#64748b" />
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
                              <strong>
                                {name === "random_forest" ? "Random Forest" : "ANN (MLP)"}
                              </strong>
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
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
