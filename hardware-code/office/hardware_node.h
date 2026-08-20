#pragma once

// Canonical copy. Arduino IDE only compiles files inside the sketch folder, so
// office/hardware_node.h and fan/hardware_node.h are copies of this file.
// Libraries: PubSubClient (Nick O'Leary). ESP32 board package provides WiFi.h.
//
// Sketch: #define NODE_ID "office", #define NODE_NAME "Office board", then hardwareSetup().

#include <WiFi.h>
#include <WebServer.h>
#include <Preferences.h>
#include <PubSubClient.h>
#include <esp32-hal-rgb-led.h>
#include <sys/time.h>
#include <time.h>

#ifndef NODE_ID
#error "NODE_ID must be defined before including hardware_node.h"
#endif
#ifndef NODE_NAME
#define NODE_NAME NODE_ID
#endif

#ifndef WIFI_SSID
#define WIFI_SSID "YOUR_WIFI_SSID"
#endif
#ifndef WIFI_PASSWORD
#define WIFI_PASSWORD "YOUR_WIFI_PASSWORD"
#endif
#ifndef MQTT_BROKER
#define MQTT_BROKER "192.168.1.69"
#endif
#ifndef MQTT_BROKER_FALLBACK
#define MQTT_BROKER_FALLBACK "raspberrypi.local"
#endif
#ifndef MQTT_PORT
#define MQTT_PORT 1883
#endif
#ifndef MQTT_USER
#define MQTT_USER ""
#endif
#ifndef MQTT_PASSWORD
#define MQTT_PASSWORD ""
#endif

#ifndef RELAY_PIN
#define RELAY_PIN 26
#endif
#ifndef STATUS_LED_PIN
#define STATUS_LED_PIN 2
#endif
#ifndef RELAY_ACTIVE_LOW
#define RELAY_ACTIVE_LOW 1
#endif

#ifndef WIFI_CONNECT_TIMEOUT_MS
#define WIFI_CONNECT_TIMEOUT_MS 20000
#endif
#ifndef MQTT_RECONNECT_MS
#define MQTT_RECONNECT_MS 1000
#endif
#ifndef HELLO_INTERVAL_MS
#define HELLO_INTERVAL_MS 2000
#endif
#ifndef MQTT_BUFFER_SIZE
#define MQTT_BUFFER_SIZE 1024
#endif
#ifndef MAX_COMPONENTS
#define MAX_COMPONENTS 8
#endif
#ifndef RGB_LED_PIN
#define RGB_LED_PIN 48
#endif
#ifndef RGB_BLUE
#define RGB_BLUE 120
#endif
#ifndef NTP_SERVER
#define NTP_SERVER "pool.ntp.org"
#endif
#ifndef BLUE_LED_HUNT
#define BLUE_LED_HUNT 0
#endif

#define COMP_KIND_RELAY 0
#define COMP_KIND_RGB 1

struct HardwareComponent {
  const char* id;
  const char* type;
  int pin;
  int ledPin;
  bool activeLow;
  bool on;
  uint8_t kind;
};

static WiFiClient wifiClient;
static PubSubClient mqtt(wifiClient);
static WebServer setupServer(80);
static Preferences wifiPrefs;
static HardwareComponent components[MAX_COMPONENTS];
static int componentCount = 0;
static unsigned long lastMqttAttemptMs = 0;
static unsigned long lastHelloMs = 0;
static unsigned long lastWifiAttemptMs = 0;
static bool portalMode = false;
static String helloTopic;
static String commandTopic;
static String eventsTopic;

static bool timeSynced() {
  return time(nullptr) > 1700000000;
}

static String isoTimestamp() {
  timeval tv;
  gettimeofday(&tv, nullptr);
  if (tv.tv_sec < 1700000000) {
    return "";
  }
  struct tm tmInfo;
  gmtime_r(&tv.tv_sec, &tmInfo);
  char buf[40];
  snprintf(
      buf,
      sizeof(buf),
      "%04d-%02d-%02dT%02d:%02d:%02d.%03ldZ",
      tmInfo.tm_year + 1900,
      tmInfo.tm_mon + 1,
      tmInfo.tm_mday,
      tmInfo.tm_hour,
      tmInfo.tm_min,
      tmInfo.tm_sec,
      tv.tv_usec / 1000
  );
  return String(buf);
}

