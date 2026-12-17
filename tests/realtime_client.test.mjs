import test from "node:test";
import assert from "node:assert/strict";
import { connectFishWorld } from "../realtime_client.js";

const wait = (ms = 0) => new Promise((resolve) => setTimeout(resolve, ms));

class FakeWebSocket {
  static OPEN = 1;
  static CLOSING = 2;
  static CLOSED = 3;
  static instances = [];

  constructor(url) {
    this.url = url;
    this.readyState = FakeWebSocket.CONNECTING ?? 0;
    this.listeners = new Map();
    this.sent = [];
    this.closeCalls = [];
    FakeWebSocket.instances.push(this);
  }
  addEventListener(name, callback) {
    const entries = this.listeners.get(name) ?? [];
    entries.push(callback);
    this.listeners.set(name, entries);
  }
  emit(name, value = {}) {
    for (const callback of this.listeners.get(name) ?? []) callback(value);
  }
  send(value) {
    if (this.throwOnSend) throw new Error("simulated send race");
    this.sent.push(value);
  }
  close(code = 1000, reason = "") {
    this.closeCalls.push({ code, reason });
    this.readyState = FakeWebSocket.CLOSED;
    this.emit("close", { code, reason });
  }
  open() {
    this.readyState = FakeWebSocket.OPEN;
    this.emit("open");
  }
  message(value) {
    this.emit("message", { data: JSON.stringify(value) });
  }
  rawMessage(data) {
    this.emit("message", { data });
  }
}
FakeWebSocket.instances = [];

function envelope(sequence, type = "snapshot", worldId = "public-ocean", payload) {
  const body = payload ?? (type === "snapshot" ? { fish: [] } : {});
  return { v: 1, world_id: worldId, sequence, type, payload: body };
}
function resetSockets() { FakeWebSocket.instances = []; }

test("delivers ordered events and ignores duplicate or stale sequence numbers", async () => {
  resetSockets();
  const received = [];
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "fresh-init-data",
    WebSocketImpl: FakeWebSocket,
    onSnapshot: (event) => received.push(["snapshot", event.sequence]),
    onEvent: (event) => received.push([event.type, event.sequence]),
  });
  await wait();
  const socket = FakeWebSocket.instances[0];
  socket.open();
  socket.message(envelope(10));
  socket.message(envelope(10, "fish_moved"));
  socket.message(envelope(9, "fish_removed"));
  socket.message(envelope(11, "fish_moved"));
  assert.deepEqual(received, [["snapshot", 10], ["fish_moved", 11]]);
  client.close();
});

test("sequence gap reconnects and fetches fresh Telegram initData", async () => {
  resetSockets();
  let authCalls = 0;
  const snapshots = [];
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => `init-${++authCalls}`,
    WebSocketImpl: FakeWebSocket,
    random: () => 0,
    baseDelayMs: 2,
    maxDelayMs: 2,
    maxRetries: 2,
    onSnapshot: (event) => snapshots.push(event.sequence),
  });
  await wait();
  const first = FakeWebSocket.instances[0];
  first.open();
  first.message(envelope(20));
  first.message(envelope(22, "fish_moved"));
  assert.equal(first.closeCalls[0]?.code, 1012);
  await wait(10);
  assert.equal(FakeWebSocket.instances.length, 2);
  assert.equal(authCalls, 2);
  const second = FakeWebSocket.instances[1];
  second.open();
  second.message(envelope(22));
  assert.deepEqual(snapshots, [20, 22]);
  client.close();
});

test("preserves the applied sequence across reconnect and resumes after a fresh snapshot", async () => {
  resetSockets();
  const received = [];
  let authCalls = 0;
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => `fresh-${++authCalls}`,
    WebSocketImpl: FakeWebSocket,
    random: () => 0,
    baseDelayMs: 2,
    maxDelayMs: 2,
    maxRetries: 2,
    onSnapshot: (event) => received.push(["snapshot", event.sequence]),
    onEvent: (event) => received.push([event.type, event.sequence]),
  });

  await wait();
  const first = FakeWebSocket.instances[0];
  first.open();
  first.message(envelope(40));
  first.close(1006, "network lost");
  await wait(10);

  assert.equal(FakeWebSocket.instances.length, 2);
  const second = FakeWebSocket.instances[1];
  second.open();
  // A fresh snapshot at the last applied sequence is valid and must not
  // cause already-applied events to be replayed.
  second.message(envelope(40));
  second.message(envelope(40, "fish_moved"));
  second.message(envelope(41, "fish_moved"));

  assert.deepEqual(received, [
    ["snapshot", 40],
    ["snapshot", 40],
    ["fish_moved", 41],
  ]);
  assert.equal(authCalls, 2);
  client.close();
});

