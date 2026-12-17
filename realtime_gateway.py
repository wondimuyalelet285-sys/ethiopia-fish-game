"""Authenticated WebSocket gateway prototype for the shared fish world.

Not installed into the live FastAPI app. Dependencies are injected explicitly.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
from typing import Any, Callable, Iterable
from urllib.parse import urlsplit

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from realtime_protocol import decode_world_event, encode_world_event

logger = logging.getLogger("ethiopia_fish_game.realtime")
AUTH_TIMEOUT_SECONDS = 5
SEND_TIMEOUT_SECONDS = 5
MIN_PING_INTERVAL_SECONDS = 1.0
MAX_AUTH_MESSAGE_BYTES = 8192
MAX_CONCURRENT_AUTH_CHECKS = 64
AUTH_SLOT_TIMEOUT_SECONDS = 1
MAX_CONNECTIONS_PER_PROCESS = 2000
MAX_CONNECTIONS_HARD_LIMIT = 10_000
MAX_WORLD_ENTITIES = 24

WORLD_ENTITY_KINDS = frozenset({"fish", "golden_fish", "shark", "scorpion", "strong_scorpion", "bomb"})
WORLD_ENTITY_FIELDS = frozenset({
    "fish_id", "kind", "x", "y", "vx", "vy", "radius", "reward",
})


def _valid_world_entity(entity: Any) -> bool:
    """Reject malformed or impossible server snapshot entities before broadcast."""
    if not isinstance(entity, dict) or set(entity) != WORLD_ENTITY_FIELDS:
        return False
    fish_id = entity["fish_id"]
    kind = entity["kind"]
    if not isinstance(fish_id, str) or not fish_id or len(fish_id) > 64:
        return False
    if not isinstance(kind, str) or kind not in WORLD_ENTITY_KINDS:
        return False

    numeric_fields = ("x", "y", "vx", "vy", "radius")
    for field in numeric_fields:
        value = entity[field]
        if type(value) not in (int, float):
            return False
        if not math.isfinite(value):
            return False
    if not (0 <= entity["x"] <= 1 and 0 <= entity["y"] <= 1):
        return False
    if not (-0.1 <= entity["vx"] <= 0.1 and -0.1 <= entity["vy"] <= 0.1):
        return False
    if not (0 < entity["radius"] <= 0.1):
        return False

    reward = entity["reward"]
    if type(reward) is not int:
        return False
    if kind == "fish":
        return 1 <= reward <= 1000
    if kind == "golden_fish":
        return reward == 80
    if kind == "shark":
        return 30 <= reward <= 400
    return kind in {"scorpion", "strong_scorpion", "bomb"} and reward == 0



def _valid_broker_event(event: dict[str, Any]) -> bool:
    """Validate event-specific Redis payloads before they reach WebSocket clients."""
    payload = event.get("payload")
    if not isinstance(payload, dict):
        return False
    event_type = event.get("type")
    if event_type == "fish_moved":
        return (
            set(payload) == {"dt", "moved_fish"}
            and type(payload["dt"]) in (int, float)
            and math.isfinite(payload["dt"])
            and 0 < payload["dt"] <= 1
            and type(payload["moved_fish"]) is int
            and 0 <= payload["moved_fish"] <= MAX_WORLD_ENTITIES
        )
    if event_type == "fish_removed":
        ids = payload.get("fish_ids")
        return (
            set(payload) == {"fish_ids"}
            and isinstance(ids, list)
            and len(ids) <= MAX_WORLD_ENTITIES
            and all(isinstance(item, str) and 0 < len(item) <= 64 for item in ids)
            and len(set(ids)) == len(ids)
        )
    if event_type == "fish_spawned":
        entities = payload.get("entities")
        if (
            set(payload) != {"entities"}
            or not isinstance(entities, list)
            or not 1 <= len(entities) <= 2
        ):
            return False
        normalized = []
        for entity in entities:
            if not isinstance(entity, dict) or "entity_type" not in entity:
                return False
            candidate = dict(entity)
            candidate["kind"] = candidate.pop("entity_type")
            normalized.append(candidate)
        return (
            all(_valid_world_entity(entity) for entity in normalized)
            and len({entity["fish_id"] for entity in normalized}) == len(normalized)
        )
    if event_type == "shot_resolved":
        if set(payload) != {"hit", "amount", "reward", "entity_type", "fish_id"}:
            return False
        hit, amount, reward = payload["hit"], payload["amount"], payload["reward"]
        kind, fish_id = payload["entity_type"], payload["fish_id"]
        if (
            type(hit) is not bool
            or type(amount) is not int or not 1 <= amount <= 50
            or type(reward) is not int or not 0 <= reward <= 15000
        ):
            return False
        if not hit:
            return reward == 0 and kind is None and fish_id is None
        if not isinstance(fish_id, str) or not 0 < len(fish_id) <= 64:
            return False
        if kind == "fish":
            return 1 <= reward <= 1000
        if kind == "golden_fish":
            return reward == 80
        if kind == "shark":
            return 30 <= reward <= 400
        if kind == "strong_scorpion":
            return reward == amount * 300
        return kind in {"scorpion", "bomb"} and reward == 0
    return False


class GatewayRejected(ValueError):
    """Raised when the realtime connection cannot be authorized."""


class GatewayRetryable(GatewayRejected):
    """Raised when a temporary service condition should trigger client retry."""


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"non-standard JSON constant: {value}")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _strict_json_loads(raw: str) -> Any:
    return json.loads(
        raw,
        parse_constant=_reject_json_constant,
        object_pairs_hook=_reject_duplicate_keys,
    )


def parse_auth_message(raw: str) -> str:
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > MAX_AUTH_MESSAGE_BYTES:
        raise GatewayRejected("authentication message is too large")
    try:
        payload = _strict_json_loads(raw)
    except (ValueError, TypeError) as exc:
        raise GatewayRejected("invalid authentication message") from exc
    if not isinstance(payload, dict) or set(payload) != {"type", "init_data"}:
        raise GatewayRejected("invalid authentication message")
    if payload["type"] != "auth" or not isinstance(payload["init_data"], str):
        raise GatewayRejected("Telegram authentication is required")
    if not payload["init_data"] or len(payload["init_data"]) > MAX_AUTH_MESSAGE_BYTES:
        raise GatewayRejected("Telegram authentication is required")
    return payload["init_data"]


def install_world_websocket(
    app: FastAPI,
    *,
    broker: Any,
    snapshot_loader: Callable[[], dict[str, Any]],
    verify_init_data: Callable[[str], dict[str, Any]],
    player_is_banned: Callable[[int], bool],
    world_id: str = "ethiopia-public-ocean",
    allowed_origins: Iterable[str],
    max_connections: int = MAX_CONNECTIONS_PER_PROCESS,
    max_auth_checks: int = MAX_CONCURRENT_AUTH_CHECKS,
) -> None:
    """Register /ws/world using injected auth, snapshot, and broker services."""
    origins = frozenset(allowed_origins)
    if not origins:
        raise ValueError("allowed_origins must contain explicit HTTPS origins")
    for item in origins:
        if not isinstance(item, str) or not item or item != item.strip():
            raise ValueError("allowed_origins must contain valid bare HTTPS origins")
        try:
            parsed = urlsplit(item)
            # Accessing .port also validates malformed port values.
            _ = parsed.port
        except ValueError:
            raise ValueError("allowed_origins must contain valid bare HTTPS origins") from None
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("allowed_origins must contain valid bare HTTPS origins")
    if type(max_connections) is not int or not 1 <= max_connections <= MAX_CONNECTIONS_HARD_LIMIT:
        raise ValueError("max_connections exceeds the per-process safety limit")
    if type(max_auth_checks) is not int or not 1 <= max_auth_checks <= MAX_CONCURRENT_AUTH_CHECKS:
        raise ValueError("max_auth_checks exceeds the per-process safety limit")
    slots = asyncio.Semaphore(max_connections)
    # Keep blocking Telegram/ban checks from flooding asyncio's shared thread pool.
    auth_slots = asyncio.Semaphore(min(max_auth_checks, max_connections))

    async def run_auth_check(function: Callable[..., Any], *args: Any) -> Any:
        try:
            await asyncio.wait_for(auth_slots.acquire(), timeout=AUTH_SLOT_TIMEOUT_SECONDS)
        except asyncio.TimeoutError as exc:
            raise GatewayRetryable("authentication service is busy") from exc

        task = asyncio.create_task(asyncio.to_thread(function, *args))

        def release_slot(completed: asyncio.Task) -> None:
            # A timed-out request cannot stop its worker thread. Keep its slot
            # occupied until that thread really finishes, then consume errors.
            try:
                completed.exception()
            except asyncio.CancelledError:
                pass
            auth_slots.release()

        task.add_done_callback(release_slot)
        return await asyncio.wait_for(asyncio.shield(task), AUTH_TIMEOUT_SECONDS)

    async def send_snapshot(
        websocket: WebSocket, send_lock: asyncio.Lock, *, minimum_sequence: int = 0
    ) -> int:
        # Snapshot loading may block on PostgreSQL. Reuse the bounded worker
        # gate so a stalled database cannot exhaust the process thread pool.
        snapshot = await run_auth_check(snapshot_loader)
        if not isinstance(snapshot, dict) or snapshot.get("world_id") != world_id:
            raise GatewayRetryable("shared-world snapshot unavailable")
        sequence = snapshot.get("sequence")
        if type(sequence) is not int or sequence < minimum_sequence:
            raise GatewayRetryable("shared-world snapshot is stale")
        fish = snapshot.get("fish")
        if (
            not isinstance(fish, list)
            or len(fish) > MAX_WORLD_ENTITIES
            or any(not _valid_world_entity(entity) for entity in fish)
            or len({entity["fish_id"] for entity in fish}) != len(fish)
        ):
            raise GatewayRetryable("shared-world snapshot has invalid entities")
        raw = encode_world_event(world_id, sequence, "snapshot", {
            "fish": fish,
        })
        async with send_lock:
            await asyncio.wait_for(websocket.send_text(raw.decode("utf-8")), SEND_TIMEOUT_SECONDS)
        return sequence

    @app.websocket("/ws/world")
    async def world_socket(websocket: WebSocket) -> None:
        if websocket.headers.get("origin", "") not in origins:
            await websocket.close(code=1008)
            return
        try:
            await asyncio.wait_for(slots.acquire(), timeout=1)
        except asyncio.TimeoutError:
            await websocket.close(code=1013)
            return

        listener_task = None
        reader_task = None
        accepted = False
        send_lock = asyncio.Lock()
        try:
            await websocket.accept()
            accepted = True
            raw_auth = await asyncio.wait_for(websocket.receive_text(), AUTH_TIMEOUT_SECONDS)
            init_data = parse_auth_message(raw_auth)
            # The injected verifier must validate Telegram HMAC and auth_date.
            try:
                user = await run_auth_check(verify_init_data, init_data)
            except (GatewayRetryable, asyncio.TimeoutError):
                raise
            except Exception as exc:
                # Invalid/expired Telegram initData is an authorization failure.
                raise GatewayRejected("Telegram authentication failed") from exc
            user_id = user.get("id") if isinstance(user, dict) else None
            if type(user_id) is not int or user_id <= 0:
                raise GatewayRejected("player is not authorized")
            # Ban lookups may touch PostgreSQL; never block the event loop.
            banned = await run_auth_check(player_is_banned, user_id)
            if banned:
                raise GatewayRejected("player is not authorized")

            ready = asyncio.Event()
            queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=128)

            async def collect_events() -> None:
                async for event in broker.listen(world_id, ready=ready):
                    try:
                        queue.put_nowait(event)
                    except asyncio.QueueFull as exc:
                        raise GatewayRetryable("realtime client fell behind") from exc

            listener_task = asyncio.create_task(collect_events())
            await asyncio.wait_for(ready.wait(), timeout=5)
            last_sequence = await send_snapshot(websocket, send_lock)

            async def read_client() -> None:
                last_ping_at = 0.0
                while True:
                    message = await websocket.receive_text()
                    if len(message.encode("utf-8")) > 256:
                        raise GatewayRejected("client message too large")
                    try:
                        data = _strict_json_loads(message)
                    except ValueError as exc:
                        raise GatewayRejected("invalid client message") from exc
                    if data != {"type": "ping"}:
                        raise GatewayRejected("unsupported client message")
                    now = asyncio.get_running_loop().time()
                    if now - last_ping_at < MIN_PING_INTERVAL_SECONDS:
                        raise GatewayRejected("client ping rate exceeded")
                    last_ping_at = now
                    async with send_lock:
                        await asyncio.wait_for(
                            websocket.send_text(json.dumps({"type": "pong"})),
                            SEND_TIMEOUT_SECONDS,
                        )

            reader_task = asyncio.create_task(read_client())
            while True:
                if reader_task.done():
                    await reader_task
                    break
                if listener_task.done():
                    await listener_task
                    raise GatewayRetryable("realtime broker subscription ended")
                try:
                    raw_event = await asyncio.wait_for(queue.get(), timeout=1)
                except asyncio.TimeoutError:
                    continue
                event = decode_world_event(raw_event)
                if event["world_id"] != world_id:
                    raise GatewayRejected("broker delivered an event for another world")
                if not _valid_broker_event(event):
                    raise GatewayRejected("broker delivered a malformed world event")
                sequence = event["sequence"]
                if sequence <= last_sequence:
                    continue
                if sequence != last_sequence + 1:
                    # Pub/Sub may lose messages; recover from authoritative state.
                    last_sequence = await send_snapshot(
                        websocket, send_lock, minimum_sequence=sequence
                    )
                    continue
                async with send_lock:
                    await asyncio.wait_for(
                        websocket.send_text(raw_event.decode("utf-8")),
                        SEND_TIMEOUT_SECONDS,
                    )
                last_sequence = sequence

        except GatewayRetryable:
            if accepted:
                try:
                    await websocket.close(code=1013)
                except RuntimeError:
                    pass
        except asyncio.TimeoutError:
            if accepted:
                try:
                    await websocket.close(code=1013)
                except RuntimeError:
                    pass
        except (GatewayRejected, WebSocketDisconnect, ValueError):
            if accepted:
                try:
                    await websocket.close(code=1008)
                except RuntimeError:
                    pass
        except Exception:
            logger.exception("Realtime websocket failed")
            if accepted:
                try:
                    await websocket.close(code=1011)
                except RuntimeError:
                    pass
        finally:
            for task in (reader_task, listener_task):
                if task is not None:
                    task.cancel()
            for task in (reader_task, listener_task):
                if task is not None:
                    await asyncio.gather(task, return_exceptions=True)
            slots.release()