static String jsonTimeFields() {
  String fields = ",\"uptime_ms\":";
  fields += String(millis());
  String stamp = isoTimestamp();
  if (stamp.length() > 0) {
    fields += ",\"t\":\"";
    fields += stamp;
    fields += "\"";
  }
  return fields;
}

static void syncTime() {
  configTime(0, 0, NTP_SERVER, "time.nist.gov");
  unsigned long start = millis();
  while (!timeSynced() && millis() - start < 4000) {
    delay(50);
  }
  if (timeSynced()) {
    Serial.printf("NTP %s\n", isoTimestamp().c_str());
  } else {
    Serial.println("NTP not synced yet");
  }
}

static String extractJsonString(const String& json, const char* key) {
  String needle = String("\"") + key + "\"";
  int keyAt = json.indexOf(needle);
  if (keyAt < 0) {
    return "";
  }
  int colon = json.indexOf(':', keyAt + needle.length());
  if (colon < 0) {
    return "";
  }
  int start = colon + 1;
  while (start < (int)json.length() && (json[start] == ' ' || json[start] == '\t')) {
    start++;
  }
  if (start >= (int)json.length()) {
    return "";
  }
  if (json[start] == '"') {
    int end = json.indexOf('"', start + 1);
    if (end < 0) {
      return "";
    }
    return json.substring(start + 1, end);
  }
  int end = start;
  while (end < (int)json.length() && json[end] != ',' && json[end] != '}' && json[end] != ' ') {
    end++;
  }
  return json.substring(start, end);
}

static HardwareComponent* findComponent(const String& id) {
  for (int i = 0; i < componentCount; i++) {
    if (id == components[i].id) {
      return &components[i];
    }
  }
  return nullptr;
}

bool nodeAddRelay(const char* id, int pin, bool activeLow, int ledPin) {
  if (componentCount >= MAX_COMPONENTS || id == nullptr || id[0] == '\0') {
    return false;
  }
  HardwareComponent& component = components[componentCount++];
  component.id = id;
  component.type = "relay";
  component.pin = pin;
  component.ledPin = ledPin;
  component.activeLow = activeLow;
  component.on = false;
  component.kind = COMP_KIND_RELAY;
  return true;
}

bool nodeAddRgb(const char* id, int pin) {
  if (componentCount >= MAX_COMPONENTS || id == nullptr || id[0] == '\0') {
    return false;
  }
  HardwareComponent& component = components[componentCount++];
  component.id = id;
  component.type = "rgb";
  component.pin = pin;
  component.ledPin = -1;
  component.activeLow = false;
  component.on = false;
  component.kind = COMP_KIND_RGB;
  return true;
}

static void driveBlueLeds(bool on) {
#if BLUE_LED_HUNT
  // GPIO 2 is often active-low. Other pins are driven high so a user LED
  // on 4/5/13/18-23/25-27 still lights. UART TX/RX LEDs cannot be held on.
  static const int kLowOn[] = {2};
  static const int kHighOn[] = {4, 5, 13, 18, 19, 21, 22, 23, 25, 26, 27};
  for (int pin : kLowOn) {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, on ? LOW : HIGH);
  }
  for (int pin : kHighOn) {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, on ? HIGH : LOW);
  }
#else
  (void)on;
#endif
}

static void huntBlueLed() {
#if BLUE_LED_HUNT
  static const int kPins[] = {2, 4, 5, 13, 18, 19, 21, 22, 23, 25, 26, 27};
  Serial.println("LED hunt: one GPIO at a time, 0.5s HIGH then 0.5s LOW");
  for (int pin : kPins) {
    pinMode(pin, OUTPUT);
    Serial.printf("LED hunt GPIO %d HIGH\n", pin);
    digitalWrite(pin, HIGH);
    delay(500);
    Serial.printf("LED hunt GPIO %d LOW\n", pin);
    digitalWrite(pin, LOW);
    delay(500);
  }
  Serial.println("LED hunt done");
#endif
}

