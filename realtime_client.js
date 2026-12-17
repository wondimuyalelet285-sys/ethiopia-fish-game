/**
 * Reconnecting browser client for the isolated shared-world WebSocket gateway.
 *
 * Not wired into index.html or the live app. The staging launcher must expose
 * /ws/world and the caller must provide fresh Telegram Web App initData.
 */
const MAX_SERVER_MESSAGE_BYTES = 64 * 1024;

export function connectFishWorld({
  url,
  getInitData,
  onSnapshot = () => {},
  onEvent = () => {},
  onStatus = () => {},
  WebSocketImpl = globalThis.WebSocket,
  random = Math.random,
  baseDelayMs = 500,
  maxDelayMs = 15000,
  maxRetries = 8,
  handshakeTimeoutMs = 12000,
  initDataTimeoutMs = 8000,
  pingIntervalMs = 20000,
  pongTimeoutMs = 45000,
}) {
  if (typeof url !== "string" || !url.startsWith("wss://")) {
    throw new TypeError("A secure wss:// URL is required");
  }
  if (typeof getInitData !== "function" || typeof WebSocketImpl !== "function") {
    throw new TypeError("getInitData and WebSocket implementation are required");
  }
  if (!Number.isInteger(maxRetries) || maxRetries < 0 ||
      !Number.isFinite(baseDelayMs) || baseDelayMs < 1 ||
      !Number.isFinite(maxDelayMs) || maxDelayMs < baseDelayMs ||
      !Number.isInteger(handshakeTimeoutMs) || handshakeTimeoutMs < 1000 || handshakeTimeoutMs > 30000 ||
      !Number.isInteger(initDataTimeoutMs) || initDataTimeoutMs < 1000 || initDataTimeoutMs > 30000 ||
      !Number.isInteger(pingIntervalMs) || pingIntervalMs < 1000 || pingIntervalMs > 60000 ||
      !Number.isInteger(pongTimeoutMs) || pongTimeoutMs <= pingIntervalMs || pongTimeoutMs > 120000) {
    throw new TypeError("Invalid reconnect or heartbeat limits");
  }

  let socket = null;
  let stopped = false;
  let retryCount = 0;
  let retryTimer = null;
  let pingTimer = null;
  let handshakeTimer = null;
  let pongTimer = null;
  let lastSequence = -1;
  let currentWorldId = null;

  const clearTimers = () => {
    if (retryTimer !== null) clearTimeout(retryTimer);
    if (pingTimer !== null) clearInterval(pingTimer);
    if (handshakeTimer !== null) clearTimeout(handshakeTimer);
    if (pongTimer !== null) clearTimeout(pongTimer);
    retryTimer = null;
    pingTimer = null;
    handshakeTimer = null;
    pongTimer = null;
  };

  const scheduleReconnect = (reason, retryable = true) => {
    clearTimers();
    socket = null;
    if (stopped) return;
    if (!retryable || retryCount >= maxRetries) {
      onStatus({ state: "disconnected", reason, retrying: false });
      return;
    }
    const ceiling = Math.min(maxDelayMs, baseDelayMs * (2 ** retryCount));
    const jitter = 0.5 + Math.max(0, Math.min(1, random())) * 0.5;
    const delay = Math.floor(ceiling * jitter);
    retryCount += 1;
    onStatus({ state: "reconnecting", reason, retrying: true, attempt: retryCount, delayMs: delay });
    retryTimer = setTimeout(open, delay);
  };

  const open = async () => {
    if (stopped) return;
    onStatus({ state: "connecting" });
    let initData;
    let initDataTimer;
    try {
      // Fetch fresh initData on every connection attempt; never cache it here.
      // A stalled Telegram bridge must not leave the client stuck in
      // "connecting" forever without consuming a bounded retry.
      initData = await Promise.race([
        Promise.resolve().then(getInitData),
        new Promise((_, reject) => {
          initDataTimer = setTimeout(() => reject(new Error("Telegram initData timeout")), initDataTimeoutMs);
        }),
      ]);
    } catch {
      scheduleReconnect("telegram_auth_unavailable");
      return;
    } finally {
      if (initDataTimer !== undefined) clearTimeout(initDataTimer);
    }
    if (stopped) return;
    if (typeof initData !== "string" || !initData) {
      scheduleReconnect("telegram_auth_unavailable");
      return;
    }

    let ws;
    try {
      ws = new WebSocketImpl(url);
      socket = ws;
    } catch {
      scheduleReconnect("socket_creation_failed");
      return;
    }

    ws.addEventListener("open", () => {
      if (stopped || socket !== ws) return;
      try {
        ws.send(JSON.stringify({ type: "auth", init_data: initData }));
      } catch {
        // A transport can close between the open event and the first send.
        // Detach and close it before scheduling a retry to avoid an orphaned
        // authenticated socket remaining open in the background.
        if (socket === ws) socket = null;
        try { ws.close(1012, "auth send failed"); } catch { /* already closed */ }
        scheduleReconnect("auth_send_failed");
        return;
      }
      // A socket that opens but never returns an authoritative snapshot is
      // not considered connected. Bound this handshake before retrying.
      handshakeTimer = setTimeout(() => {
        if (socket === ws && ws.readyState === WebSocketImpl.OPEN) {
          ws.close(1012, "world snapshot timeout");
        }
      }, handshakeTimeoutMs);
      pingTimer = setInterval(() => {
        if (ws.readyState !== WebSocketImpl.OPEN || pongTimer !== null) return;
        try {
          ws.send(JSON.stringify({ type: "ping" }));
          pongTimer = setTimeout(() => {
            pongTimer = null;
            if (socket === ws && ws.readyState === WebSocketImpl.OPEN) {
              ws.close(1012, "heartbeat timeout");
            }
          }, pongTimeoutMs);
        } catch {
          // Do not let a transient send race escape the timer callback.
          ws.close(1012, "ping send failed");
        }
      }, pingIntervalMs);
      onStatus({ state: "authenticating" });
    });

    let snapshotReceivedOnSocket = false;

    ws.addEventListener("message", (message) => {
      if (stopped || socket !== ws || typeof message.data !== "string") return;
      // Mirror the protocol's 64 KiB server-side limit before parsing JSON.
      // Check UTF-16 length first to avoid encoding obviously oversized input.
      if (message.data.length > MAX_SERVER_MESSAGE_BYTES ||
          new TextEncoder().encode(message.data).byteLength > MAX_SERVER_MESSAGE_BYTES) {
        ws.close(1002, "server message too large");
        return;
      }
      let event;
      try {
        event = JSON.parse(message.data);
      } catch {
        ws.close(1002, "invalid server message");
        return;
      }
      // JSON.parse("null") is valid JSON, but dereferencing it below would
      // throw inside the WebSocket event handler instead of closing cleanly.
      if (!event || typeof event !== "object" || Array.isArray(event)) {
        ws.close(1002, "invalid server message");
        return;
      }
      if (event.type === "pong") {
        // The gateway heartbeat frame is intentionally a minimal control
        // message, not a world event. Reject ambiguous or injected fields.
        if (Object.keys(event).length !== 1) {
          ws.close(1002, "invalid pong");
          return;
        }
        if (pongTimer !== null) clearTimeout(pongTimer);
        pongTimer = null;
        return;
      }
      const allowedTypes = new Set(["snapshot", "fish_moved", "fish_removed", "fish_spawned", "shot_resolved"]);
      // Match the server's exact versioned envelope. Unknown top-level fields
      // are rejected rather than silently accepted as future or injected data.
      if (Object.keys(event).length !== 5 ||
          !["v", "world_id", "sequence", "type", "payload"].every((key) =>
            Object.prototype.hasOwnProperty.call(event, key)) ||
          event.v !== 1 || !allowedTypes.has(event.type) ||
          typeof event.world_id !== "string" || !event.world_id || event.world_id.length > 128 ||
          !Number.isSafeInteger(event.sequence) || event.sequence < 0 ||
          !event.payload || typeof event.payload !== "object" || Array.isArray(event.payload)) {
        ws.close(1002, "invalid world event");
        return;
      }
      if (currentWorldId !== null && event.world_id !== currentWorldId) {
        ws.close(1002, "world id changed");
        return;
      }
      if (event.type === "snapshot") {
        // Snapshots have one canonical payload field. Reject unexpected data
        // instead of letting an ambiguous server frame reach game state.
        if (Object.keys(event.payload).length !== 1 ||
            !Object.prototype.hasOwnProperty.call(event.payload, "fish") ||
            !Array.isArray(event.payload.fish)) {
          ws.close(1002, "invalid world snapshot");
          return;
        }
        if (event.sequence < lastSequence ||
            (snapshotReceivedOnSocket && event.sequence === lastSequence)) return;
        try {
          if (onSnapshot(event) === false) {
            ws.close(1002, "invalid world snapshot");
            return;
          }
        } catch {
          ws.close(1002, "invalid world snapshot");
          return;
        }
        currentWorldId = event.world_id;
        lastSequence = event.sequence;
        snapshotReceivedOnSocket = true;
        if (handshakeTimer !== null) clearTimeout(handshakeTimer);
        handshakeTimer = null;
        retryCount = 0;
        onStatus({ state: "connected", worldId: event.world_id, sequence: lastSequence });
        return;
      }
      if (event.sequence <= lastSequence) return; // duplicate or stale event
      if (event.sequence !== lastSequence + 1) {
        // Reconnect to obtain an authoritative snapshot instead of guessing.
        ws.close(1012, "world sequence gap; resnapshot required");
        return;
      }
      try {
        if (onEvent(event) === false) {
          ws.close(1002, "invalid world event");
          return;
        }
      } catch {
        ws.close(1002, "invalid world event");
        return;
      }
      lastSequence = event.sequence;
    });

    ws.addEventListener("error", () => {
      // onclose owns retry scheduling to avoid duplicate timers.
    });
    ws.addEventListener("close", (event) => {
      if (socket !== ws) return;
      // Authentication/policy and protocol failures are terminal. Retrying
      // cannot repair a rejected Origin, banned user, or malformed protocol.
      // Service restart (1012), overload (1013), and network closes may recover.
      const terminal = event.code === 1002 || event.code === 1008;
      const reason = event.code === 1008 ? "policy_closed" :
        event.code === 1002 ? "protocol_closed" : "socket_closed";
      scheduleReconnect(reason, !terminal);
    });
  };

  open();

  return {
    close() {
      stopped = true;
      clearTimers();
      const current = socket;
      socket = null;
      if (current && current.readyState < WebSocketImpl.CLOSING) {
        current.close(1000, "client stopped");
      }
      onStatus({ state: "stopped" });
    },
  };
}
