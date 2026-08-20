#!/usr/bin/env node
"use strict";

const crypto = require("crypto");
const mqtt = require("mqtt");

const host = process.env.MQTT_HOST || "192.168.1.69";
const port = Number(process.env.MQTT_PORT || 1883);
const pingTopic = process.env.MQTT_PING_TOPIC || "debug/ping";
const pongTopic = process.env.MQTT_PONG_TOPIC || "debug/pong";
const timeoutMs = Number(process.env.MQTT_PING_TIMEOUT_MS || 4000);
const id = crypto.randomBytes(4).toString("hex");
const started = Date.now();

const client = mqtt.connect({
  host,
  port,
  protocol: "mqtt",
  clientId: `mac-ping-${id}`,
  connectTimeout: 5000,
  reconnectPeriod: 0,
});

function fail(message) {
  console.error(message);
  client.end(true, () => process.exit(1));
}

client.on("error", (err) => {
  fail(`cannot reach broker ${host}:${port} — ${err.message}`);
});

client.on("connect", () => {
  client.subscribe(pongTopic, { qos: 1 }, (err) => {
    if (err) {
      fail(`subscribe failed: ${err.message}`);
      return;
    }
    const payload = JSON.stringify({ event: "ping", id, t: new Date().toISOString() });
    client.publish(pingTopic, payload, { qos: 1 });
    console.log(`ping ${host}:${port} id=${id}`);
  });
});

client.on("message", (topic, payload) => {
  if (topic !== pongTopic) {
    return;
  }
  let data = {};
  try {
    data = JSON.parse(payload.toString("utf8"));
  } catch {
    fail(`bad pong: ${payload.toString("utf8")}`);
    return;
  }
  if (data.id && data.id !== id) {
    return;
  }
  const ms = Date.now() - started;
  console.log(`pong from ${data.host || "unknown"} via ${data.broker || host}  ${ms}ms`);
  console.log(JSON.stringify(data, null, 2));
  client.end(true, () => process.exit(0));
});

setTimeout(() => {
  fail(
    `no pong within ${timeoutMs}ms — broker at ${host}:${port} is down, unreachable, or ping-node is not running`
  );
}, timeoutMs);
