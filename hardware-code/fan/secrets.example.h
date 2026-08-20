#pragma once

#define WIFI_SSID "YOUR_WIFI_SSID"
#define WIFI_PASSWORD "YOUR_WIFI_PASSWORD"

// Raspberry Pi LAN IP running Mosquitto (pi/setup.sh). Not 127.0.0.1.
#define MQTT_BROKER "192.168.1.69"
#define MQTT_PORT 1883
#define MQTT_USER ""
#define MQTT_PASSWORD ""

#define RELAY_PIN 26
#define STATUS_LED_PIN 2
#define RELAY_ACTIVE_LOW 1
