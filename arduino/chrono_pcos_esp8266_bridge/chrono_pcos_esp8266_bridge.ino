/*
  CHRONO-PCOS ESP8266 Wi-Fi serial bridge (optional / experimental)
  ----------------------------------------------------------------
  Feature #45: ESP8266 Wi-Fi.

  This sketch runs on an ESP8266 (NodeMCU/Wemos D1 mini) wired between the
  Arduino Mega and the Python dashboard. It reads the Mega's $CP2 packet
  stream and forwards it to any TCP client (the dashboard), and forwards
  LED/BEEP commands from the dashboard back to the Mega.

  Wiring (ESP8266 <-> Arduino Mega):
    ESP8266 D1 (GPIO5, RX)  <-  Mega TX1 (pin 18)
    ESP8266 D2 (GPIO4, TX)  ->  Mega RX1 (pin 19)  (optional, for LED/BEEP)
    ESP8266 GND             <-> Mega GND
    Power: 5V -> VIN on NodeMCU, or separate supply.

  IMPORTANT: SoftwareSerial is unreliable at 115200 baud. In the Mega
  firmware (chrono_pcos_mega_firmware.ino) change:

      #define BAUD_RATE 115200   ->   #define BAUD_RATE 38400

  before flashing, so the bridge can keep up. 38400 baud still carries the
  ~20 Hz $CP2 packets with room to spare.

  Usage:
    1. Flash this sketch with the Arduino IDE (board: "NodeMCU 1.0
       (ESP-12E Module)") after editing SSID/password/port below.
    2. Start the dashboard:  python -m src.app --tcp 192.168.4.1:8266
       (or type tcp:192.168.4.1:8266 into the dashboard port box).

  Educational use only. Not a medical device.
*/

#include <ESP8266WiFi.h>
#include <SoftwareSerial.h>

// --- user settings -----------------------------------------------------
const char* WIFI_SSID   = "CHRONO-NET";
const char* WIFI_PASS   = "changeme";
const uint16_t TCP_PORT = 8266;
const long BRIDGE_BAUD  = 38400;  // must match Mega BAUD_RATE

// SoftSerial pins: RX=GPIO5 (D1), TX=GPIO4 (D2)
SoftwareSerial megaSerial(5, 4);  // RX, TX

WiFiServer server(TCP_PORT);
WiFiClient client;

unsigned long lastRxMs = 0;

void setup() {
  pinMode(LED_BUILTIN, OUTPUT);
  Serial.begin(115200);          // USB debug output
  megaSerial.begin(BRIDGE_BAUD);
  Serial.println();
  Serial.println("CHRONO-PCOS ESP8266 bridge starting...");

  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("Connecting to WiFi");
  int tries = 0;
  while (WiFi.status() != WL_CONNECTED && tries < 60) {
    delay(500);
    Serial.print(".");
    tries++;
  }
  Serial.println();
  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("WiFi connected, IP: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("WiFi connect failed - continuing; will retry in loop()");
  }

  server.begin();
  server.setNoDelay(true);
  Serial.print("TCP server on port ");
  Serial.println(TCP_PORT);
  lastRxMs = millis();
}

void ensureWiFi() {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("WiFi dropped - reconnecting");
    WiFi.begin(WIFI_SSID, WIFI_PASS);
  }
}

void loop() {
  ensureWiFi();

  // Accept one dashboard client at a time.
  if (!client || !client.connected()) {
    client = server.available();
    if (client) {
      Serial.println("Dashboard connected");
      digitalWrite(LED_BUILTIN, LOW);  // on
    }
  }

  // Mega -> TCP: forward every sensor packet byte.
  while (megaSerial.available()) {
    char c = (char)megaSerial.read();
    Serial.write(c);  // mirror on USB for debugging
    if (client && client.connected()) {
      client.write(c);
    }
    lastRxMs = millis();
  }

  // TCP -> Mega: forward LED/BEEP commands from the dashboard.
  if (client && client.connected() && client.available()) {
    String line = client.readStringUntil('\n');
    line.trim();
    if (line.length() > 0) {
      megaSerial.println(line);
      Serial.print("CMD -> Mega: ");
      Serial.println(line);
    }
  }

  // Blink while no Mega data is flowing (visible link diagnostic).
  if (millis() - lastRxMs > 10000) {
    digitalWrite(LED_BUILTIN, (millis() / 250) % 2 ? HIGH : LOW);
  }

  yield();
}
