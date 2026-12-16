/**
 * Reconnecting browser client for the isolated shared-world WebSocket gateway.
 *
 * Not wired into index.html or the live app. The staging launcher must expose
 * /ws/world and the caller must provide fresh Telegram Web App initData.
 */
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
}) {
  if (typeof url !== "string" || !url.startsWith("wss://")) {
    throw new TypeError("A secure wss:// URL is required");
  }
  if (typeof getInitData !== "function" || typeof WebSocketImpl !== "function") {
    throw new TypeError("getInitData and WebSocket implementation are required");
  }
  if (!Number.isInteger(maxRetries) || maxRetries < 0 ||
      !Number.isFinite(baseDelayMs) || baseDelayMs < 1 ||
      !Number.isFinite(maxDelayMs) || maxDelayMs < baseDelayMs) {
    throw new TypeError("Invalid reconnect limits");
  }

  let socket = null;
  let stopped = false;
  let retryCount = 0;
  let retryTimer = null;
  let pingTimer = null;
  let lastSequence = -1;
  let currentWorldId = null;

  const clearTimers = () => {
    if (retryTimer !== null) clearTimeout(retryTimer);
    if (pingTimer !== null) clearInterval(pingTimer);
    retryTimer = null;
    pingTimer = null;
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
    try {
      // Fetch fresh initData on every connection attempt; never cache it here.
      initData = await getInitData();
    } catch {
      scheduleReconnect("telegram_auth_unavailable");
      return;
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
      pingTimer = setInterval(() => {
        if (ws.readyState !== WebSocketImpl.OPEN) return;
        try {
          ws.send(JSON.stringify({ type: "ping" }));
        } catch {
          // Do not let a transient send race escape the timer callback.
          ws.close(1012, "ping send failed");
        }
      }, 20000);
      onStatus({ state: "authenticating" });
    });

    ws.addEventListener("message", (message) => {
      if (stopped || socket !== ws || typeof message.data !== "string") return;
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
      if (event.type === "pong") return;
      const allowedTypes = new Set(["snapshot", "fish_moved", "fish_removed", "fish_spawned", "shot_resolved"]);
      if (event.v !== 1 || !allowedTypes.has(event.type) ||
          typeof event.world_id !== "string" || !event.world_id ||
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
        if (event.sequence < lastSequence) return;
        currentWorldId = event.world_id;
        lastSequence = event.sequence;
        retryCount = 0;
        onSnapshot(event);
        onStatus({ state: "connected", worldId: event.world_id, sequence: lastSequence });
        return;
      }
      if (event.sequence <= lastSequence) return; // duplicate or stale event
      if (event.sequence !== lastSequence + 1) {
        // Reconnect to obtain an authoritative snapshot instead of guessing.
        ws.close(1012, "world sequence gap; resnapshot required");
        return;
      }
      lastSequence = event.sequence;
      onEvent(event);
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
