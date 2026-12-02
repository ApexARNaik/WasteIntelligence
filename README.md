# Smart Waste Intelligence Backend (Stages 4–7)

Local FastAPI backend for ingesting, validating, calibrating, evaluating, and querying smart waste bin telemetry over MQTT (Wi-Fi direct and LoRa via USB serial gateway).

## 1. Project Overview

The Smart Waste Intelligence System monitors waste bins (`BIN_01`, `BIN_02`) equipped with HC-SR04 ultrasonic sensors, MQ-series gas sensors, DHT11 temperature/humidity sensors, and LoRa Ra-02 SX1278 modules. Sensing nodes publish telemetry over Wi-Fi MQTT and automatically fall back to LoRa when Wi-Fi/MQTT is unavailable.

Stage 4 provides the local backend infrastructure:
- Automatic MQTT subscription on `waste/bins/telemetry` (Paho MQTT 2.x).
- Unified validation and normalization for both Wi-Fi and LoRa payloads.
- SQLite persistence (SQLAlchemy 2.x, WAL mode, foreign keys, atomic latest-state updates).
- Conservative bounded deduplication across transports that preserves post-reboot packet IDs.
- REST APIs for health, bin status, historical telemetry, and communication/overview statistics.

## 2. Current Architecture

```text
ESP32 Nodes (BIN_01, BIN_02)
  ├── Direct Wi-Fi MQTT ──────────────────────┐
  └── LoRa Ra-02 ─▶ ESP8266 Gateway (COM6) ──▶ serial_bridge.py ─▶ Mosquitto (127.0.0.1:1883)
                                                                        │
                                                           Topic: waste/bins/telemetry
                                                                        │
                                                                        ▼
                                                      FastAPI Backend (1 Uvicorn worker)
                                                        ├── TelemetryMQTTClient (Paho v2)
                                                        ├── Pydantic v2 Validation
                                                        ├── Ingestion Service + Deduplication
                                                        ├── SQLite (WAL mode)
                                                        └── REST API (/api/*)
```

> **Important:** Run the backend with **one Uvicorn worker** (`--workers 1`, the default) so only a single MQTT subscriber ingests from `waste/bins/telemetry`.

## 3. Directory Structure

```text
WasteIntelligence/
├── .venv/
├── .env.example
├── .gitignore
├── README.md
├── requirements.txt
├── mosquitto.conf
├── serial_bridge.py
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── config.py
│   ├── database.py
│   ├── models.py
│   ├── schemas.py
│   ├── mqtt_client.py
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── health.py
│   │   ├── bins.py
│   │   └── telemetry.py
│   └── services/
│       ├── __init__.py
│       ├── ingestion.py
│       └── bin_service.py
├── data/
├── ml/
├── dashboard/
├── firmware/
├── scripts/
│   └── publish_sample.py
└── tests/
    ├── conftest.py
    ├── test_validation.py
    ├── test_ingestion.py
    ├── test_bins.py
    └── test_api.py
```

## 4. Installation (Windows PowerShell)

Activate the existing virtual environment and install dependencies:

```powershell
Set-Location "C:\Users\Atul RN\Downloads\WasteIntelligence"
& .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 5. Environment Configuration

Copy `.env.example` to `.env` if you need custom settings:

```powershell
Copy-Item .env.example .env
```

Key environment variables:
- `DATABASE_URL` (default `sqlite:///./data/waste_intelligence.db`)
- `MQTT_ENABLED` (`true` / `false`)
- `MQTT_HOST` (`127.0.0.1`)
- `MQTT_PORT` (`1883`)
- `MQTT_TOPIC` (`waste/bins/telemetry`)
- `MQTT_CLIENT_ID` (`waste-backend`)
- `BIN_OFFLINE_TIMEOUT_SECONDS` (`35`)
- `OVERVIEW_FILL_THRESHOLD_PERCENT` (`80.0`)
- `DUPLICATE_WINDOW_SECONDS` (`300`)
- `MAX_QUERY_LIMIT` (`500`)
- `LOG_LEVEL` (`INFO`)

## 6. MQTT Topic & Payload Formats

Topic: `waste/bins/telemetry`