test("close cancels reconnect and prevents later connection attempts", async () => {
  resetSockets();
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "init",
    WebSocketImpl: FakeWebSocket,
    baseDelayMs: 2,
    maxDelayMs: 2,
  });
  await wait();
  const socket = FakeWebSocket.instances[0];
  socket.close(1006, "network lost");
  client.close();
  await wait(10);
  assert.equal(FakeWebSocket.instances.length, 1);
});

test("does not retry terminal policy or protocol close codes", async () => {
  for (const code of [1002, 1008]) {
    resetSockets();
    const statuses = [];
    const client = connectFishWorld({
      url: "wss://staging.example/ws/world",
      getInitData: () => "fresh-init-data",
      WebSocketImpl: FakeWebSocket,
      baseDelayMs: 2,
      maxDelayMs: 2,
      onStatus: (status) => statuses.push(status),
    });
    await wait();
    FakeWebSocket.instances[0].close(code, "terminal");
    await wait(10);
    assert.equal(FakeWebSocket.instances.length, 1);
    assert.equal(statuses.at(-1)?.retrying, false);
    client.close();
  }
});

test("retries service restart and overload close codes", async () => {
  for (const code of [1011, 1012, 1013]) {
    resetSockets();
    const client = connectFishWorld({
      url: "wss://staging.example/ws/world",
      getInitData: () => "fresh-init-data",
      WebSocketImpl: FakeWebSocket,
      baseDelayMs: 2,
      maxDelayMs: 2,
      maxRetries: 1,
    });
    await wait();
    FakeWebSocket.instances[0].close(code, "temporary");
    await wait(10);
    assert.equal(FakeWebSocket.instances.length, 2);
    client.close();
  }
});

test("rejects insecure URLs and invalid retry limits", () => {
  assert.throws(() => connectFishWorld({
    url: "ws://staging.example/ws/world",
    getInitData: () => "init",
    WebSocketImpl: FakeWebSocket,
  }), /wss/);
  assert.throws(() => connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "init",
    WebSocketImpl: FakeWebSocket,
    maxRetries: -1,
  }), /reconnect or heartbeat limits/);
});

test("rejects events that switch the authenticated world after snapshot", async () => {
  resetSockets();
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "fresh-init-data",
    WebSocketImpl: FakeWebSocket,
  });
  await wait();
  const socket = FakeWebSocket.instances[0];
  socket.open();
  socket.message(envelope(5, "snapshot", "world-a"));
  socket.message(envelope(6, "fish_moved", "world-b"));
  assert.equal(socket.closeCalls[0]?.code, 1002);
  client.close();
});

test("delivers every supported event type in contiguous sequence", async () => {
  resetSockets();
  const types = [];
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "fresh-init-data",
    WebSocketImpl: FakeWebSocket,
    onEvent: (event) => types.push(event.type),
  });
  await wait();
  const socket = FakeWebSocket.instances[0];
  socket.open();
  socket.message(envelope(1));
  socket.message(envelope(2, "fish_moved"));
  socket.message(envelope(3, "fish_removed"));
  socket.message(envelope(4, "fish_spawned"));
  socket.message(envelope(5, "shot_resolved"));
  assert.deepEqual(types, ["fish_moved", "fish_removed", "fish_spawned", "shot_resolved"]);
  client.close();
});


test("rejects server messages larger than the protocol byte limit before JSON parsing", async () => {
  resetSockets();
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "fresh-init-data",
    WebSocketImpl: FakeWebSocket,
  });
  await wait();
  const socket = FakeWebSocket.instances[0];
  socket.open();
  socket.rawMessage(" ".repeat(64 * 1024 + 1));
  assert.equal(socket.closeCalls[0]?.code, 1002);
  assert.equal(socket.closeCalls[0]?.reason, "server message too large");
  await wait(10);
  assert.equal(FakeWebSocket.instances.length, 1, "protocol violation must not reconnect");
  client.close();
});

