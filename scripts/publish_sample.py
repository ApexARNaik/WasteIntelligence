"""Publish synthetic MQTT telemetry matching production Wi-Fi and LoRa formats.

Intended for local development and integration testing without hardware.
Use an isolated development/test database so synthetic data does not mix
with real sensor datasets used for future ML training.
"""

import argparse
from datetime import datetime, timezone
import json
import sys
import time

import paho.mqtt.client as mqtt


def build_sample_payload(
    bin_id: str,
    transport: str,
    packet_id: int,
    uptime_ms: int,
) -> dict:
    """Build a synthetic payload matching Format A (Wi-Fi) or Format B (LoRa)."""
    if bin_id == "BIN_01":
        mq_type = "MQ"
        distance_cm = round(max(2.0, 15.0 - packet_id * 0.3), 2)
        fill_percent = round(min(100.0, 70.0 + packet_id * 1.2), 2)
        gas_raw = 730 + (packet_id * 15) % 200
        temperature_c = 26.7
        humidity = 60.2
    else:
        mq_type = "MQ135"
        distance_cm = round(max(2.0, 8.0 - packet_id * 0.2), 2)
        fill_percent = round(min(100.0, 88.0 + packet_id * 1.0), 2)
        gas_raw = 2600 + (packet_id * 25) % 300
        temperature_c = 27.1
        humidity = 56.6

    base = {
        "bin_id": bin_id,
        "packet_id": packet_id,
        "uptime_ms": uptime_ms,
        "distance_cm": distance_cm,
        "fill_percent": fill_percent,
        "temperature_c": temperature_c,
        "humidity": humidity,
        "mq_type": mq_type,
        "gas_raw": gas_raw,
        "is_synthetic": True,
    }

    if transport == "lora":
        return {
            **base,
            "transport": "lora",
            "gateway_id": "GW_01_SYNTHETIC",
            "gateway_packet_id": packet_id + 100,
            "rssi_dbm": -45,
            "snr_db": 9.5,
            "received_at": datetime.now(timezone.utc).isoformat(),
        }

    # Format A: direct Wi-Fi omits transport and received_at
    return base


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Publish synthetic Smart Waste telemetry to the local MQTT broker."
    )
    parser.add_argument("--bin-id", default="BIN_01", help="Target bin ID (e.g. BIN_01, BIN_02)")
    parser.add_argument(
        "--transport",
        choices=["wifi", "lora"],
        default="wifi",
        help="Payload format to publish",
    )
    parser.add_argument("--count", type=int, default=1, help="Number of messages to publish")
    parser.add_argument(
        "--interval",
        type=float,
        default=1.0,
        help="Seconds to wait between messages",
    )
    parser.add_argument("--host", default="127.0.0.1", help="MQTT broker host")
    parser.add_argument("--port", type=int, default=1883, help="MQTT broker port")
    parser.add_argument("--topic", default="waste/bins/telemetry", help="MQTT topic")
    parser.add_argument("--start-packet-id", type=int, default=1, help="Starting packet_id")
    args = parser.parse_args()

    if args.count < 1:
        print("--count must be >= 1", file=sys.stderr)
        return 1

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id="waste-synthetic-publisher",
    )
    client.connect(args.host, args.port, keepalive=60)
    client.loop_start()

    # Brief wait for CONNACK before publishing
    deadline = time.monotonic() + 5.0
    while not client.is_connected() and time.monotonic() < deadline:
        time.sleep(0.05)

    if not client.is_connected():
        print(f"Failed to connect to MQTT broker at {args.host}:{args.port}", file=sys.stderr)
        client.loop_stop()
        return 1

    try:
        for idx in range(args.count):
            packet_id = args.start_packet_id + idx
            uptime_ms = 10000 + (idx * 10000)
            payload = build_sample_payload(
                bin_id=args.bin_id,
                transport=args.transport,
                packet_id=packet_id,
                uptime_ms=uptime_ms,
            )
            message = json.dumps(payload)
            result = client.publish(args.topic, message, qos=1)
            result.wait_for_publish(timeout=3.0)
            print(f"[SYNTHETIC {args.transport.upper()}] {message}")
            if idx < args.count - 1 and args.interval > 0:
                time.sleep(args.interval)
    finally:
        client.disconnect()
        client.loop_stop()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
