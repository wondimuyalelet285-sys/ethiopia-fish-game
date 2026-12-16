# Aiven for Valkey staging setup runbook

This runbook is for the isolated staging environment only. It does not authorize
production changes, merging PR #27, deploying the live Render service, or
purchasing infrastructure.

## Provider fit and verification boundary

Aiven for Valkey documents custom ACL users managed from the Aiven Console or
Aiven CLI. Its user configuration supports command rules, channel patterns, and
key patterns. Valkey supports command-subcommand ACL rules such as
`+client|setinfo`. This makes Aiven a candidate for the current least-privilege
policy, but it is not yet integration-tested with this repository's redis-py
client and the selected Aiven service/version. The Redis ACL smoke test below
is mandatory before any staging process starts.

References:
- https://aiven.io/docs/products/valkey/howto/configure-acl-permissions
- https://valkey.io/docs/topics/acl/
- https://valkey.io/commands/client-setinfo/

## Before creating resources

- Confirm the selected Aiven cloud/region can connect privately or securely
  from the chosen Render region; record expected network path and egress costs.
- Confirm the selected Valkey version supports `CLIENT SETINFO` (Valkey 7.2+
  documents this command) or verify that redis-py 5.2.1 safely ignores an
  unsupported response in the actual deployment.
- Confirm TLS is enabled and the service exposes a TLS connection endpoint.
- Create a dedicated staging service only. Never reuse production Redis.
- Do not proceed if the provider cannot enforce separate command and channel
  ACLs, or if the selected region/network path is unsuitable.

## Create three non-default ACL users in Aiven Console

In the Aiven Console, open the dedicated Valkey service, select **Users**, and
create three separate users. Use unique generated passwords and store each
password only in the staging provider's secret manager.

For each user:
- Do not grant broad command categories; leave Categories empty.
- Set the Commands field to the role-specific rules below.
- Set Channels to exactly `&ethiopia-fish:world:*`.
- Leave Keys empty (no key access).
- Do not grant `+@all`, `+@pubsub`, `allkeys`, or `allchannels`.
- If the UI does not accept the exact subcommand rule
  `+client|setinfo`, stop and investigate. Do not replace it with broad
  `+client` access.

Use these command rules:

| ACL user | Commands | Intended capability |
| --- | --- | --- |
| `fish_web` | `-@all +ping +client|setinfo +subscribe +unsubscribe` | Subscribe only; must not publish |
| `fish_tick` | `-@all +ping +client|setinfo` | Health check/client metadata only; no Pub/Sub |
| `fish_outbox` | `-@all +ping +client|setinfo +publish` | Publish only; must not subscribe |

The channel rule is intentionally the same namespace for all three users.
Command restrictions still distinguish who can publish or subscribe. No user
should have Redis key permissions.

## Connection secrets

Configure each staging process with its own TLS URL in the provider's secret
manager. Use the Aiven TLS endpoint and the exact ACL username/password:

- Web gateway: `WEB_REDIS_URL=rediss://fish_web:<secret>@<host>:<port>/0`
- World tick: `WORLD_TICK_REDIS_URL=rediss://fish_tick:<secret>@<host>:<port>/0`
- Outbox worker: `OUTBOX_WORKER_REDIS_URL=rediss://fish_outbox:<secret>@<host>:<port>/0`

These are templates only; replace placeholders inside the secret manager.
Never commit real values, paste them into chat, or include them in screenshots
or logs. The shot-command API receives no Redis URL.

## Mandatory ACL smoke test

From a controlled operator environment, supply all three URLs temporarily
through a secret manager and run:

```sh
RUN_REDIS_ACL_SMOKE=1 python tests/redis_acl_smoke.py
```

The combined three-credential environment is for this one-off operator test
only. Do not deploy an application process with credentials for another role.

Required outcomes:

| Operation | Web | World tick | Outbox |
| --- | --- | --- | --- |
| PING | Allow | Allow | Allow |
| CLIENT SETINFO | Allow | Allow | Allow |
| SUBSCRIBE to allowed world channel | Allow | Deny | Deny |
| PUBLISH to allowed world channel | Deny | Deny | Allow |
| GET / SET any key | Deny | Deny | Deny |
| Subscribe/publish outside allowed channel pattern | Deny | Deny | Deny |

Also verify wrong-password authentication fails and each URL authenticates as
the intended username. Save only pass/fail results and non-secret server
metadata in the staging evidence log.

If any denied operation succeeds, if an allowed operation fails, or if the
client requires permissions broader than this policy, stop. Review the exact
client/server command behavior and update the code or ACL policy deliberately;
do not grant broad permissions just to make startup pass.

## After the Redis smoke test

Continue with the repository checklist in
`docs/STAGING_PROVISIONING_CHECKLIST.md`:

1. Provision isolated PostgreSQL and four separately managed staging processes.
2. Apply migrations 001–006 to staging only and create four least-privilege
   PostgreSQL login roles.
3. Verify positive and negative effective grants using each actual login.
4. Seed the shared staging world and verify backup restoration.
5. Configure staging-only Telegram bot token and exact HTTPS origin settings.
6. Run role-specific preflights, then start exactly one world-tick process and
   one outbox worker; keep both private.
7. Run authentication, WebSocket, shot API, reconnect/recovery, and measured
   load/failure tests.
8. Keep the realtime browser client separate until it is integrated and tested
   in staging. Do not change the live `index.html`.

## Stop conditions and production boundary

Stop if private workers cannot be isolated, TLS or ACL restrictions cannot be
verified, database grants are broader than intended, backup restoration fails,
or staging authentication/integration tests fail.

This runbook does not provision resources or prove capacity. No infrastructure
has been created by adding this document. The 100,000-concurrent-player target
remains unproven until representative load and failure tests demonstrate it.
Do not merge, deploy, migrate production data, alter the live Render service,
or enable any cash-value feature without separate explicit approval.
