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

const SHOT_ENTITY_TYPES = new Set(["fish", "golden_fish", "shark", "scorpion", "strong_scorpion", "bomb"]);

function isValidShotResponse(result, requestedAmount) {
  if (!result || typeof result !== "object" || Array.isArray(result)) return false;
  if (result.ok === false) {
    return typeof result.error === "string" && result.error.length > 0 &&
      result.charged === 0 &&
      (result.coins === undefined || (Number.isSafeInteger(result.coins) && result.coins >= 0));
  }
  if (result.ok !== true ||
      typeof result.hit !== "boolean" ||
      !Number.isInteger(result.amount) || result.amount !== requestedAmount ||
      !Number.isInteger(result.reward) || result.reward < 0 || result.reward > 15000 ||
      !Number.isSafeInteger(result.coins) || result.coins < 0 ||
      typeof result.world_id !== "string" || !result.world_id ||
      !Number.isSafeInteger(result.sequence) || result.sequence < 1) return false;

  const validEntity = result.entity_type === null || SHOT_ENTITY_TYPES.has(result.entity_type);
  const validFishId = result.fish_id === null ||
    (typeof result.fish_id === "string" && result.fish_id.length > 0 && result.fish_id.length <= 64);
  if (!validEntity || !validFishId) return false;
  if (result.hit) {
    if (result.entity_type === null || result.fish_id === null) return false;
    if (result.entity_type === "fish") return result.reward >= 1 && result.reward <= 1000;
    if (result.entity_type === "golden_fish") return result.reward === 80;
    if (result.entity_type === "shark") return result.reward >= 30 && result.reward <= 400;
    if (result.entity_type === "scorpion") return result.reward === 120;
    if (result.entity_type === "strong_scorpion") return result.reward === requestedAmount * 300;
    if (result.entity_type === "bomb") return result.reward === 780;
    return result.reward === 0;
  }
  return result.reward === 0 && result.entity_type === null && result.fish_id === null;
}

async function getInitDataWithTimeout(getInitData, timeoutMs) {
  let timer;
  try {
    return await Promise.race([
      Promise.resolve().then(getInitData),
      new Promise((_, reject) => {
        timer = setTimeout(() => {
          reject(new ShotCommandClientError("telegram_auth_timeout", 408));
        }, timeoutMs);
      }),
    ]);
  } catch (error) {
    if (error instanceof ShotCommandClientError) throw error;
    throw new ShotCommandClientError("telegram_auth_unavailable");
  } finally {
    if (timer !== undefined) clearTimeout(timer);
  }
}

async function fetchWithTimeout(fetchImpl, url, options, timeoutMs, timeoutCode, unreachableCode) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetchImpl(url, { ...options, signal: controller.signal });
  } catch {
    if (controller.signal.aborted) {
      throw new ShotCommandClientError(timeoutCode, 408);
    }
    throw new ShotCommandClientError(unreachableCode);
  } finally {
    clearTimeout(timer);
  }
}

export function createShotCommandClient({
  endpoint,
  getInitData,
  fetchImpl = globalThis.fetch,
  createCommandId = () => globalThis.crypto?.randomUUID?.(),
  requestTimeoutMs = 8000,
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
  if (!Number.isInteger(requestTimeoutMs) || requestTimeoutMs < 1000 || requestTimeoutMs > 30000) {
    throw new TypeError("requestTimeoutMs must be an integer from 1000 to 30000");
  }

  const balanceUrl = new URL(url);
  balanceUrl.pathname = "/api/balance";

  return Object.freeze({
    async getBalance() {
      const initData = await getInitDataWithTimeout(getInitData, requestTimeoutMs);
      if (typeof initData !== "string" || !initData) {
        throw new ShotCommandClientError("telegram_auth_required", 401);
      }
      const response = await fetchWithTimeout(fetchImpl, balanceUrl.href, {
        method: "GET",
        mode: "cors",
        credentials: "omit",
        cache: "no-store",
        redirect: "error",
        headers: { "X-Telegram-Init-Data": initData },
      }, requestTimeoutMs, "balance_service_timeout", "balance_service_unreachable");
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
      // One ID represents one user-intended shot, including safe retries.
      // If the response is lost after the server commits, PostgreSQL returns
      // the stored result for this same ID instead of charging a second time.
      const commandId = createCommandId();
      if (typeof commandId !== "string" || !commandId) {
        throw new ShotCommandClientError("command_id_unavailable");
      }

      let lastError;
      for (let attempt = 0; attempt < 2; attempt += 1) {
        // Telegram initData is refreshed on each attempt; the command ID and
        // immutable shot payload stay identical across retries.
        try {
          const initData = await getInitDataWithTimeout(getInitData, requestTimeoutMs);
          if (typeof initData !== "string" || !initData) {
            throw new ShotCommandClientError("telegram_auth_required", 401);
          }
          const response = await fetchWithTimeout(fetchImpl, url, {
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
          }, requestTimeoutMs, "shot_service_timeout", "shot_service_unreachable");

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
          if (!isValidShotResponse(result, amount)) {
            throw new ShotCommandClientError("invalid_shot_service_response", response.status);
          }
          return result;
        } catch (error) {
          lastError = error;
          const retryable = error instanceof ShotCommandClientError &&
            (error.status === 0 || error.status === 408 || error.status === 429 ||
             error.status >= 500);
          if (!retryable || attempt === 1) throw error;
        }
      }
      throw lastError;
    },
  });
}
