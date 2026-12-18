"""Versioned event envelope for shared-world realtime fan-out.

Transport-neutral by design: Redis/WebSocket adapters are separate and are not
implemented by this module.
"""
from __future__ import annotations

import json
from typing import Any

PROTOCOL_VERSION = 1
MAX_EVENT_BYTES = 64 * 1024
EVENT_TYPES = frozenset({"snapshot", "fish_moved", "fish_removed", "fish_spawned", "shot_resolved"})


class InvalidWorldEvent(ValueError):
    """Raised when an event cannot be safely encoded or decoded."""


def encode_world_event(
    world_id: str, sequence: int, event_type: str, payload: dict[str, Any]
) -> bytes:
    if not isinstance(world_id, str) or not world_id or len(world_id) > 128:
        raise InvalidWorldEvent("world_id must be a non-empty string up to 128 characters")
    if type(sequence) is not int or sequence < 0:
        raise InvalidWorldEvent("sequence must be a non-negative integer")
    if not isinstance(event_type, str) or event_type not in EVENT_TYPES:
        raise InvalidWorldEvent("unsupported event_type")
    if not isinstance(payload, dict):
        raise InvalidWorldEvent("payload must be an object")

    try:
        raw = json.dumps(
            {
                "v": PROTOCOL_VERSION,
                "world_id": world_id,
                "sequence": sequence,
                "type": event_type,
                "payload": payload,
            },
            separators=(",", ":"),
            sort_keys=True,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError) as exc:
        raise InvalidWorldEvent("payload must contain JSON-safe finite values") from exc
    if len(raw) > MAX_EVENT_BYTES:
        raise InvalidWorldEvent("event exceeds the 64 KiB limit")
    return raw


def decode_world_event(raw: bytes | str) -> dict[str, Any]:
    if isinstance(raw, bytes):
        if len(raw) > MAX_EVENT_BYTES:
            raise InvalidWorldEvent("event exceeds the 64 KiB limit")
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise InvalidWorldEvent("event must be UTF-8") from exc
    elif not isinstance(raw, str):
        raise InvalidWorldEvent("event must be bytes or text")
    try:
        if len(raw.encode("utf-8")) > MAX_EVENT_BYTES:
            raise InvalidWorldEvent("event exceeds the 64 KiB limit")
    except UnicodeEncodeError as exc:
        raise InvalidWorldEvent("event must be valid UTF-8 text") from exc
    def reject_constant(value: str) -> None:
        raise ValueError(f"non-standard JSON constant: {value}")

    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON object key")
            result[key] = value
        return result

    try:
        event = json.loads(
            raw,
            parse_constant=reject_constant,
            object_pairs_hook=reject_duplicate_keys,
        )
    except (json.JSONDecodeError, UnicodeError, ValueError) as exc:
        raise InvalidWorldEvent("event must be valid strict JSON") from exc
    if not isinstance(event, dict) or set(event) != {"v", "world_id", "sequence", "type", "payload"}:
        raise InvalidWorldEvent("event envelope has an invalid shape")
    if event["v"] != PROTOCOL_VERSION or type(event["v"]) is not int:
        raise InvalidWorldEvent("unsupported protocol version")
    if not isinstance(event["world_id"], str) or not event["world_id"] or len(event["world_id"]) > 128:
        raise InvalidWorldEvent("invalid world_id")
    if type(event["sequence"]) is not int or event["sequence"] < 0:
        raise InvalidWorldEvent("invalid sequence")
    if not isinstance(event["type"], str) or event["type"] not in EVENT_TYPES:
        raise InvalidWorldEvent("unsupported event_type")
    if not isinstance(event["payload"], dict):
        raise InvalidWorldEvent("payload must be an object")
    return event
