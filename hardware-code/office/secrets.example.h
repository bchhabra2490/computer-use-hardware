#pragma once

// Copy this file to secrets.h in the same sketch folder and fill in WiFi.

#define WIFI_SSID "YOUR_WIFI_SSID"
#define WIFI_PASSWORD "YOUR_WIFI_PASSWORD"

// Raspberry Pi LAN IP running Mosquitto (pi/setup.sh). Not 127.0.0.1, not the Mac.
#define MQTT_BROKER "192.168.1.69"
#define MQTT_PORT 1883
#define MQTT_USER ""
#define MQTT_PASSWORD ""

#define RELAY_PIN 26
#define STATUS_LED_PIN 2
#define RELAY_ACTIVE_LOW 0

// ESP32-S3-DevKitC-1 N16R8 WS2812 is usually GPIO 48 (some boards use 38).
#define RGB_LED_PIN 48
