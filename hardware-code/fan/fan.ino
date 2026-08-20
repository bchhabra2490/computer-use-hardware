#define NODE_ID "fan"

#if __has_include("secrets.h")
#include "secrets.h"
#endif

#include "hardware_node.h"

void setup() {
  nodeAddRelay("fan", RELAY_PIN, RELAY_ACTIVE_LOW, STATUS_LED_PIN);
  hardwareSetup();
}

void loop() {
  hardwareLoop();
}