static void applyOutput(HardwareComponent& component, bool on) {
  component.on = on;
  if (component.kind == COMP_KIND_RGB) {
    if (on) {
      rgbLedWrite(component.pin, 0, 0, RGB_BLUE);
    } else {
      rgbLedWrite(component.pin, 0, 0, 0);
    }
    return;
  }
  pinMode(component.pin, OUTPUT);
  digitalWrite(
      component.pin,
      component.activeLow ? (on ? LOW : HIGH) : (on ? HIGH : LOW)
  );
  if (component.ledPin >= 0) {
    pinMode(component.ledPin, OUTPUT);
    digitalWrite(component.ledPin, on ? HIGH : LOW);
  }
  driveBlueLeds(on);
}

static void latchOutputs() {
  for (int i = 0; i < componentCount; i++) {
    applyOutput(components[i], components[i].on);
  }
}

static String buildHello(bool online) {
  String payload = "{\"v\":1,\"event\":\"hello\",\"node\":\"";
  payload += NODE_ID;
  payload += "\",\"name\":\"";
  payload += NODE_NAME;
  payload += "\",\"online\":";
  payload += online ? "true" : "false";
  payload += ",\"components\":[";
  for (int i = 0; i < componentCount; i++) {
    if (i > 0) {
      payload += ",";
    }
    payload += "{\"id\":\"";
    payload += components[i].id;
    payload += "\",\"type\":\"";
    payload += components[i].type;
    payload += "\",\"actions\":[\"on\",\"off\"]}";
  }
  payload += "]";
  payload += jsonTimeFields();
  payload += "}";
  return payload;
}

static void publishHello(bool online) {
  String payload = buildHello(online);
  mqtt.publish(helloTopic.c_str(), payload.c_str(), true);
}

static void publishEvent(
    const String& requestId,
    const String& component,
    const char* event,
    const char* result,
    const char* error,
    const char* state
) {
  String payload = "{\"v\":1,\"request_id\":\"";
  payload += requestId;
  payload += "\",\"node\":\"";
  payload += NODE_ID;
  payload += "\",\"component\":\"";
  payload += component;
  payload += "\",\"event\":\"";
  payload += event;
  payload += "\"";
  if (result != nullptr) {
    payload += ",\"result\":\"";
    payload += result;
    payload += "\"";
  }
  if (error != nullptr) {
    payload += ",\"error\":\"";
    payload += error;
    payload += "\"";
  }
  if (state != nullptr) {
    payload += ",\"state\":\"";
    payload += state;
    payload += "\"";
  }
  payload += jsonTimeFields();
  payload += "}";
  mqtt.publish(eventsTopic.c_str(), payload.c_str(), false);
  Serial.printf("[%s] event %s\n", NODE_ID, payload.c_str());
}

static void handleCommand(const String& raw) {
  String msg = raw;
  msg.trim();
  if (!msg.startsWith("{")) {
    Serial.printf("[%s] ignored non-json command\n", NODE_ID);
    return;
  }

  String requestId = extractJsonString(msg, "request_id");
  String componentId = extractJsonString(msg, "component");
  String action = extractJsonString(msg, "action");
  requestId.trim();
  componentId.trim();
  action.trim();
  action.toLowerCase();

  if (requestId.length() == 0) {
    Serial.printf("[%s] ignored command without request_id\n", NODE_ID);
    return;
  }
  if (componentId.length() == 0 || action.length() == 0) {
    publishEvent(requestId, componentId, "action_end", "action_failed", "invalid_command", nullptr);
    return;
  }

  publishEvent(requestId, componentId, "msg_received", nullptr, nullptr, nullptr);

  HardwareComponent* component = findComponent(componentId);
  if (component == nullptr) {
    publishEvent(requestId, componentId, "action_end", "action_failed", "unknown_component", nullptr);
    return;
  }
  if (action != "on" && action != "off") {
    publishEvent(requestId, componentId, "action_end", "action_failed", "invalid_action", nullptr);
    return;
  }

  applyOutput(*component, action == "on");
  publishEvent(
      requestId,
      componentId,
      "action_end",
      "action_success",
      nullptr,
      component->on ? "on" : "off"
  );
}

