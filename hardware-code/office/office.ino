#define NODE_ID "office"
#define NODE_NAME "Office board"

#if __has_include("secrets.h")
#include "secrets.h"
#endif

#include "hardware_node.h"

void setup() {
  // ESP32-S3 DevKit onboard WS2812 (usually GPIO 48). ON = blue, OFF = dark.
  nodeAddRgb("lamp", RGB_LED_PIN);
  hardwareSetup();
}

void loop() {
  hardwareLoop();
}