### Format A: Direct Wi-Fi Telemetry
Omits `transport` and `received_at`; the backend infers `transport = "wifi"` and assigns UTC `received_at` on receipt.

```json
{
  "bin_id": "BIN_01",
  "packet_id": 4,
  "uptime_ms": 40148,
  "distance_cm": 13.41,
  "fill_percent": 73.86,
  "temperature_c": 26.70,
  "humidity": 60.20,
  "mq_type": "MQ",
  "gas_raw": 730
}
```

### Format B: LoRa Telemetry (from `serial_bridge.py`)
```json
{
  "bin_id": "BIN_02",
  "packet_id": 5,
  "uptime_ms": 50148,
  "distance_cm": 6.45,
  "fill_percent": 93.20,
  "temperature_c": 27.10,
  "humidity": 56.60,
  "mq_type": "MQ135",
  "gas_raw": 2603,
  "transport": "lora",
  "gateway_id": "GW_01",
  "gateway_packet_id": 12,
  "rssi_dbm": -45,
  "snr_db": 9.50,
  "received_at": "2026-12-02T21:45:00+00:00"
}
```

## 7. Database Schema

SQLite is configured with `PRAGMA journal_mode=WAL`, `PRAGMA foreign_keys=ON`, and `PRAGMA busy_timeout=5000`.

### `bins`
- `id`, `bin_id` (unique), `name`, `location`, `is_physical`, `mq_type`
- `empty_distance_cm`, `full_distance_cm`
- `last_seen_at`, `last_transport`, `latest_telemetry_id` (FK to `telemetry.id`)
- `created_at`, `updated_at`
- Pre-registered physical bins on startup: `BIN_01`, `BIN_02` (initially offline with null sensor values).

### `telemetry`
- `id`, `bin_id` (FK to `bins.bin_id`), `packet_id`, `uptime_ms`
- `distance_cm` (nullable), `fill_percent` (nullable), `temperature_c` (nullable), `humidity` (nullable)
- `mq_type`, `gas_raw`
- `transport`, `gateway_id`, `gateway_packet_id`, `rssi_dbm`, `snr_db`
- `received_at`, `ingested_at`, `payload_hash`

### Duplicate Detection & Limitations
- The backend computes a canonical SHA-256 `payload_hash` over `(bin_id, packet_id, uptime_ms, distance_cm, fill_percent, temperature_c, humidity, mq_type, gas_raw)`, **excluding** transport metadata.
- Duplicates are suppressed only within `DUPLICATE_WINDOW_SECONDS` (default 300s).
- **Reboot safety:** Because `uptime_ms` is included in the hash, a rebooted ESP32 reusing `packet_id` will have a different `uptime_ms` and will not be discarded.
- **Limitation:** Because the firmware does not emit a persistent boot counter or UUID, if a node reboots and happens to emit identical sensor readings at the exact same `packet_id` and `uptime_ms` within `DUPLICATE_WINDOW_SECONDS`, that single packet would be treated as a duplicate.

## 8. REST API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/health` | App status (`ok`/`degraded`), DB & MQTT connectivity, latest ingested timestamp, version |
| `GET` | `/api/bins` | All registered bins with dynamic `online`/`offline` status and latest readings |
| `GET` | `/api/bins/{bin_id}` | Detailed bin configuration, latest telemetry, risk, and priority |
| `GET` | `/api/bins/{bin_id}/latest` | Most recent reading for the bin (`has_telemetry` flag when empty) |
| `GET` | `/api/bins/{bin_id}/history` | Paginated history (`start`, `end`, `include_synthetic`, `limit`, `offset`) |
| `GET` | `/api/bins/{bin_id}/risk` | Deterministic threshold-based decomposition risk assessment |
| `GET` | `/api/bins/{bin_id}/priority` | Weighted collection priority score (`LOW`/`MEDIUM`/`HIGH`/`UNAVAILABLE`) |
| `GET` | `/api/bins/{bin_id}/alerts` | Persistent alerts for a specific bin (`status=active|resolved`) |
| `GET` | `/api/bins/{bin_id}/calibration` | Per-bin sensor calibration configuration |
| `GET` | `/api/telemetry` | All telemetry with optional filters (`bin_id`, `transport`, `start`, `end`, `include_synthetic`, `limit`, `offset`) |
| `GET` | `/api/alerts` | Fleet-wide persistent alerts (`bin_id`, `status`, `limit`, `offset`) |
| `GET` | `/api/collection/priorities` | Physical bins ranked by descending priority score (offline/unavailable separated) |
| `GET` | `/api/stats/communication` | Received packet counts (total, Wi-Fi, LoRa, per-bin), average LoRa RSSI/SNR |
| `GET` | `/api/stats/overview` | Physical bin counts, online/offline counts, average fill %, threshold count, total records |
| `GET` | `/api/stats/risk` | Fleet-wide risk distribution and active alert count |
| `GET` | `/api/ml/status` | Availability and evaluation metadata for supplementary ML models |

