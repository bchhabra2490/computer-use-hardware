#define NODE_ID "office"
#define NODE_NAME "Office board"

#if __has_include("secrets.h")
#include "secrets.h"
#endif

#include "hardware_node.h"

void setup() {
  // External LED: GPIO 26 → 220–330Ω resistor → LED anode → LED cathode → GND.
  // Active high: ON drives the pin HIGH.
  nodeAddRelay("lamp", RELAY_PIN, false, -1);
  hardwareSetup();
}

void loop() {
  hardwareLoop();
}
