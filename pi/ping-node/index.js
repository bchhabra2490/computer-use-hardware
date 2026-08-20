#!/usr/bin/env node
"use strict";

const os = require("os");
const mqtt = require("mqtt");

const host = process.env.MQTT_HOST || "127.0.0.1";
const port = Number(process.env.MQTT_PORT || 1883);
const pingTopic = process.env.MQTT_PING_TOPIC || "debug/ping";
const pongTopic = process.env.MQTT_PONG_TOPIC || "debug/pong";

const client = mqtt.connect({
  host,
  port,
  protocol: "mqtt",
  clientId: `pi-ping-${os.hostname()}`,
  keepalive: 20,
  reconnectPeriod: 2000,
  connectTimeout: 8000,
});

client.on("connect", () => {
  console.log(`connected ${host}:${port}  sub ${pingTopic}  pub ${pongTopic}`);
  client.subscribe(pingTopic, { qos: 1 }, (err) => {
    if (err) {
      console.error("subscribe failed", err.message);
    }
  });
});

client.on("message", (topic, payload) => {
  if (topic !== pingTopic) {
    return;
  }
  let request = {};
  try {
    request = JSON.parse(payload.toString("utf8") || "{}");
  } catch {
    request = { raw: payload.toString("utf8") };
  }
  const reply = {
    ok: true,
    event: "pong",
    id: request.id || "",
    host: os.hostname(),
    broker: `${host}:${port}`,
    t: new Date().toISOString(),
  };
  client.publish(pongTopic, JSON.stringify(reply), { qos: 1 }, (err) => {
    if (err) {
      console.error("pong publish failed", err.message);
      return;
    }
    console.log(`pong id=${reply.id || "-"}`);
  });
});

client.on("offline", () => {
  console.error("offline — broker not reachable");
});

client.on("error", (err) => {
  console.error("mqtt error", err.message);
});

function shutdown() {
  client.end(true, () => process.exit(0));
}

process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);
