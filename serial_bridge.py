
import argparse
import json
from datetime import datetime, timezone

import serial
import paho.mqtt.client as mqtt

MQTT_HOST = "127.0.0.1"
MQTT_PORT = 1883
MQTT_TOPIC = "waste/bins/telemetry"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", required=True)
    parser.add_argument("--baud", type=int, default=115200)
    args = parser.parse_args()

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id="waste-lora-bridge"
    )

    client.connect(MQTT_HOST, MQTT_PORT, 60)
    client.loop_start()

    print("MQTT broker connection started")

    try:
        with serial.Serial(
            args.port,
            args.baud,
            timeout=1
        ) as ser:

            print(f"Gateway connected: {args.port}")

            while True:
                line = ser.readline().decode(
                    "utf-8",
                    errors="replace"
                ).strip()

                if not line:
                    continue

                try:
                    packet = json.loads(line)
                except json.JSONDecodeError:
                    print(f"[Gateway] {line}")
                    continue

                if not isinstance(packet, dict):
                    continue

                data = packet.get("data")

                if not isinstance(data, dict):
                    continue

                if "bin_id" not in data:
                    continue

                # Normalize gateway payload
                payload = {
                    **data,
                    "transport": "lora",
                    "gateway_id": packet.get("gateway_id"),
                    "gateway_packet_id": packet.get(
                        "gateway_packet_id"
                    ),
                    "rssi_dbm": packet.get("rssi_dbm"),
                    "snr_db": packet.get("snr_db"),
                    "received_at": datetime.now(
                        timezone.utc
                    ).isoformat()
                }

                message = json.dumps(payload)

                if not client.is_connected():
                    print("[MQTT disconnected]", message)
                    continue

                result = client.publish(
                    MQTT_TOPIC,
                    message,
                    qos=1
                )

                try:
                    result.wait_for_publish(timeout=3)

                    if result.is_published():
                        print(f"[Published] {message}")
                    else:
                        print("[MQTT acknowledgement pending]")

                except RuntimeError as error:
                    print(f"[MQTT error] {error}")

    except KeyboardInterrupt:
        print("\nStopping bridge...")

    finally:
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    main()
