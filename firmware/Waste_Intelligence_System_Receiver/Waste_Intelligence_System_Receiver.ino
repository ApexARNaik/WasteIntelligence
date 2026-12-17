
#include <Arduino.h>
#include <SPI.h>
#include <LoRa.h>
#include <ESP8266WiFi.h>

// LoRa pin configuration
#define LORA_NSS 5
#define LORA_RST 16
#define LORA_DIO0 4

// Must match ESP32 sensing nodes
#define LORA_FREQUENCY 433.92E6

unsigned long receivedPackets = 0;

void setup() {
  Serial.begin(115200);

  // WiFi is not needed on the gateway
  WiFi.mode(WIFI_OFF);

  delay(1000);

  SPI.begin();

  LoRa.setPins(
    LORA_NSS,
    LORA_RST,
    LORA_DIO0
  );

  if (!LoRa.begin(LORA_FREQUENCY)) {
    Serial.println("LoRa initialization failed");

    while (true) {
      delay(1000);
    }
  }

  // Match transmitter configuration
  LoRa.setSpreadingFactor(7);
  LoRa.setSignalBandwidth(125E3);
  LoRa.setCodingRate4(5);
  LoRa.setSyncWord(0x12);
  LoRa.enableCrc();

  Serial.println("LoRa gateway initialized");
  Serial.println("Waiting for sensor packets...");
}

void loop() {
  int packetSize = LoRa.parsePacket();

  if (packetSize > 0) {

    String payload = "";
    payload.reserve(256);

    while (LoRa.available()) {
      payload += (char)LoRa.read();
    }

    int rssi = LoRa.packetRssi();
    float snr = LoRa.packetSnr();

    if (payload.length() != packetSize) {
      Serial.println("Incomplete packet");
      return;
    }

    if (!payload.startsWith("{") ||
        !payload.endsWith("}")) {
      Serial.println("Invalid payload");
      return;
    }

    receivedPackets++;

    // Output received data as JSON
    Serial.print("{\"gateway_id\":\"GW_01\"");

    Serial.print(",\"transport\":\"lora\"");

    Serial.print(",\"gateway_packet_id\":");
    Serial.print(receivedPackets);

    Serial.print(",\"rssi_dbm\":");
    Serial.print(rssi);

    Serial.print(",\"snr_db\":");
    Serial.print(snr, 2);

    Serial.print(",\"data\":");
    Serial.print(payload);

    Serial.println("}");
  }

  delay(5);
}
