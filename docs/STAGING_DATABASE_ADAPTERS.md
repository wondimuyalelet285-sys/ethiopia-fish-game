# Staging database and Redis adapters

## PostgreSQL

`staging_adapters.py` provides a bounded psycopg connection-pool factory and
a small repository for the staging gateway. The repository reads player ban
status and authoritative world snapshots from the PostgreSQL schema. A missing
player fails closed as banned.

The pool is created unopened. A future staging launcher must explicitly open
it, wait for readiness, pass the pool to `PostgresStagingRepository`, and
close it during shutdown. Keep pool sizes bounded and account for every web
worker and background process when calculating the total connection budget.

The database URL must use PostgreSQL and an explicit TLS mode:
`sslmode=require`, `verify-ca`, or `verify-full`. Prefer
`verify-full` with a trusted CA where supported.

## Redis

The Redis factory requires `rediss://`, configures binary payloads, bounded
connections, connection timeouts, and health checks, and wraps the async client
in `RedisWorldBroker`. A future staging launcher must ping Redis before
marking readiness and call `aclose()` during shutdown.

## Isolation and limitations

- URLs are passed explicitly; this module does not read environment variables.
- No connections are opened at import time.
- Never put staging or production URLs, passwords, or certificates in Git or CI.
- Do not use the Live Render app, its SQLite file, or production credentials.
- The adapters are not yet wired into a launcher or public staging service.
- They do not seed a world, run the authoritative world tick, or start the
  transactional outbox worker.
- Automated fake-pool tests do not replace integration tests against disposable
  PostgreSQL and Redis services.
- No public deployment, paid resource provisioning, merge, or load test is
  authorized by this change.