test("rejects multibyte server messages over the byte limit even below the UTF-16 length limit", async () => {
  resetSockets();
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "fresh-init-data",
    WebSocketImpl: FakeWebSocket,
  });
  await wait();
  const socket = FakeWebSocket.instances[0];
  socket.open();
  const oversizedUtf8 = "é".repeat(32 * 1024 + 1);
  assert.ok(oversizedUtf8.length <= 64 * 1024);
  assert.ok(new TextEncoder().encode(oversizedUtf8).byteLength > 64 * 1024);
  socket.rawMessage(oversizedUtf8);
  assert.equal(socket.closeCalls[0]?.code, 1002);
  assert.equal(socket.closeCalls[0]?.reason, "server message too large");
  await wait(10);
  assert.equal(FakeWebSocket.instances.length, 1, "protocol violation must not reconnect");
  client.close();
});

test("closes cleanly on valid JSON values that are not event objects", async () => {
  for (const raw of ["null", "[]", '"text"', "42"]) {
    resetSockets();
    const client = connectFishWorld({
      url: "wss://staging.example/ws/world",
      getInitData: () => "fresh-init-data",
      WebSocketImpl: FakeWebSocket,
    });
    await wait();
    const socket = FakeWebSocket.instances[0];
    socket.open();
    socket.rawMessage(raw);
    assert.equal(socket.closeCalls[0]?.code, 1002, raw);
    client.close();
  }
});


test("recovers when the transport rejects the initial auth send", async () => {
  resetSockets();
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "fresh-init-data",
    WebSocketImpl: FakeWebSocket,
    baseDelayMs: 2,
    maxDelayMs: 2,
    maxRetries: 1,
  });
  await wait();
  const first = FakeWebSocket.instances[0];
  first.throwOnSend = true;
  first.open();
  assert.equal(first.closeCalls[0]?.code, 1012);
  await wait(10);
  assert.equal(FakeWebSocket.instances.length, 2);
  client.close();
});

test("reconnects when an open socket never supplies an authoritative snapshot", async () => {
  resetSockets();
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "fresh-init-data",
    WebSocketImpl: FakeWebSocket,
    handshakeTimeoutMs: 1000,
    baseDelayMs: 2,
    maxDelayMs: 2,
    maxRetries: 1,
  });
  await wait();
  const first = FakeWebSocket.instances[0];
  first.open();
  await wait(1010);
  assert.equal(first.closeCalls[0]?.code, 1012);
  await wait(10);
  assert.equal(FakeWebSocket.instances.length, 2);
  client.close();
});

test("closes and reconnects when a ping receives no pong", async () => {
  resetSockets();
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "fresh-init-data",
    WebSocketImpl: FakeWebSocket,
    handshakeTimeoutMs: 2000,
    pingIntervalMs: 1000,
    pongTimeoutMs: 1100,
    baseDelayMs: 2,
    maxDelayMs: 2,
    maxRetries: 1,
  });
  await wait();
  const first = FakeWebSocket.instances[0];
  first.open();
  first.message(envelope(1));
  await wait(2150);
  assert.equal(first.closeCalls.some((call) => call.code === 1012 && call.reason === "heartbeat timeout"), true);
  assert.equal(FakeWebSocket.instances.length, 2);
  client.close();
});

test("clears heartbeat timeout after receiving pong", async () => {
  resetSockets();
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "fresh-init-data",
    WebSocketImpl: FakeWebSocket,
    handshakeTimeoutMs: 2000,
    pingIntervalMs: 1000,
    pongTimeoutMs: 1500,
    baseDelayMs: 2,
    maxDelayMs: 2,
    maxRetries: 1,
  });
  await wait();
  const socket = FakeWebSocket.instances[0];
  socket.open();
  socket.message(envelope(1));
  await wait(1050);
  socket.message({ type: "pong" });
  await wait(550);
  assert.equal(socket.closeCalls.length, 0);
  client.close();
});


test("rejects snapshots with missing, malformed, or unexpected payload fields", async () => {
  const invalidPayloads = [
    {},
    { fish: null },
    { fish: [], injected: true },
  ];
  for (const payload of invalidPayloads) {
    resetSockets();
    const snapshots = [];
    const client = connectFishWorld({
      url: "wss://staging.example/ws/world",
      getInitData: () => "fresh-init-data",
      WebSocketImpl: FakeWebSocket,
      onSnapshot: (event) => snapshots.push(event.sequence),
    });
    await wait();
    const socket = FakeWebSocket.instances[0];
    socket.open();
    socket.message(envelope(1, "snapshot", "public-ocean", payload));
    assert.equal(socket.closeCalls[0]?.code, 1002);
    assert.equal(socket.closeCalls[0]?.reason, "invalid world snapshot");
    assert.deepEqual(snapshots, []);
    client.close();
  }
});