static void onMqttMessage(char* topic, byte* payload, unsigned int length) {
  String message;
  message.reserve(length);
  for (unsigned int i = 0; i < length; i++) {
    message += (char)payload[i];
  }
  Serial.printf("[%s] %s <- %s\n", NODE_ID, topic, message.c_str());
  if (commandTopic == topic) {
    handleCommand(message);
  }
}

static void loadWifiCredentials(String& ssid, String& pass) {
  wifiPrefs.begin("wifi", true);
  ssid = wifiPrefs.getString("ssid", "");
  pass = wifiPrefs.getString("pass", "");
  wifiPrefs.end();
  if (ssid.length() == 0 && strcmp(WIFI_SSID, "YOUR_WIFI_SSID") != 0) {
    ssid = WIFI_SSID;
    pass = WIFI_PASSWORD;
  }
}

static String wifiOptionsHtml() {
  String html;
  int count = WiFi.scanNetworks();
  if (count <= 0) {
    html += "<option value=''>No networks found</option>";
    return html;
  }
  for (int i = 0; i < count; i++) {
    html += "<option value='";
    html += WiFi.SSID(i);
    html += "'>";
    html += WiFi.SSID(i);
    html += "</option>";
  }
  return html;
}

static void startSetupPortal() {
  portalMode = true;
  WiFi.mode(WIFI_AP_STA);
  WiFi.softAP("office-setup", "12345678");
  Serial.print("WiFi setup AP office-setup  pass 12345678  http://");
  Serial.println(WiFi.softAPIP());

  setupServer.on("/", []() {
    String page =
        "<!DOCTYPE html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Lamp WiFi</title></head><body style='font-family:sans-serif;max-width:22rem;margin:2rem auto'>"
        "<h1>Lamp WiFi</h1><p>Join this board to your home network so it can reach MQTT.</p>"
        "<form action='/save' method='GET'>"
        "<label>Network</label><br><select name='ssid' required>";
    page += wifiOptionsHtml();
    page +=
        "</select><br><br><label>Password</label><br>"
        "<input type='password' name='pass'><br><br>"
        "<button type='submit'>Connect</button></form></body></html>";
    setupServer.send(200, "text/html", page);
  });

  setupServer.on("/save", []() {
    String ssid = setupServer.arg("ssid");
    String pass = setupServer.arg("pass");
    wifiPrefs.begin("wifi", false);
    wifiPrefs.putString("ssid", ssid);
    wifiPrefs.putString("pass", pass);
    wifiPrefs.end();
    setupServer.send(200, "text/html", "<html><body><h1>Saved</h1><p>Restarting…</p></body></html>");
    delay(800);
    ESP.restart();
  });

  setupServer.begin();
}

static bool connectWifi() {
  if (WiFi.status() == WL_CONNECTED) {
    WiFi.setSleep(false);
    return true;
  }
  String ssid;
  String pass;
  loadWifiCredentials(ssid, pass);
  if (ssid.length() == 0) {
    Serial.println("No WiFi credentials");
    return false;
  }

  Serial.printf("WiFi connecting to %s\n", ssid.c_str());
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.setAutoReconnect(true);
  WiFi.begin(ssid.c_str(), pass.c_str());
  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED) {
    if (millis() - start > WIFI_CONNECT_TIMEOUT_MS) {
      Serial.println("WiFi timeout");
      return false;
    }
    delay(50);
    mqtt.loop();
    Serial.print(".");
  }
  Serial.println();
  Serial.print("WiFi IP ");
  Serial.println(WiFi.localIP());
  syncTime();
  return true;
}

static bool resolveBroker(const char* host, IPAddress& ip) {
  if (host == nullptr || host[0] == '\0') {
    return false;
  }
  if (ip.fromString(host)) {
    return true;
  }
  return WiFi.hostByName(host, ip) == 1;
}

