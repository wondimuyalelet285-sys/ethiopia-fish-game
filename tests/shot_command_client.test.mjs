import assert from "node:assert/strict";
import test from "node:test";

import {
  createShotCommandClient,
  ShotCommandClientError,
} from "../shot_command_client.js";

function response(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    async json() { return body; },
  };
}

test("uses fresh Telegram initData for every shot and sends no player identity", async () => {
  const requests = [];
  let authCount = 0;
  let commandCount = 0;
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => `fresh-init-${++authCount}`,
    createCommandId: () => `command-${++commandCount}`,
    fetchImpl: async (url, options) => {
      requests.push({ url, options });
      return response(200, { ok: true, hit: false, amount: 5, reward: 0, entity_type: null, coins: 95, world_id: "test-world", sequence: 1, fish_id: null });
    },
  });

  await client.fire({ x: 0.2, y: 0.8, amount: 5 });
  await client.fire({ x: 0.4, y: 0.6, amount: 10 });

  assert.equal(requests.length, 2);
  assert.equal(requests[0].options.headers["X-Telegram-Init-Data"], "fresh-init-1");
  assert.equal(requests[1].options.headers["X-Telegram-Init-Data"], "fresh-init-2");
  assert.equal(requests[0].options.credentials, "omit");
  assert.equal(requests[0].options.cache, "no-store");
  assert.equal(requests[0].options.redirect, "error");
  assert.deepEqual(JSON.parse(requests[0].options.body), {
    command_id: "command-1",
    x: 0.2,
    y: 0.8,
    amount: 5,
  });
  assert.deepEqual(Object.keys(JSON.parse(requests[1].options.body)).sort(), [
    "amount", "command_id", "x", "y",
  ]);
});

test("rejects a successful response with a different shot amount", async () => {
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => "signed-init-data",
    createCommandId: () => "command-wrong-amount",
    fetchImpl: async () => response(200, {
      ok: true, hit: false, amount: 2, reward: 0, entity_type: null,
      coins: 95, world_id: "test-world", sequence: 1, fish_id: null,
    }),
  });
  await assert.rejects(
    client.fire({ x: 0.5, y: 0.5, amount: 1 }),
    (error) => error instanceof ShotCommandClientError &&
      error.code === "invalid_shot_service_response",
  );
});

test("rejects a hit with a reward outside its authoritative entity profile", async () => {
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => "signed-init-data",
    createCommandId: () => "command-wrong-reward",
    fetchImpl: async () => response(200, {
      ok: true, hit: true, amount: 3, reward: 81, entity_type: "golden_fish",
      coins: 178, world_id: "test-world", sequence: 2, fish_id: "gold-1",
    }),
  });
  await assert.rejects(
    client.fire({ x: 0.5, y: 0.5, amount: 3 }),
    (error) => error instanceof ShotCommandClientError &&
      error.code === "invalid_shot_service_response",
  );
});

test("rejects malformed successful shot responses without retrying", async () => {\n  let calls = 0;\n  const client = createShotCommandClient({\n    endpoint: "https://fish-staging.example.test/api/shoot",\n    getInitData: async () => "signed-init-data",\n    createCommandId: () => "command-invalid-response",\n    fetchImpl: async () => { calls += 1; return response(200, { ok: true, hit: true, coins: -1 }); },\n  });\n  await assert.rejects(\n    client.fire({ x: 0.5, y: 0.5, amount: 1 }),\n    (error) => error instanceof ShotCommandClientError &&\n      error.code === "invalid_shot_service_response" && error.status === 200,\n  );\n  assert.equal(calls, 1);\n});\n\ntest("loads the balance with fresh Telegram initData and no player ID", async () => {
  const requests = [];
  let authCount = 0;
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => `fresh-balance-init-${++authCount}`,
    fetchImpl: async (url, options) => {
      requests.push({ url, options });
      return response(200, { ok: true, coins: 123, banned: false });
    },
  });
  const result = await client.getBalance();
  assert.deepEqual(result, { ok: true, coins: 123, banned: false });
  assert.equal(requests[0].url, "https://fish-staging.example.test/api/balance");
  assert.equal(requests[0].options.method, "GET");
  assert.equal(requests[0].options.headers["X-Telegram-Init-Data"], "fresh-balance-init-1");
  assert.equal(requests[0].options.credentials, "omit");
  assert.equal(requests[0].options.cache, "no-store");
  assert.equal("player_id" in requests[0].options, false);
});

