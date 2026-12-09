#include <SPI.h>
#include <Wire.h>
#include <RadioLib.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

// RescueNet Radio v0.2.1: same serial protocol as lab firmware.
// A on Pi A, B on Pi B. Reference source; verify on the actual board.
#define NODE_ID "B"
#define LORA_SCK 5
#define LORA_MISO 19
#define LORA_MOSI 27
#define LORA_CS 18
#define LORA_RST 23
#define LORA_DIO0 26
#define LORA_DIO1 32
#define TCXO_EN 12
#define OLED_SDA 21
#define OLED_SCL 22
#define OLED_RST 4

// Conservative guard for current SF7/BW125/CR4/5 settings and <=125-byte packets.
const unsigned long TX_INTERVAL = 35000;
unsigned long lastTx = 0;
bool hasTransmitted = false;
bool oledReady = false;
SX1276 radio = new Module(LORA_CS, LORA_DIO0, LORA_RST, LORA_DIO1);
Adafruit_SSD1306 display(128, 64, &Wire, OLED_RST);

void showStatus(String status, String message) {
  if (!oledReady) return;
  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(2);
  display.setCursor(10, 0);
  display.println("RescueNet");
  display.drawLine(0, 19, 127, 19, SSD1306_WHITE);
  display.setTextSize(1);
  display.setCursor(0, 24);
  display.print("Node: ");
  display.print(NODE_ID);
  display.println(" | 868.3 MHz");
  display.setCursor(0, 36);
  display.println(status);
  display.setCursor(0, 48);
  display.println(message.substring(0, 40));
  display.display();
}

void startListening() {
  int16_t state = radio.startReceive();
  if (state != RADIOLIB_ERR_NONE) {
    Serial.print("ERROR|RX|");
    Serial.println(state);
    showStatus("RADIO ERROR", String(state));
    while (true) delay(1000);
  }
}

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(100);
  delay(500);
  Wire.begin(OLED_SDA, OLED_SCL);
  oledReady = display.begin(SSD1306_SWITCHCAPVCC, 0x3C, true, false);
  showStatus("INITIALIZING", "Starting radio...");
  pinMode(TCXO_EN, OUTPUT);
  digitalWrite(TCXO_EN, HIGH);
  delay(20);
  SPI.begin(LORA_SCK, LORA_MISO, LORA_MOSI, LORA_CS);

  ConfigLoRa_t config{};
  // Match the units used by the installed ConfigLoRa_t implementation.
  if (config.bandwidth > 1000) {
    config.frequency = 868300000;
    config.bandwidth = 125000;
  } else {
    config.frequency = 868.3;
    config.bandwidth = 125.0;
  }
  config.spreadingFactor = 7;
  config.codingRate = 5;
  config.syncWord = 0x12;
  config.power = 5;
  config.preambleLength = 8;
  Serial.print("Frequency: "); Serial.println(config.frequency);
  Serial.print("Bandwidth: "); Serial.println(config.bandwidth);
  int16_t state = radio.begin(config);
  if (state != RADIOLIB_ERR_NONE) {
    Serial.print("ERROR|INIT|");
    Serial.println(state);
    showStatus("RADIO ERROR", String(state));
    while (true) delay(1000);
  }
  startListening();
  lastTx = millis();
  hasTransmitted = true; // Guard also applies after boot, not only after TX.
  showStatus("RADIO READY", "RX ready; TX guard");
  Serial.println("RESCUENET RADIO v0.2.1");
  Serial.print("NODE: "); Serial.println(NODE_ID);
  Serial.println("STATUS: READY");
}

void loop() {
  if (digitalRead(LORA_DIO0) == HIGH) {
    String received;
    int16_t state = radio.readData(received);
    if (state == RADIOLIB_ERR_NONE) {
      float rssi = radio.getRSSI();
      float snr = radio.getSNR();
      String ownPrefix = String("RN|") + NODE_ID + "|";
      if (received.startsWith("RN|") && !received.startsWith(ownPrefix)) {
        Serial.print("RX|"); Serial.println(received);
        Serial.print("RSSI|"); Serial.println(rssi);
        Serial.print("SNR|"); Serial.println(snr);
        String message = received.substring(5);
        if (message.startsWith("D|")) {
          showStatus("RCP DATA RECEIVED", "See local dashboard");
        } else if (message.startsWith("K|")) {
          showStatus("RCP ACK RECEIVED", "See local dashboard");
        } else {
          showStatus("MESSAGE RECEIVED", message);
        }
      }
    } else {
      Serial.print("ERROR|PACKET|"); Serial.println(state);
    }
    startListening();
  }
  if (Serial.available() > 0) {
    String message = Serial.readStringUntil('\n');
    message.trim();
    if (message.length() == 0) return;
    if (message.length() > 120) {
      Serial.println("ERROR|MESSAGE_TOO_LONG");
      return;
    }
    if (hasTransmitted && millis() - lastTx < TX_INTERVAL) {
      Serial.println("ERROR|RADIO_COOLDOWN");
      return;
    }
    String packet = String("RN|") + NODE_ID + "|" + message;
    showStatus("TRANSMITTING", message);
    int16_t state = radio.transmit(packet);
    lastTx = millis();
    hasTransmitted = true;
    if (state == RADIOLIB_ERR_NONE) {
      Serial.print("TX|"); Serial.println(packet);
      showStatus("MESSAGE SENT", message);
    } else {
      Serial.print("ERROR|TX|"); Serial.println(state);
      showStatus("TX FAILED", String(state));
    }
    startListening();
  }
  delay(1);
}
