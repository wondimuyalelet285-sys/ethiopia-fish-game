import ws from 'k6/ws';
import { check, fail, sleep } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';
import { SharedArray } from 'k6/data';

// Supply a JSON file containing one fresh Telegram initData string per VU.
// Keep this file outside the repository; it contains authentication material.
const initDataRows = new SharedArray('telegram-init-data', () => {
  const rows = JSON.parse(open(__ENV.INIT_DATA_FILE));
  if (!Array.isArray(rows) || rows.some((row) => typeof row !== 'string' || !row)) {
    throw new Error('INIT_DATA_FILE must be a JSON array of non-empty initData strings');
  }
  if (new Set(rows).size !== rows.length) {
    throw new Error('INIT_DATA_FILE must contain unique initData strings; never reuse one across VUs');
  }
  return rows;
});

const targetVUs = Number(__ENV.TARGET_VUS || 100);
const rampDuration = __ENV.RAMP_DURATION || '2m';
const holdDuration = __ENV.HOLD_DURATION || '5m';
const sessionSeconds = Number(__ENV.SESSION_SECONDS || 420);
const wsUrl = __ENV.WS_URL;
const origin = __ENV.ORIGIN;

if (!wsUrl || !wsUrl.startsWith('wss://')) {
  throw new Error('Set WS_URL to a staging wss:// endpoint; plaintext and production targets are rejected');
}
if (!origin || !origin.startsWith('https://')) {
  throw new Error('Set ORIGIN to the exact HTTPS staging origin');
}

// Never allow this opt-in harness to target the existing public Render demo,
// even if a caller supplies a wss:// URL for it.
// Block ethiopia-fish-game.onrender.com, including explicit ports and any path.
const liveRenderHost = 'ethiopia-fish-game.onrender.com';
function targetsLiveRender(value) {
  const match = /^(?:wss|https):\\/\\/([^/?#]+)(?:[/?#]|$)/i.exec(value);
  if (!match) return true;
  const authority = match[1].toLowerCase();
  const hostname = authority.slice(authority.lastIndexOf('@') + 1).replace(/:\\d+$/, '').replace(/\\.$/, '');
  return hostname === liveRenderHost || hostname.endsWith('.' + liveRenderHost);
}
if (targetsLiveRender(wsUrl) || targetsLiveRender(origin)) {
  throw new Error('The live Render demo is forbidden; use an isolated staging host');
}
if (!Number.isInteger(targetVUs) || targetVUs < 1 || targetVUs > initDataRows.length) {
  throw new Error('TARGET_VUS must be between 1 and the number of unique initData rows');
}
if (!Number.isInteger(sessionSeconds) || sessionSeconds < 30) {
  throw new Error('SESSION_SECONDS must be an integer of at least 30');
}

export const options = {
  stages: [
    { duration: rampDuration, target: targetVUs },
    { duration: holdDuration, target: targetVUs },
    { duration: '30s', target: 0 },
  ],
  thresholds: {
    ws_connect_ok: ['rate>0.99'],
    snapshot_received: ['rate>0.99'],
    snapshot_latency_ms: ['p(95)<3000'],
    sequence_gaps: ['count==0'],
    auth_failures: ['count==0'],
  },
};

const connectOk = new Rate('ws_connect_ok');
const snapshotReceived = new Rate('snapshot_received');
const snapshotLatency = new Trend('snapshot_latency_ms', true);
const sequenceGaps = new Counter('sequence_gaps');
const authFailures = new Counter('auth_failures');
const receivedEvents = new Counter('world_events_received');

export default function () {
  if (__VU > initDataRows.length) {
    fail('Not enough unique Telegram initData rows for the active VU count');
  }

  const initData = initDataRows[__VU - 1];
  let openedAt = 0;
  let gotSnapshot = false;
  let pingStarted = false;
  let lastSequence = -1;

  const response = ws.connect(
    wsUrl,
    { headers: { Origin: origin }, timeout: '15s', tags: { endpoint: 'world-gateway' } },
    (socket) => {
      socket.on('open', () => {
        openedAt = Date.now();
        socket.send(JSON.stringify({ type: 'auth', init_data: initData }));
      });

      socket.on('message', (raw) => {
        let message;
        try {
          message = JSON.parse(raw);
        } catch (_) {
          return;
        }

        if (message.type === 'pong') return;
        if (Number.isInteger(message.sequence)) {
          receivedEvents.add(1);
          if (message.type === 'snapshot') {
            gotSnapshot = true;
            lastSequence = message.sequence;
            snapshotReceived.add(true);
            snapshotLatency.add(Date.now() - openedAt);
            if (!pingStarted) {
              pingStarted = true;
              socket.setInterval(() => socket.send(JSON.stringify({ type: 'ping' })), 20000);
            }
            return;
          }
          if (!gotSnapshot) return;
          if (message.sequence <= lastSequence) return;
          if (message.sequence !== lastSequence + 1) sequenceGaps.add(1);
          lastSequence = message.sequence;
        }
      });

      socket.on('close', () => {
        if (!gotSnapshot) authFailures.add(1);
      });

      socket.on('error', () => {
        if (!gotSnapshot) authFailures.add(1);
      });

      socket.setTimeout(() => socket.close(), sessionSeconds * 1000);
    },
  );

  const connected = check(response, {
    'WebSocket upgrade returned 101': (r) => r && r.status === 101,
  });
  connectOk.add(connected);
  if (!connected) authFailures.add(1);
  // One initData row is assigned to each VU and must be used for only one
  // connection attempt. Keep the VU alive until the test ends so k6 does not
  // loop and reuse an expired/single-use Telegram authentication payload.
  sleep(24 * 60 * 60);
}