test("rejects malformed balance responses", async () => {
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => "signed-init-data",
    fetchImpl: async () => response(200, { ok: true, coins: -1, banned: false }),
  });
  await assert.rejects(
    client.getBalance(),
    (error) => error instanceof ShotCommandClientError &&
      error.code === "invalid_balance_service_response",
  );
});

test("surfaces an uninitialized player account as a stable API error", async () => {
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => "signed-init-data",
    fetchImpl: async () => response(404, { detail: "player_account_not_initialized" }),
  });
  await assert.rejects(
    client.getBalance(),
    (error) => error instanceof ShotCommandClientError &&
      error.code === "player_account_not_initialized" && error.status === 404,
  );
});

test("requires Telegram initData before sending a shot", async () => {
  let calls = 0;
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => "",
    createCommandId: () => "command-1",
    fetchImpl: async () => { calls += 1; return response(200, {}); },
  });

  await assert.rejects(
    client.fire({ x: 0.5, y: 0.5, amount: 1 }),
    (error) => error instanceof ShotCommandClientError && error.code === "telegram_auth_required",
  );
  assert.equal(calls, 0);
});

test("rejects invalid coordinates and amounts before network access", async () => {
  let calls = 0;
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => "signed-init-data",
    createCommandId: () => "command-1",
    fetchImpl: async () => { calls += 1; return response(200, {}); },
  });

  for (const shot of [
    { x: -0.1, y: 0.5, amount: 1 },
    { x: 0.5, y: 1.1, amount: 1 },
    { x: true, y: 0.5, amount: 1 },
    { x: 0.5, y: 0.5, amount: 0 },
    { x: 0.5, y: 0.5, amount: 51 },
    { x: 0.5, y: 0.5, amount: 1.5 },
  ]) {
    await assert.rejects(client.fire(shot), TypeError);
  }
  assert.equal(calls, 0);
});

test("requires an HTTPS /api/shoot endpoint", () => {
  for (const endpoint of [
    "http://fish-staging.example.test/api/shoot",
    "https://user:pass@fish-staging.example.test/api/shoot",
    "https://fish-staging.example.test/api/shoot?token=secret",
    "https://fish-staging.example.test/other",
  ]) {
    assert.throws(() => createShotCommandClient({
      endpoint,
      getInitData: async () => "x",
      fetchImpl: async () => response(200, {}),
    }), TypeError);
  }
});

test("maps server errors without retrying or leaking request data", async () => {
  let calls = 0;
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => "signed-init-data",
    createCommandId: () => "command-1",
    fetchImpl: async () => { calls += 1; return response(403, { detail: "origin_not_allowed" }); },
  });

  await assert.rejects(
    client.fire({ x: 0.5, y: 0.5, amount: 1 }),
    (error) => error instanceof ShotCommandClientError &&
      error.status === 403 && error.code === "origin_not_allowed",
  );
  assert.equal(calls, 1);
});

test("retries an ambiguous timeout with the same idempotency key", async () => {
  let calls = 0;
  let receivedSignal;
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => "signed-init-data",
    createCommandId: () => "command-timeout",
    requestTimeoutMs: 1000,
    fetchImpl: async (_url, options) => {
      calls += 1;
      receivedSignal = options.signal;
      return new Promise((_resolve, reject) => {
        options.signal.addEventListener("abort", () => reject(new Error("aborted")), { once: true });
      });
    },
  });
  await assert.rejects(
    client.fire({ x: 0.5, y: 0.5, amount: 1 }),
    (error) => error instanceof ShotCommandClientError &&
      error.code === "shot_service_timeout" && error.status === 408,
  );
  assert.equal(calls, 2);
  assert.equal(receivedSignal.aborted, true);
});