static bool connectMqtt() {
  if (mqtt.connected()) {
    return true;
  }
  if (millis() - lastMqttAttemptMs < MQTT_RECONNECT_MS) {
    return false;
  }
  lastMqttAttemptMs = millis();

  String clientId = String("esp32-") + NODE_ID;
  String offlineHello = buildHello(false);
  wifiClient.stop();
  wifiClient.setTimeout(10);

  const char* brokerHost = MQTT_BROKER;
  IPAddress brokerIp;
  if (!resolveBroker(brokerHost, brokerIp)) {
    brokerHost = MQTT_BROKER_FALLBACK;
    if (!resolveBroker(brokerHost, brokerIp)) {
      Serial.printf("MQTT resolve failed %s and %s\n", MQTT_BROKER, MQTT_BROKER_FALLBACK);
      return false;
    }
  }
  mqtt.setServer(brokerIp, MQTT_PORT);
  Serial.printf(
      "MQTT connecting to %s:%d (%s) as %s (ip=%s gw=%s)\n",
      brokerHost,
      MQTT_PORT,
      brokerIp.toString().c_str(),
      clientId.c_str(),
      WiFi.localIP().toString().c_str(),
      WiFi.gatewayIP().toString().c_str()
  );

  bool ok;
  if (MQTT_USER[0] != '\0') {
    ok = mqtt.connect(
        clientId.c_str(),
        MQTT_USER,
        MQTT_PASSWORD,
        helloTopic.c_str(),
        1,
        true,
        offlineHello.c_str()
    );
  } else {
    ok = mqtt.connect(
        clientId.c_str(),
        helloTopic.c_str(),
        1,
        true,
        offlineHello.c_str()
    );
  }

  if (!ok) {
    Serial.printf("MQTT failed, rc=%d\n", mqtt.state());
    wifiClient.stop();
    return false;
  }

  mqtt.subscribe(commandTopic.c_str(), 1);
  publishHello(true);
  lastHelloMs = millis();
  Serial.printf("[%s] subscribed to %s\n", NODE_ID, commandTopic.c_str());
  return true;
}

void hardwareSetup() {
  for (int i = 0; i < componentCount; i++) {
    if (components[i].kind == COMP_KIND_RGB) {
      applyOutput(components[i], false);
      continue;
    }
    pinMode(components[i].pin, OUTPUT);
    if (components[i].ledPin >= 0) {
      pinMode(components[i].ledPin, OUTPUT);
    }
    applyOutput(components[i], false);
  }

  helloTopic = String("hw/") + NODE_ID + "/hello";
  commandTopic = String("hw/") + NODE_ID + "/command";
  eventsTopic = String("hw/") + NODE_ID + "/events";

  Serial.begin(115200);
  delay(1500);
  Serial.printf("\nESP32 node=%s components=%d\n", NODE_ID, componentCount);
  huntBlueLed();

  mqtt.setCallback(onMqttMessage);
  mqtt.setKeepAlive(20);
  mqtt.setSocketTimeout(15);
  mqtt.setBufferSize(MQTT_BUFFER_SIZE);

  if (!connectWifi()) {
    startSetupPortal();
    return;
  }
  // WiFi init can release GPIO 2; drive the blue LED on until an off command.
  HardwareComponent* lamp = findComponent("lamp");
  if (lamp != nullptr) {
    applyOutput(*lamp, true);
  }
  connectMqtt();
}

void hardwareLoop() {
  if (portalMode) {
    setupServer.handleClient();
    return;
  }

  if (WiFi.status() == WL_CONNECTED) {
    WiFi.setSleep(false);
    if (!mqtt.connected()) {
      connectMqtt();
    }
  } else if (millis() - lastWifiAttemptMs >= 3000) {
    lastWifiAttemptMs = millis();
    WiFi.setSleep(false);
    WiFi.reconnect();
  }

  latchOutputs();
  mqtt.loop();
  if (mqtt.connected() && millis() - lastHelloMs >= HELLO_INTERVAL_MS) {
    lastHelloMs = millis();
    publishHello(true);
  }
}