test("closes when the game rejects an authoritative snapshot", async () => {
  resetSockets();
  const statuses = [];
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "fresh-init-data",
    WebSocketImpl: FakeWebSocket,
    onSnapshot: () => false,
    onStatus: (status) => statuses.push(status),
  });
  await wait();
  const socket = FakeWebSocket.instances[0];
  socket.open();
  socket.message(envelope(1));
  assert.equal(socket.closeCalls[0]?.code, 1002);
  assert.equal(socket.closeCalls[0]?.reason, "invalid world snapshot");
  assert.equal(statuses.some((status) => status.state === "connected"), false);
  client.close();
});

test("closes when the game rejects or throws while applying a world event", async () => {
  for (const onEvent of [() => false, () => { throw new Error("invalid event"); }]) {
    resetSockets();
    const statuses = [];
    const client = connectFishWorld({
      url: "wss://staging.example/ws/world",
      getInitData: () => "fresh-init-data",
      WebSocketImpl: FakeWebSocket,
      onEvent,
      onStatus: (status) => statuses.push(status),
    });
    await wait();
    const socket = FakeWebSocket.instances[0];
    socket.open();
    socket.message(envelope(1));
    socket.message(envelope(2, "fish_moved"));
    assert.equal(socket.closeCalls[0]?.code, 1002);
    assert.equal(socket.closeCalls[0]?.reason, "invalid world event");
    assert.equal(statuses.some((status) => status.state === "connected" && status.sequence === 2), false);
    client.close();
  }
});

test("rejects world events with extra envelope fields or oversized world IDs", async () => {
  for (const event of [
    { ...envelope(1), injected: true },
    envelope(1, "snapshot", "w".repeat(129)),
  ]) {
    resetSockets();
    const client = connectFishWorld({
      url: "wss://staging.example/ws/world",
      getInitData: () => "fresh-init-data",
      WebSocketImpl: FakeWebSocket,
    });
    await wait();
    const socket = FakeWebSocket.instances[0];
    socket.open();
    socket.message(event);
    assert.equal(socket.closeCalls[0]?.code, 1002);
    assert.equal(socket.closeCalls[0]?.reason, "invalid world event");
    client.close();
  }
});

test("rejects pong control frames with unexpected fields", async () => {
  resetSockets();
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "fresh-init-data",
    WebSocketImpl: FakeWebSocket,
  });
  await wait();
  const socket = FakeWebSocket.instances[0];
  socket.open();
  socket.message(envelope(1));
  socket.message({ type: "pong", sequence: 999, payload: { injected: true } });
  assert.equal(socket.closeCalls[0]?.code, 1002);
  assert.equal(socket.closeCalls[0]?.reason, "invalid pong");
  client.close();
});


test("does not create a socket when the client is closed while Telegram initData is pending", async () => {
  resetSockets();
  let resolveInitData;
  const pending = new Promise((resolve) => { resolveInitData = resolve; });
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => pending,
    WebSocketImpl: FakeWebSocket,
  });
  client.close();
  resolveInitData("late-init-data");
  await wait(5);
  assert.equal(FakeWebSocket.instances.length, 0);
});

test("times out a stalled Telegram initData provider and retries with a fresh value", async () => {
  resetSockets();
  let authCalls = 0;
  const statuses = [];
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => {
      authCalls += 1;
      if (authCalls === 1) return new Promise(() => {});
      return "fresh-after-timeout";
    },
    WebSocketImpl: FakeWebSocket,
    random: () => 0,
    baseDelayMs: 2,
    maxDelayMs: 2,
    maxRetries: 1,
    initDataTimeoutMs: 1000,
    onStatus: (status) => statuses.push(status),
  });

  await wait(1020);
  assert.equal(authCalls, 2);
  assert.equal(FakeWebSocket.instances.length, 1);
  assert.equal(FakeWebSocket.instances[0].sent.length, 0);
  assert.equal(statuses.some((status) =>
    status.state === "reconnecting" && status.reason === "telegram_auth_unavailable"
  ), true);
  client.close();
});

test("ignores a late initData result after its timeout retry has started", async () => {
  resetSockets();
  let authCalls = 0;
  let resolveFirst;
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => {
      authCalls += 1;
      if (authCalls === 1) {
        return new Promise((resolve) => { resolveFirst = resolve; });
      }
      return "fresh-after-timeout";
    },
    WebSocketImpl: FakeWebSocket,
    random: () => 0,
    baseDelayMs: 2,
    maxDelayMs: 2,
    maxRetries: 1,
    initDataTimeoutMs: 1000,
  });

  await wait(1020);
  assert.equal(authCalls, 2);
  assert.equal(FakeWebSocket.instances.length, 1);
  resolveFirst("late-stale-init-data");
  await wait(20);
  assert.equal(FakeWebSocket.instances.length, 1);
  assert.deepEqual(FakeWebSocket.instances[0].sent, []);
  client.close();
});

