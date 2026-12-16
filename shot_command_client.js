/** Staging-only browser client for the authenticated virtual-coin shot API. */

export class ShotCommandClientError extends Error {
  constructor(code, status = 0) {
    super(code);
    this.name = "ShotCommandClientError";
    this.code = code;
    this.status = status;
  }
}

function validateEndpoint(endpoint) {
  let parsed;
  try {
    parsed = new URL(endpoint);
  } catch {
    throw new TypeError("A valid HTTPS shot API URL is required");
  }
  if (
    parsed.protocol !== "https:" ||
    parsed.username ||
    parsed.password ||
    parsed.search ||
    parsed.hash ||
    parsed.pathname !== "/api/shoot"
  ) {
    throw new TypeError("Shot API URL must be an HTTPS /api/shoot endpoint");
  }
  return parsed.href;
}

function validateShot({ x, y, amount }) {
  if (
    typeof x !== "number" ||
    typeof y !== "number" ||
    !Number.isFinite(x) ||
    !Number.isFinite(y) ||
    x < 0 || x > 1 || y < 0 || y > 1
  ) {
    throw new TypeError("Shot coordinates must be finite numbers from 0 to 1");
  }
  if (!Number.isInteger(amount) || amount < 1 || amount > 50) {
    throw new TypeError("Shot amount must be an integer from 1 to 50");
  }
}

export function createShotCommandClient({
  endpoint,
  getInitData,
  fetchImpl = globalThis.fetch,
  createCommandId = () => globalThis.crypto?.randomUUID?.(),
}) {
  const url = validateEndpoint(endpoint);
  if (typeof getInitData !== "function") {
    throw new TypeError("getInitData must be a function");
  }
  if (typeof fetchImpl !== "function") {
    throw new TypeError("A fetch implementation is required");
  }
  if (typeof createCommandId !== "function") {
    throw new TypeError("createCommandId must be a function");
  }

  const balanceUrl = new URL(url);
  balanceUrl.pathname = "/api/balance";

  return Object.freeze({
    async getBalance() {
      const initData = await getInitData();
      if (typeof initData !== "string" || !initData) {
        throw new ShotCommandClientError("telegram_auth_required", 401);
      }
      let response;
      try {
        response = await fetchImpl(balanceUrl.href, {
          method: "GET",
          mode: "cors",
          credentials: "omit",
          cache: "no-store",
          redirect: "error",
          headers: { "X-Telegram-Init-Data": initData },
        });
      } catch {
        throw new ShotCommandClientError("balance_service_unreachable");
      }
      let result;
      try {
        result = await response.json();
      } catch {
        throw new ShotCommandClientError("invalid_balance_service_response", response.status);
      }
      if (!response.ok) {
        const code = typeof result?.detail === "string" ? result.detail : "balance_request_failed";
        throw new ShotCommandClientError(code, response.status);
      }
      if (result?.ok !== true || !Number.isSafeInteger(result.coins) || result.coins < 0 ||
          typeof result.banned !== "boolean") {
        throw new ShotCommandClientError("invalid_balance_service_response", response.status);
      }
      return result;
    },
    async fire({ x, y, amount }) {
      validateShot({ x, y, amount });
      // Ask Telegram for the current initData for every shot; never cache it.
      const initData = await getInitData();
      if (typeof initData !== "string" || !initData) {
        throw new ShotCommandClientError("telegram_auth_required", 401);
      }
      const commandId = createCommandId();
      if (typeof commandId !== "string" || !commandId) {
        throw new ShotCommandClientError("command_id_unavailable");
      }

      let response;
      try {
        response = await fetchImpl(url, {
          method: "POST",
          mode: "cors",
          credentials: "omit",
          cache: "no-store",
          redirect: "error",
          headers: {
            "Content-Type": "application/json",
            "X-Telegram-Init-Data": initData,
          },
          body: JSON.stringify({ command_id: commandId, x, y, amount }),
        });
      } catch {
        throw new ShotCommandClientError("shot_service_unreachable");
      }

      let result;
      try {
        result = await response.json();
      } catch {
        throw new ShotCommandClientError("invalid_shot_service_response", response.status);
      }
      if (!response.ok) {
        const code = typeof result?.detail === "string"
          ? result.detail
          : "shot_request_failed";
        throw new ShotCommandClientError(code, response.status);
      }
      return result;
    },
  });
}
