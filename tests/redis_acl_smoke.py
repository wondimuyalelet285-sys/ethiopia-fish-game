"""Manual smoke test for isolated Redis ACL users.

Run only against a dedicated staging Redis instance with three role-scoped URLs.
No credentials are printed. This is intentionally not part of ordinary CI.
"""
from __future__ import annotations

import os
import uuid

from redis import Redis
from redis.exceptions import ResponseError

SETTINGS = {
    "web": "WEB_REDIS_URL",
    "world-tick": "WORLD_TICK_REDIS_URL",
    "outbox-worker": "OUTBOX_WORKER_REDIS_URL",
}
CHANNEL = f"ethiopia-fish:world:acl-smoke:{uuid.uuid4().hex}"
KEY = f"ethiopia-fish:acl-smoke:{uuid.uuid4().hex}"


def must_be_denied(label, operation):
    try:
        operation()
    except ResponseError:
        return
    raise AssertionError(f"{label}: Redis unexpectedly allowed a forbidden operation")


def subscribe_and_confirm(pubsub):
    """Force the server response; PubSub.subscribe() only queues the command."""
    pubsub.subscribe(CHANNEL)
    message = pubsub.get_message(timeout=2)
    if not isinstance(message, dict) or message.get("type") != "subscribe":
        raise AssertionError("SUBSCRIBE did not receive a confirmation")
    return message


def check_role(role, url):
    client = Redis.from_url(
        url, decode_responses=False, socket_connect_timeout=3, socket_timeout=3,
        health_check_interval=0,
    )
    try:
        if client.ping() is not True:
            raise AssertionError(f"{role}: PING did not return true")

        if role == "web":
            pubsub = client.pubsub()
            try:
                subscribe_and_confirm(pubsub)
                pubsub.unsubscribe(CHANNEL)
            finally:
                pubsub.close()
            must_be_denied("web PUBLISH", lambda: client.publish(CHANNEL, b"probe"))
        elif role == "world-tick":
            pubsub = client.pubsub()
            try:
                must_be_denied("world-tick SUBSCRIBE", lambda: subscribe_and_confirm(pubsub))
            finally:
                pubsub.close()
            must_be_denied("world-tick PUBLISH", lambda: client.publish(CHANNEL, b"probe"))
        elif role == "outbox-worker":
            if client.publish(CHANNEL, b"probe") < 0:
                raise AssertionError("outbox-worker PUBLISH returned an invalid count")
            pubsub = client.pubsub()
            try:
                must_be_denied("outbox-worker SUBSCRIBE", lambda: subscribe_and_confirm(pubsub))
            finally:
                pubsub.close()
        else:
            raise AssertionError("unknown role")

        must_be_denied(f"{role} GET", lambda: client.get(KEY))
        must_be_denied(f"{role} SET", lambda: client.set(KEY, b"probe"))
    finally:
        client.close()


def main():
    if os.environ.get("RUN_REDIS_ACL_SMOKE") != "1":
        raise SystemExit("Set RUN_REDIS_ACL_SMOKE=1 to run against dedicated staging Redis.")
    missing = [name for name in SETTINGS.values() if not os.environ.get(name, "").strip()]
    if missing:
        raise SystemExit("Missing role Redis settings: " + ", ".join(missing))
    for role, setting in SETTINGS.items():
        check_role(role, os.environ[setting])
        print(f"PASS: {role} Redis ACL smoke checks")
    print("PASS: all role ACL smoke checks; no credentials displayed")


if __name__ == "__main__":
    main()