test("rejects an unbounded Telegram initData timeout", () => {
  assert.throws(() => connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "init",
    WebSocketImpl: FakeWebSocket,
    initDataTimeoutMs: 30001,
  }), /reconnect or heartbeat limits/);
});

test("retries unavailable Telegram initData and requests a fresh value on the next attempt", async () => {
  resetSockets();
  let authCalls = 0;
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => {
      authCalls += 1;
      if (authCalls === 1) throw new Error("Telegram initData unavailable");
      return "fresh-init-data";
    },
    WebSocketImpl: FakeWebSocket,
    random: () => 0,
    baseDelayMs: 2,
    maxDelayMs: 2,
    maxRetries: 1,
  });
  await wait(10);
  assert.equal(authCalls, 2);
  assert.equal(FakeWebSocket.instances.length, 1);
  assert.equal(FakeWebSocket.instances[0].url, "wss://staging.example/ws/world");
  client.close();
});

test("ignores duplicate close notifications and schedules only one reconnect", async () => {
  resetSockets();
  const statuses = [];
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "fresh-init-data",
    WebSocketImpl: FakeWebSocket,
    random: () => 0,
    baseDelayMs: 5,
    maxDelayMs: 5,
    maxRetries: 1,
    onStatus: (status) => statuses.push(status),
  });
  await wait();
  const first = FakeWebSocket.instances[0];
  first.close(1006, "network lost");
  first.emit("close", { code: 1006, reason: "duplicate notification" });
  await wait(15);
  assert.equal(FakeWebSocket.instances.length, 2);
  assert.equal(statuses.filter((status) => status.state === "reconnecting").length, 1);
  client.close();
});


test("accepts a valid server message exactly at the protocol byte limit", async () => {
  resetSockets();
  const snapshots = [];
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "fresh-init-data",
    WebSocketImpl: FakeWebSocket,
    onSnapshot: (event) => snapshots.push(event.sequence),
  });
  await wait();
  const socket = FakeWebSocket.instances[0];
  socket.open();
  const validJson = JSON.stringify(envelope(7));
  const paddingBytes = 64 * 1024 - new TextEncoder().encode(validJson).byteLength;
  assert.ok(paddingBytes >= 0);
  const exactLimitMessage = validJson + " ".repeat(paddingBytes);
  assert.equal(new TextEncoder().encode(exactLimitMessage).byteLength, 64 * 1024);
  socket.rawMessage(exactLimitMessage);
  assert.deepEqual(snapshots, [7]);
  assert.equal(socket.closeCalls.length, 0);
  client.close();
});

test("ignores duplicate same-sequence snapshots on one socket", async () => {
  resetSockets();
  const snapshots = [];
  const statuses = [];
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "fresh-init-data",
    WebSocketImpl: FakeWebSocket,
    onSnapshot: (event) => snapshots.push(event.sequence),
    onStatus: (status) => statuses.push(status),
  });
  await wait();
  const socket = FakeWebSocket.instances[0];
  socket.open();
  socket.message(envelope(12));
  socket.message(envelope(12));
  socket.message(envelope(13, "fish_moved"));
  assert.deepEqual(snapshots, [12]);
  assert.equal(statuses.filter((status) => status.state === "connected").length, 1);
  client.close();
});



test("ignores a regressing reconnect snapshot and accepts the current authoritative sequence", async () => {
  resetSockets();
  const received = [];
  const client = connectFishWorld({
    url: "wss://staging.example/ws/world",
    getInitData: () => "fresh-init-data",
    WebSocketImpl: FakeWebSocket,
    random: () => 0,
    baseDelayMs: 2,
    maxDelayMs: 2,
    maxRetries: 2,
    onSnapshot: (event) => received.push(event.sequence),
  });

  await wait();
  const first = FakeWebSocket.instances[0];
  first.open();
  first.message(envelope(50));
  first.close(1006, "network lost");
  await wait(10);

  const second = FakeWebSocket.instances[1];
  second.open();
  second.message(envelope(49));
  assert.deepEqual(received, [50], "older snapshot must not roll back the applied world");
  second.message(envelope(50));
  assert.deepEqual(received, [50, 50], "current sequence snapshot safely resynchronizes");
  second.message(envelope(51, "fish_moved"));
  client.close();
});
