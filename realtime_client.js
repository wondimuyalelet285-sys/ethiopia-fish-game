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

  let socket = null;
  let stopped = false;
  let retryCount = 0;
  let retryTimer = null;
  let pingTimer = null;
  let lastSequence = -1;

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
    const delay = Math.floor(ceiling * (0.5 + Math.max(0, Math.min(1, random())) * 0.5));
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
      ws.send(JSON.stringify({ type: "auth", init_data: initData }));
      pingTimer = setInterval(() => {
        if (ws.readyState === WebSocketImpl.OPEN) {
          ws.send(JSON.stringify({ type: "ping" }));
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
      if (event.type === "pong") return;
      if (!Number.isSafeInteger(event.sequence) || event.sequence < 0) {
        ws.close(1002, "invalid event sequence");
        return;
      }
      if (event.type === "snapshot") {
        if (!event.world_id || event.sequence < lastSequence) return;
        lastSequence = event.sequence;
        retryCount = 0;
        onSnapshot(event);
        onStatus({ state: "connected", sequence: lastSequence });
        return;
      }
      if (event.type !== "event") return;
      if (event.sequence <= lastSequence) return; // duplicate or stale event
      if (event.sequence !== lastSequence + 1) {
        // Gateway sends an authoritative snapshot on reconnect. Reconnect now
        // rather than applying an incomplete event stream.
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
      const authRejected = event.code === 1008;
      scheduleReconnect(authRejected ? "authorization_rejected" : "socket_closed", !authRejected);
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
