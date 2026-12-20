# Staging infrastructure cost estimate

**Pricing checked:** 2026-12-17  
**Purpose:** isolated, low-traffic staging and end-to-end smoke tests only. This is not a production or 100,000-player capacity estimate.

## Recommended first staging stack: Render

Keep the gateway, workers, PostgreSQL, and Redis-compatible Key Value in one Render region so services can use private networking.

| Component | Initial plan | Published monthly price |
| --- | --- | ---: |
| HTTPS/WSS web gateway | 0.5 CPU / 512 MB service | $7 |
| World-tick worker | 0.5 CPU / 512 MB service | $7 |
| Outbox worker | 0.5 CPU / 512 MB service | $7 |
| PostgreSQL | 256 MB plan | $6 |
| Key Value (Valkey-compatible) | 256 MB / 250 connections | $10 |
| **Estimated baseline** | | **$37/month** |

If the database needs more headroom, the 1 GB PostgreSQL plan is listed at $19/month, making the same stack approximately **$50/month**.

The shot command API can initially run within the web gateway process; its database credentials and authorization still need to follow the least-privilege role design. If later split into its own service, budget another small service (from $7/month).

Prices are published USD list prices checked on the date above. Actual invoices may also include applicable taxes, outbound bandwidth, storage above included capacity, build overages, and any optional workspace features. Confirm the final dashboard estimate before creating paid services.

## Free proof-of-concept option

Render offers free web, PostgreSQL, and Key Value instances for experiments. These are not durable staging infrastructure:

- Free web services spin down after 15 minutes without inbound traffic and may take about a minute to wake.
- Free PostgreSQL is limited to 1 GB, has no backups or managed connection pooling, and expires after 30 days.
- Free Key Value has 25 MB RAM / up to 50 connections and loses all data on restart.

A free setup can be used for a short connectivity proof, but it is unsuitable for dependable multiplayer staging, worker queues that must survive restarts, or sustained load tests.

## Alternatives reviewed

- **Upstash Redis:** free tier is 250 MB and 500,000 commands/month; pay-as-you-go is listed at $0.20 per 100,000 commands. This can be economical, but it is an additional external service and should only be selected after validating connectivity, TLS, ACLs, latency, and the command-volume budget.
- **Neon Postgres:** free tier includes 100 CU-hours and 1 GB per project; Launch compute is listed at $0.106/CU-hour and storage at $0.35/GB-month. Scale-to-zero can reduce idle cost, but the staging runtime must be tested against its connection and wake-up behavior.
- **Railway:** Hobby has a $5/month minimum usage and includes $5 usage credits; actual cost depends on CPU, memory, storage, and network consumption.

## Recommendation and approval gate

For the first real staging smoke test, Render is the simplest fit because it can host all components in one region with private networking and a single operational dashboard. Start with the **$37/month baseline** only if the owner explicitly approves that recurring spend. Otherwise, keep working locally and use disposable CI services; do not create paid resources.

This estimate does not establish capacity for 100,000 concurrent players. After the isolated environment passes authentication, migration, reconnect, worker-restart, and end-to-end shot tests, run a controlled 100-connection test and inspect metrics before increasing load.

No infrastructure is provisioned by this document. The existing live Render demo must remain untouched.
 
## Official pricing and limits

- Render pricing: https://render.com/pricing
- Render free-instance limitations: https://render.com/docs/free
- Render Key Value pricing and behavior: https://render.com/hosting/redis
- Upstash Redis pricing: https://upstash.com/pricing/redis
- Neon plans and rates: https://neon.com/docs/introduction/plans
- Railway pricing: https://railway.com/pricing
