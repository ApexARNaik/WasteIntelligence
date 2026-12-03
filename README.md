# Smart Waste Intelligence System (Stages 1–9)

Local FastAPI backend, simulation engine, and React/Vite Smart-City Control Centre dashboard for monitoring physical ESP32 bins (`BIN_01`, `BIN_02`) alongside an isolated virtual city simulation (`SIM_01`–`SIM_08`, `TRUCK_01`–`TRUCK_02`).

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
                                                        ├── Calibration, Risk & Priority Engines
                                                        ├── SimulationEngine (SIM_01..08, TRUCK_01..02)
                                                        ├── SQLite (WAL mode; physical & sim tables isolated)
                                                        └── REST API (/api/*)
                                                                        ▲
                                                                        │ Vite dev proxy (/api)
                                                                        ▼
                                                      React + Vite Dashboard (http://127.0.0.1:5173)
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

Activate the existing virtual environment and install backend dependencies:

```powershell
Set-Location "C:\Users\Atul RN\Downloads\WasteIntelligence"
& .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Install dashboard dependencies (requires Node.js 20+ / npm):

```powershell
Set-Location "C:\Users\Atul RN\Downloads\WasteIntelligence\dashboard"
npm install
Set-Location "C:\Users\Atul RN\Downloads\WasteIntelligence"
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
| `GET` | `/api/stats/risk` | Fleet-wide live risk distribution and active alert count |
| `GET` | `/api/ml/status` | Availability and evaluation metadata for supplementary ML models |
| `GET` | `/api/config/risk` | Active experimental thresholds and priority weights |
| `GET` | `/api/simulation/state` | Full simulation state, virtual city graph, simulated bins, trucks, queue, alerts |
| `POST` | `/api/simulation/start` | Start the single background simulation tick loop |
| `POST` | `/api/simulation/pause` | Pause the simulation tick loop |
| `POST` | `/api/simulation/reset` | Reset simulated bins, trucks, alerts, and simulated events (never real data) |
| `PATCH` | `/api/simulation/settings` | Update simulation speed (`0.25`–`10`) and `auto_dispatch` |
| `PATCH` | `/api/simulation/bins/{bin_id}` | Adjust simulated bin values or trigger illustrative high-risk state |
| `GET` | `/api/fleet/trucks` | List simulated trucks, loads, states, and Dijkstra routes |
| `POST` | `/api/fleet/dispatch` | Manually dispatch an available truck to a target or top-priority eligible bin |
| `GET` | `/api/collection/queue` | Unified priority queue across physical and simulated bins |
| `GET` | `/api/collection/events` | Collection event history |
| `POST` | `/api/collection/events/{event_id}/confirm` | Confirm manual emptying of a physical bin |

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

Terminal 4 — React dashboard:

```powershell
Set-Location "C:\Users\Atul RN\Downloads\WasteIntelligence\dashboard"
npm run dev
```

Dashboard & Backend URLs:
- React Dashboard: `http://127.0.0.1:5173`
- Swagger UI: `http://127.0.0.1:8000/docs`
- Health endpoint: `http://127.0.0.1:8000/api/health`
- Bins endpoint: `http://127.0.0.1:8000/api/bins`

### Simulation Operation, Dispatch & Physical vs Simulated Isolation
- **Virtual City & Dijkstra Routing:** Defined in `configs/simulation.yaml` as illustrative SVG coordinates (`1000x600`, not real GPS). Trucks route along connected road segments via Dijkstra's shortest-path algorithm (`app/services/routing.py`).
- **Dispatch & Capacity:** Available (`IDLE`) trucks pick the highest-priority eligible bin (`priority_score >= 40` for auto-dispatch), prevent duplicate assignments to the same bin, collect waste, and return to `DEPOT` to unload when load reaches `85%` of capacity.
- **Data Separation:** Simulated bins (`simulated_bins`), simulated alerts (`simulated_alerts`), trucks (`simulated_trucks`), and collection events (`collection_events`) are stored separately from physical `bins`, `telemetry`, `bin_calibrations`, and `alerts`. Resetting the simulation cancels any unfinished physical collection events without modifying or deleting physical telemetry or completed history.
- **Capacity & Waste Conservation:** Trucks only accept missions whose estimated fill fits in remaining capacity; if a bin fills further during travel, the truck collects only up to its remaining capacity and leaves the remainder in the bin without discarding waste.
- **Physical Collection Behaviour:** Offline physical bins and bins with `UNAVAILABLE` scores are excluded from automatic dispatch. When a truck arrives at a physical bin, it sets the event to `awaiting_manual_collection` without altering real sensor readings; completion occurs only via manual confirmation (`POST /api/collection/events/{id}/confirm`) or sustained real fill decrease across 3 consecutive valid real telemetry readings (`telemetry_detected`).

### Dashboard Structure (4 Pages)
1. **Overview:** 4 summary KPIs, live physical bin monitoring (`BIN_01`, `BIN_02`) with graphical fill indicators and collapsible sensor details, compact collection priority queue, and recent alerts.
2. **Smart City:** Dominant illustrative SVG digital twin map, compact simulation toolbar (`Start`, `Pause`, `Reset`, speed, auto-dispatch), interactive bin inspector, simulated truck fleet cards, collection activity log, and event history with manual confirmation.
3. **Analytics:** 3 tabs — **Sensor Analytics** (historical charts), **Communication Analytics** (Wi-Fi vs LoRa received packets and LoRa RSSI/SNR), and **Intelligence & ML** (risk/priority distributions and supplementary RF vs ANN comparison).
4. **Settings:** Sensor calibration status, risk & collection configuration, system connectivity information, and simulation parameters.

### Demo Walkthrough (No Hardware Required)
1. Start Terminal 3 (FastAPI) and Terminal 4 (React dashboard) — Mosquitto and serial bridge are optional for pure simulation demos.
2. Open `http://127.0.0.1:5173` on **Overview** to inspect physical bin status, queue, and alerts.
3. Switch to **Smart City**, click **Start**, adjust speed (e.g., `2x`), or click any `SIM_01`–`SIM_08` marker and click **Trigger High Risk** to watch automatic truck dispatch and animated road traversal.
4. Check the **Collection Activity Log** and **Collection Event History** on **Smart City**, and verify offline physical bins remain offline without fabricated readings on **Overview**.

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

## 12. Running Automated Tests & Frontend Checks

Backend tests (`pytest`):

```powershell
& .\.venv\Scripts\python.exe -m pytest -v
```

Frontend typecheck, lint, and production build:

```powershell
Set-Location "C:\Users\Atul RN\Downloads\WasteIntelligence\dashboard"
npm run typecheck
npm run lint
npm run build
```

## 13. Known Limitations & Future Integration Points

- **Experimental thresholds:** Values in `configs/risk_config.yaml` are experimental prototype thresholds, not scientifically validated biological decomposition or occupational exposure limits.
- **No hardware calibration values invented:** Real bins start uncalibrated (`baseline_adc: null`) and report `UNKNOWN` risk and `UNAVAILABLE` priority until calibrated with real clean-air readings.
- **Hardware integration:** Simultaneous dual-node operation (`BIN_01` + `BIN_02`) and full Wi-Fi/LoRa failover verification remain deferred to hardware integration.
- **Future stages:** `dashboard/` UI and collection route optimization will consume `/api/collection/priorities`, `/api/alerts`, `/api/bins/{bin_id}/risk`, and `/api/stats/risk`.
