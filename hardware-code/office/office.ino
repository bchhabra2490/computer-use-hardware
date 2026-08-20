#define NODE_ID "office"
#define NODE_NAME "Office board"
#define BLUE_LED_HUNT 1

#if __has_include("secrets.h")
#include "secrets.h"
#endif

#include "hardware_node.h"

void setup() {
  nodeAddRelay("lamp", STATUS_LED_PIN, true, -1);
  hardwareSetup();
}

void loop() {
  hardwareLoop();
}