test("reuses the same command ID after a lost response so the server can replay its result", async () => {
  const bodies = [];
  let authCount = 0;
  let commandCount = 0;
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => `fresh-init-${++authCount}`,
    createCommandId: () => `stable-command-${++commandCount}`,
    fetchImpl: async (_url, options) => {
      bodies.push({
        body: JSON.parse(options.body),
        auth: options.headers["X-Telegram-Init-Data"],
      });
      if (bodies.length === 1) throw new Error("response lost after server commit");
      return response(200, { ok: true, hit: true, amount: 5, reward: 9, entity_type: "fish", coins: 104, world_id: "test-world", sequence: 2, fish_id: "fish-1" });
    },
  });

  const result = await client.fire({ x: 0.4, y: 0.6, amount: 5 });
  assert.deepEqual(result, { ok: true, hit: true, coins: 104 });
  assert.equal(commandCount, 1);
  assert.equal(bodies.length, 2);
  assert.deepEqual(bodies[0].body, bodies[1].body);
  assert.equal(bodies[0].auth, "fresh-init-1");
  assert.equal(bodies[1].auth, "fresh-init-2");
});

test("bounds request timeout configuration", () => {
  for (const requestTimeoutMs of [0, 999, 30001, 1.5]) {
    assert.throws(() => createShotCommandClient({
      endpoint: "https://fish-staging.example.test/api/shoot",
      getInitData: async () => "signed-init-data",
      fetchImpl: async () => response(200, {}),
      requestTimeoutMs,
    }), /requestTimeoutMs/);
  }
});
\n  let calls = 0;\n  const client = createShotCommandClient({\n    endpoint: "https://fish-staging.example.test/api/shoot",\n    getInitData: async () => "signed-init-data",\n    createCommandId: () => "command-invalid-response",\n    fetchImpl: async () => { calls += 1; return response(200, { ok: true, hit: true, coins: -1 }); },\n  });\n  await assert.rejects(\n    client.fire({ x: 0.5, y: 0.5, amount: 1 }),\n    (error) => error instanceof ShotCommandClientError &&\n      error.code === "invalid_shot_service_response" && error.status === 200,\n  );\n  assert.equal(calls, 1);\n});\n\ntest("loads the balance with fresh Telegram initData and no player ID", async () => {
  const requests = [];
  let authCount = 0;
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => `fresh-balance-init-${++authCount}`,
    fetchImpl: async (url, options) => {
      requests.push({ url, options });
      return response(200, { ok: true, coins: 123, banned: false });
    },
  });
  const result = await client.getBalance();
  assert.deepEqual(result, { ok: true, coins: 123, banned: false });
  assert.equal(requests[0].url, "https://fish-staging.example.test/api/balance");
  assert.equal(requests[0].options.method, "GET");
  assert.equal(requests[0].options.headers["X-Telegram-Init-Data"], "fresh-balance-init-1");
  assert.equal(requests[0].options.credentials, "omit");
  assert.equal(requests[0].options.cache, "no-store");
  assert.equal("player_id" in requests[0].options, false);
});

test("rejects malformed balance responses", async () => {
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => "signed-init-data",
    fetchImpl: async () => response(200, { ok: true, coins: -1, banned: false }),
  });
  await assert.rejects(
    client.getBalance(),
    (error) => error instanceof ShotCommandClientError &&
      error.code === "invalid_balance_service_response",
  );
});

test("surfaces an uninitialized player account as a stable API error", async () => {
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => "signed-init-data",
    fetchImpl: async () => response(404, { detail: "player_account_not_initialized" }),
  });
  await assert.rejects(
    client.getBalance(),
    (error) => error instanceof ShotCommandClientError &&
      error.code === "player_account_not_initialized" && error.status === 404,
  );
});

test("requires Telegram initData before sending a shot", async () => {
  let calls = 0;
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => "",
    createCommandId: () => "command-1",
    fetchImpl: async () => { calls += 1; return response(200, {}); },
  });

  await assert.rejects(
    client.fire({ x: 0.5, y: 0.5, amount: 1 }),
    (error) => error instanceof ShotCommandClientError && error.code === "telegram_auth_required",
  );
  assert.equal(calls, 0);
});

