import { Radio, Wifi } from "lucide-react";
import { BinFillGraphic } from "../components/BinFillGraphic";
import { PriorityBadge, RiskBadge } from "../components/StatusBadges";
import { formatNullableNumber, formatTimestamp } from "../utils/format";
import type { DashboardSnapshot } from "../hooks/useDashboardData";

interface BinMonitoringPageProps {
  data: DashboardSnapshot;
}

export function BinMonitoringPage({ data }: BinMonitoringPageProps) {
  if (data.bins.length === 0) {
    return (
      <div className="empty-state">
        No physical bins returned from backend API. Verify backend connectivity.
      </div>
    );
  }

  return (
    <div className="grid-2">
      {data.bins.map((b) => {
        const detail = data.binDetails[b.bin_id];
        const cal = data.calibrations[b.bin_id];
        const latest = detail?.latest_telemetry ?? null;
        const risk = detail?.risk ?? null;
        const priority = detail?.priority ?? null;
        const isOffline = b.status === "offline";

        return (
          <div className="card" key={b.bin_id}>
            <div className="card-header">
              <div>
                <h2 className="card-title">
                  {b.bin_id} — {b.name}
                </h2>
                <p className="card-subtitle">
                  {b.location ?? "Physical ESP32 Sensing Node"} • Transport:{" "}
                  {b.last_transport ? b.last_transport.toUpperCase() : "None yet"}
                </p>
              </div>
              <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                <span className="badge badge-blue">PHYSICAL</span>
                <span className={isOffline ? "badge badge-grey" : "badge badge-green"}>
                  {b.status.toUpperCase()}
                </span>
              </div>
            </div>

            {isOffline && (
              <div className="banner banner-warn" style={{ marginBottom: 14 }}>
                {latest
                  ? "Bin is offline — readings shown below are STALE historical measurements."
                  : "Bin is offline and has never submitted telemetry. No measurements invented."}
              </div>
            )}

            <div style={{ marginBottom: 16 }}>
              <BinFillGraphic
                fillPercent={latest?.fill_percent}
                riskLevel={risk?.risk_level}
                isOffline={isOffline}
              />
            </div>

            <div className="kv-grid">
              <div className="kv-item">
                <div className="kv-label">Ultrasonic Distance</div>
                <div className="kv-val">
                  {formatNullableNumber(latest?.distance_cm, " cm", 2)}
                </div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Gas Raw ADC ({latest?.mq_type ?? b.mq_type ?? "Unconfirmed"})</div>
                <div className="kv-val">
                  {latest ? `${latest.gas_raw} ADC` : "Unavailable"}
                  {!b.mq_type_confirmed && (
                    <span className="badge badge-amber" style={{ marginLeft: 6 }}>
                      Unconfirmed
                    </span>
                  )}
                </div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Normalized Gas Response</div>
                <div className="kv-val">
                  {formatNullableNumber(risk?.gas_relative_percent, "%", 2)}
                </div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Calibration Status</div>
                <div className="kv-val" style={{ fontSize: 13 }}>
                  {cal?.baseline_adc
                    ? `Baseline ${cal.baseline_adc} (${cal.mq_type ?? "Unconfirmed"}, dir ${
                        cal.direction > 0 ? "+1" : "-1"
                      })`
                    : "Uncalibrated"}
                </div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Temperature (DHT11)</div>
                <div className="kv-val">
                  {formatNullableNumber(latest?.temperature_c, " °C", 2)}
                </div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Humidity (DHT11)</div>
                <div className="kv-val">
                  {formatNullableNumber(latest?.humidity, "%", 2)}
                </div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Last Seen</div>
                <div className="kv-val" style={{ fontSize: 12 }}>
                  {formatTimestamp(b.last_seen_at)}
                </div>
              </div>
              <div className="kv-item">
                <div className="kv-label">LoRa Signal (RSSI / SNR)</div>
                <div className="kv-val" style={{ fontSize: 13 }}>
                  {latest?.transport === "lora" ? (
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                      <Radio size={13} />
                      {latest.rssi_dbm ?? "N/A"} dBm / {latest.snr_db ?? "N/A"} dB
                    </span>
                  ) : latest?.transport === "wifi" ? (
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                      <Wifi size={13} /> Wi-Fi Direct
                    </span>
                  ) : (
                    "Unavailable"
                  )}
                </div>
              </div>
            </div>

            <div
              style={{
                marginTop: 14,
                paddingTop: 12,
                borderTop: "1px solid var(--border)",
                display: "flex",
                flexDirection: "column",
                gap: 8,
              }}
            >
              <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                <strong>Decomposition Risk:</strong>
                <RiskBadge level={risk?.risk_level} />
                <strong>Collection Priority:</strong>
                <PriorityBadge
                  level={priority?.priority_level}
                  score={priority?.priority_score}
                />
              </div>

              {risk && risk.reasons.length > 0 && (
                <ul style={{ margin: 0, paddingLeft: 18, fontSize: 12.5, color: "var(--text-muted)" }}>
                  {risk.reasons.map((r, idx) => (
                    <li key={idx}>{r}</li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