Interactive documentation:
- Swagger UI: `http://127.0.0.1:8000/docs`
- Health endpoint: `http://127.0.0.1:8000/api/health`
- Bins endpoint: `http://127.0.0.1:8000/api/bins`

## 9. Startup Commands (Windows PowerShell)

Terminal 1 — Mosquitto:

```powershell
& "C:\Program Files\mosquitto\mosquitto.exe" -c "$PWD\mosquitto.conf" -v
```

Terminal 2 — Serial bridge (when LoRa hardware is connected):

```powershell
& .\.venv\Scripts\python.exe serial_bridge.py --port COM6
```

Terminal 3 — FastAPI backend:

```powershell
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 10. Synthetic Telemetry Publisher

Publish synthetic Wi-Fi or LoRa packets to the local broker without hardware:

```powershell
& .\.venv\Scripts\python.exe scripts\publish_sample.py --bin-id BIN_01 --transport wifi --count 3 --interval 1.0
& .\.venv\Scripts\python.exe scripts\publish_sample.py --bin-id BIN_02 --transport lora --count 3 --interval 1.0
```

> **Note:** Point `DATABASE_URL` to a separate development/test database when running synthetic demonstrations so synthetic data does not contaminate real sensor datasets for future ML stages.

## 11. Sensor Calibration, Dataset Export & ML Commands (Windows PowerShell)

Record a bin's clean-air baseline ADC (computed as median of stable reference readings) and confirm its MQ sensor model:

```powershell
& .\.venv\Scripts\python.exe scripts\calibrate_bin.py --bin-id BIN_01 --mq-type MQ135 --readings 512 515 510 514 511 --direction 1
```

Export real, confirmed-MQ, calibrated telemetry from SQLite (excludes synthetic & uncalibrated records):

```powershell
& .\.venv\Scripts\python.exe -m ml.export_dataset --output data\ml_real_dataset.csv
```

Train and evaluate the supplementary Random Forest and ANN classifiers on real data (refuses training when insufficient data or class diversity exists):

```powershell
& .\.venv\Scripts\python.exe -m ml.train --mode real
```

Optional synthetic demonstration mode (artifacts saved separately under `models/demo/` and `reports/ml/demo/`):

```powershell
& .\.venv\Scripts\python.exe -m ml.train --mode demo --demo-samples 180
```

> **Note:** ML models are trained against prototype threshold-derived labels and measure agreement with threshold rules, not real-world biological decomposition accuracy.

## 12. Running Automated Tests

```powershell
& .\.venv\Scripts\python.exe -m pytest -v
```

## 13. Known Limitations & Future Integration Points

- **Experimental thresholds:** Values in `configs/risk_config.yaml` are experimental prototype thresholds, not scientifically validated biological decomposition or occupational exposure limits.
- **No hardware calibration values invented:** Real bins start uncalibrated (`baseline_adc: null`) and report `UNKNOWN` risk and `UNAVAILABLE` priority until calibrated with real clean-air readings.
- **Hardware integration:** Simultaneous dual-node operation (`BIN_01` + `BIN_02`) and full Wi-Fi/LoRa failover verification remain deferred to hardware integration.
- **Future stages:** `dashboard/` UI and collection route optimization will consume `/api/collection/priorities`, `/api/alerts`, `/api/bins/{bin_id}/risk`, and `/api/stats/risk`.