test("rejects invalid coordinates and amounts before network access", async () => {
  let calls = 0;
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => "signed-init-data",
    createCommandId: () => "command-1",
    fetchImpl: async () => { calls += 1; return response(200, {}); },
  });

  for (const shot of [
    { x: -0.1, y: 0.5, amount: 1 },
    { x: 0.5, y: 1.1, amount: 1 },
    { x: true, y: 0.5, amount: 1 },
    { x: 0.5, y: 0.5, amount: 0 },
    { x: 0.5, y: 0.5, amount: 51 },
    { x: 0.5, y: 0.5, amount: 1.5 },
  ]) {
    await assert.rejects(client.fire(shot), TypeError);
  }
  assert.equal(calls, 0);
});

test("requires an HTTPS /api/shoot endpoint", () => {
  for (const endpoint of [
    "http://fish-staging.example.test/api/shoot",
    "https://user:pass@fish-staging.example.test/api/shoot",
    "https://fish-staging.example.test/api/shoot?token=secret",
    "https://fish-staging.example.test/other",
  ]) {
    assert.throws(() => createShotCommandClient({
      endpoint,
      getInitData: async () => "x",
      fetchImpl: async () => response(200, {}),
    }), TypeError);
  }
});

test("maps server errors without retrying or leaking request data", async () => {
  let calls = 0;
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => "signed-init-data",
    createCommandId: () => "command-1",
    fetchImpl: async () => { calls += 1; return response(403, { detail: "origin_not_allowed" }); },
  });

  await assert.rejects(
    client.fire({ x: 0.5, y: 0.5, amount: 1 }),
    (error) => error instanceof ShotCommandClientError &&
      error.status === 403 && error.code === "origin_not_allowed",
  );
  assert.equal(calls, 1);
});

test("retries an ambiguous timeout with the same idempotency key", async () => {
  let calls = 0;
  let receivedSignal;
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => "signed-init-data",
    createCommandId: () => "command-timeout",
    requestTimeoutMs: 1000,
    fetchImpl: async (_url, options) => {
      calls += 1;
      receivedSignal = options.signal;
      return new Promise((_resolve, reject) => {
        options.signal.addEventListener("abort", () => reject(new Error("aborted")), { once: true });
      });
    },
  });
  await assert.rejects(
    client.fire({ x: 0.5, y: 0.5, amount: 1 }),
    (error) => error instanceof ShotCommandClientError &&
      error.code === "shot_service_timeout" && error.status === 408,
  );
  assert.equal(calls, 2);
  assert.equal(receivedSignal.aborted, true);
});

test("reuses the same command ID after a lost response so the server can replay its result", async () => {
  const bodies = [];
  let authCount = 0;
  let commandCount = 0;
  const client = createShotCommandClient({
    endpoint: "https://fish-staging.example.test/api/shoot",
    getInitData: async () => `fresh-init-${++authCount}`,
    createCommandId: () => `stable-command-${++commandCount}`,
    fetchImpl: async (_url, options) => {
      bodies.push({
        body: JSON.parse(options.body),
        auth: options.headers["X-Telegram-Init-Data"],
      });
      if (bodies.length === 1) throw new Error("response lost after server commit");
      return response(200, { ok: true, hit: true, amount: 5, reward: 9, entity_type: "fish", coins: 104, world_id: "test-world", sequence: 2, fish_id: "fish-1" });
    },
  });

  const result = await client.fire({ x: 0.4, y: 0.6, amount: 5 });
  assert.deepEqual(result, { ok: true, hit: true, coins: 104 });
  assert.equal(commandCount, 1);
  assert.equal(bodies.length, 2);
  assert.deepEqual(bodies[0].body, bodies[1].body);
  assert.equal(bodies[0].auth, "fresh-init-1");
  assert.equal(bodies[1].auth, "fresh-init-2");
});

test("bounds request timeout configuration", () => {
  for (const requestTimeoutMs of [0, 999, 30001, 1.5]) {
    assert.throws(() => createShotCommandClient({
      endpoint: "https://fish-staging.example.test/api/shoot",
      getInitData: async () => "signed-init-data",
      fetchImpl: async () => response(200, {}),
      requestTimeoutMs,
    }), /requestTimeoutMs/);
  }
});
