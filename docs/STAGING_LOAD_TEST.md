# Staging WebSocket load test

## Purpose and safety

This is a manual, opt-in capacity test for the optional shared-world WebSocket gateway. It does **not** test or enable the current Render demo, and it must never target production or the live Render URL. Run only against an isolated staging deployment with explicit authorization, a disposable PostgreSQL database, a dedicated Redis instance, and test Telegram accounts.

The gateway prototype is not installed in `main.py` and is not deployed. A passing test does not establish 100,000-player capacity.

## Requirements

- k6 installed locally (https://grafana.com/docs/k6/latest/set-up/install-k6/).
- A staging gateway exposing `wss://.../ws/world`.
- A matching exact HTTPS `ORIGIN` allowed by the gateway.
- A JSON file outside this repository containing one valid, unexpired Telegram Web App `initData` string per virtual user, for example:

```json
[
  "query_id=...&user=...&auth_date=...&hash=...",
  "query_id=...&user=...&auth_date=...&hash=..."
]
```

Use separate dedicated test accounts. Do not reuse a single initData string across users, commit this file, paste it into CI logs, or share it. Telegram initData expires; generate fresh values immediately before a run. The script intentionally requires at least as many unique entries as the target VU count.

## Run progressively

Start with a staging baseline and increase only after inspecting the previous run:

```sh
k6 run \
  -e WS_URL=wss://staging.example/ws/world \
  -e ORIGIN=https://staging.example \
  -e INIT_DATA_FILE=./staging-init-data.json \
  -e TARGET_VUS=100 \
  -e RAMP_DURATION=2m \
  -e HOLD_DURATION=5m \
  -e SESSION_SECONDS=420 \
  tests/load/websocket_connections.js
```

Suggested progression: 100, 500, 1,000, then 5,000 and 10,000 connections, with a fresh run and review between stages. Do not jump directly to 100,000. Run load generation from a separate machine sized to avoid becoming the bottleneck. Never run this against the free Render service.

## Metrics and interpretation

The script records:
- WebSocket upgrade success rate.
- Whether an authenticated client receives its initial authoritative snapshot.
- Snapshot latency (measured from socket open to snapshot).
- Authentication/connection failures.
- World events received and sequence gaps.

The included thresholds are initial guardrails, not service-level guarantees. Record gateway CPU/memory, open file descriptors, network throughput, Redis clients/pubsub output buffer and latency, PostgreSQL connection-pool use/query latency, outbox age, process restarts, and disconnect codes alongside k6 output. A sequence gap, growing outbox backlog, or resource saturation is a stop condition.

## Important limitations

- Each VU uses a distinct Telegram initData entry, but this harness primarily measures connection/auth/snapshot/heartbeat behavior; it does not simulate realistic shot rates or a diverse player distribution.
- The prototype's connection semaphore is per process. Multi-instance routing, broker fan-out, database pooling, autoscaling, and graceful draining must be validated separately.
- Redis Pub/Sub is at-most-once. The outbox ensures eventual publication, but clients still need snapshot recovery when they observe a gap.
- A 100,000-connection target requires measured multi-instance capacity, a deployment topology, failure testing, and cost planning. No capacity claim is made by this test.
