
#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <SPI.h>
#include <LoRa.h>
#include <DHT.h>

// ===== NODE CONFIGURATION =====

#define BIN_ID "BIN_01"
#define MQ_TYPE "MQ2"

// ===== WIFI CONFIGURATION =====

const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// Laptop MQTT broker IP address
const char* MQTT_SERVER = "YOUR_MQTT_BROKER_IP";
const int MQTT_PORT = 1883;
const char* MQTT_TOPIC = "waste/bins/telemetry";

// ===== SENSOR PINS =====

#define TRIG_PIN 25
#define ECHO_PIN 26
#define DHT_PIN 27
#define MQ_PIN 32

#define DHT_TYPE DHT11

// ===== LORA PINS =====

#define LORA_SCK 18
#define LORA_MISO 19
#define LORA_MOSI 23
#define LORA_NSS 21
#define LORA_RST 14
#define LORA_DIO0 22

#define LORA_FREQUENCY 433.92E6

// ===== BIN DIMENSIONS =====

const float EMPTY_DISTANCE = 40.0;
const float FULL_DISTANCE = 10.0;

// ===== TIMING =====

const unsigned long SAMPLE_INTERVAL = 10000;
const unsigned long RECONNECT_INTERVAL = 10000;

unsigned long lastSample = 0;
unsigned long lastReconnect = 0;

unsigned long packetID = 0;

bool loraReady = false;

// ===== OBJECTS =====

DHT dht(DHT_PIN, DHT_TYPE);

WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);

// ===== GAS SENSOR =====

int readGasSensor() {
  long total = 0;

  for (int i = 0; i < 20; i++) {
    total += analogRead(MQ_PIN);
    delay(5);
  }

  return total / 20;
}

// ===== ULTRASONIC SENSOR =====

float readDistance() {
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);

  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);

  digitalWrite(TRIG_PIN, LOW);

  unsigned long duration =
      pulseIn(ECHO_PIN, HIGH, 30000);

  if (duration == 0) {
    return NAN;
  }

  float distance = duration * 0.0343 / 2.0;

  if (distance < 2.0 || distance > 400.0) {
    return NAN;
  }

  return distance;
}

// ===== FILL PERCENTAGE =====

float calculateFill(float distance) {
  if (isnan(distance)) {
    return NAN;
  }

  float fill =
      (EMPTY_DISTANCE - distance) /
      (EMPTY_DISTANCE - FULL_DISTANCE) * 100.0;

  return constrain(fill, 0.0, 100.0);
}

// ===== JSON NUMBER FORMAT =====

String jsonNumber(float value) {
  if (isnan(value)) {
    return "null";
  }

  return String(value, 2);
}

// ===== CREATE SENSOR PAYLOAD =====

String createPayload() {
  float distance = readDistance();
  float fill = calculateFill(distance);

  float temperature = dht.readTemperature();
  float humidity = dht.readHumidity();

  int gasValue = readGasSensor();

  packetID++;

  String payload = "{";

  payload += "\"bin_id\":\"";
  payload += BIN_ID;
  payload += "\",";

  payload += "\"packet_id\":";
  payload += String(packetID);
  payload += ",";

  payload += "\"uptime_ms\":";
  payload += String(millis());
  payload += ",";

  payload += "\"distance_cm\":";
  payload += jsonNumber(distance);
  payload += ",";

  payload += "\"fill_percent\":";
  payload += jsonNumber(fill);
  payload += ",";

  payload += "\"temperature_c\":";
  payload += jsonNumber(temperature);
  payload += ",";

  payload += "\"humidity\":";
  payload += jsonNumber(humidity);
  payload += ",";

  payload += "\"mq_type\":\"";
  payload += MQ_TYPE;
  payload += "\",";

  payload += "\"gas_raw\":";
  payload += String(gasValue);

  payload += "}";

  return payload;
}

// ===== WIFI AND MQTT RECONNECTION =====

void maintainConnection() {

  if (millis() - lastReconnect < RECONNECT_INTERVAL) {
    return;
  }

  lastReconnect = millis();

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("Reconnecting WiFi...");
    WiFi.reconnect();
    return;
  }

  if (!mqtt.connected()) {
    String clientID = "WasteNode-";
    clientID += BIN_ID;

    Serial.println("Connecting to MQTT...");

    if (mqtt.connect(clientID.c_str())) {
      Serial.println("MQTT connected");
    } else {
      Serial.println("MQTT unavailable");
    }
  }
}

// ===== MQTT TRANSMISSION =====

bool sendMQTT(const String& payload) {

  if (WiFi.status() != WL_CONNECTED ||
      !mqtt.connected()) {
    return false;
  }

  return mqtt.publish(
    MQTT_TOPIC,
    payload.c_str()
  );
}

// ===== LORA TRANSMISSION =====

bool sendLoRa(const String& payload) {

  if (!loraReady) {
    return false;
  }

  // Maximum packet payload size
  if (payload.length() > 255) {
    Serial.println("LoRa payload too large");
    return false;
  }

  if (!LoRa.beginPacket()) {
    return false;
  }

  LoRa.print(payload);

  return LoRa.endPacket() == 1;
}

// ===== AUTOMATIC COMMUNICATION SELECTION =====

void sendData(const String& payload) {

  if (sendMQTT(payload)) {
    Serial.println("[MQTT] " + payload);
    return;
  }

  if (sendLoRa(payload)) {
    Serial.println("[LoRa TX] " + payload);
    return;
  }

  Serial.println("[Transmission failed] " + payload);
}

// ===== SETUP =====

void setup() {

  Serial.begin(115200);

  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  pinMode(MQ_PIN, INPUT);

  digitalWrite(TRIG_PIN, LOW);

  analogReadResolution(12);
  analogSetPinAttenuation(MQ_PIN, ADC_11db);

  dht.begin();

  // Initialize LoRa SPI
  SPI.begin(
    LORA_SCK,
    LORA_MISO,
    LORA_MOSI,
    LORA_NSS
  );

  LoRa.setPins(
    LORA_NSS,
    LORA_RST,
    LORA_DIO0
  );

  loraReady = LoRa.begin(LORA_FREQUENCY);

  if (loraReady) {

    LoRa.setTxPower(5);
    LoRa.setSpreadingFactor(7);
    LoRa.setSignalBandwidth(125E3);
    LoRa.setCodingRate4(5);
    LoRa.setSyncWord(0x12);
    LoRa.enableCrc();

    Serial.println("LoRa initialized");

  } else {
    Serial.println("LoRa initialization failed");
  }

  // Initialize WiFi without blocking
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  // Initialize MQTT
  mqtt.setServer(MQTT_SERVER, MQTT_PORT);
  mqtt.setBufferSize(512);
  mqtt.setSocketTimeout(2);
  mqtt.setKeepAlive(15);

  Serial.print("Node started: ");
  Serial.println(BIN_ID);

  // Offset startup timing between nodes
  delay(random(500, 3000));
}

// ===== MAIN LOOP =====

void loop() {

  maintainConnection();

  if (mqtt.connected()) {
    mqtt.loop();
  }

  if (millis() - lastSample >= SAMPLE_INTERVAL) {

    lastSample = millis();

    String payload = createPayload();

    sendData(payload);

    // Small random offset to reduce
    // simultaneous LoRa transmissions
    delay(random(100, 500));
  }

  delay(10);
}
