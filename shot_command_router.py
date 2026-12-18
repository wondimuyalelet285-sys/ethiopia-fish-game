"""Reusable authenticated shot API router for isolated staging compositions.

The router deliberately owns no pool or broker lifecycle. The parent FastAPI
application must keep the supplied shot-role pool open for the router's entire
lifetime and close it only after all requests have drained.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

from fastapi import APIRouter, Header, HTTPException, Request

from postgres_shot_service import PostgresShotService, ShotRejected
from shot_command_runtime import ShotCommandBody, _run_bounded_database_call

logger = logging.getLogger("ethiopia_fish_game.shot_router")


def create_shot_command_router(
    *,
    pool: Any,
    verify_init_data: Callable[[str], dict[str, Any]],
    allowed_origins: tuple[str, ...],
    service_factory: Callable[[Callable[[], Any]], Any] = PostgresShotService,
    max_in_flight: int = 64,
    max_auth_checks: int = 32,
) -> APIRouter:
    """Build /api/balance and /api/shoot without owning application lifespan."""
    if pool is None or not callable(getattr(pool, "connection", None)):
        raise ValueError("a shot-role PostgreSQL pool is required")
    origins = frozenset(allowed_origins)
    if not origins:
        raise ValueError("allowed_origins must contain an explicit HTTPS origin")
    if type(max_in_flight) is not int or not 1 <= max_in_flight <= 256:
        raise ValueError("max_in_flight must be between 1 and 256")
    if type(max_auth_checks) is not int or not 1 <= max_auth_checks <= 128:
        raise ValueError("max_auth_checks must be between 1 and 128")

    slots = asyncio.Semaphore(max_in_flight)
    auth_slots = asyncio.Semaphore(max_auth_checks)
    service = service_factory(lambda: pool.connection())
    router = APIRouter()

    async def verify_request(init_data: str) -> dict[str, Any]:
        try:
            await asyncio.wait_for(auth_slots.acquire(), timeout=0.25)
        except asyncio.TimeoutError:
            raise HTTPException(status_code=429, detail="authentication_service_busy") from None
        task = asyncio.create_task(asyncio.to_thread(verify_init_data, init_data))

        def release_slot(completed: asyncio.Task) -> None:
            try:
                completed.exception()
            except asyncio.CancelledError:
                pass
            auth_slots.release()

        task.add_done_callback(release_slot)
        try:
            result = await asyncio.wait_for(asyncio.shield(task), timeout=5)
        except asyncio.TimeoutError:
            raise HTTPException(status_code=503, detail="authentication_service_unavailable") from None
        except Exception:
            raise HTTPException(status_code=401, detail="telegram_auth_invalid") from None
        if not isinstance(result, dict):
            raise HTTPException(status_code=401, detail="telegram_auth_invalid")
        return result

    async def authenticated_player(request: Request, init_data: str) -> tuple[dict[str, Any], int]:
        if request.headers.get("origin", "") not in origins:
            raise HTTPException(status_code=403, detail="origin_not_allowed")
        if not init_data or len(init_data) > 16_384:
            raise HTTPException(status_code=401, detail="telegram_auth_required")
        user = await verify_request(init_data)
        player_id = user.get("id")
        if type(player_id) is not int or player_id <= 0:
            raise HTTPException(status_code=401, detail="telegram_auth_invalid")
        return user, player_id

    async def acquire_database_slot() -> None:
        try:
            await asyncio.wait_for(slots.acquire(), timeout=0.25)
        except asyncio.TimeoutError:
            raise HTTPException(status_code=429, detail="shot_service_busy") from None

    @router.get("/api/balance")
    async def balance(
        request: Request,
        init_data: str = Header(default="", alias="X-Telegram-Init-Data"),
    ):
        user, player_id = await authenticated_player(request, init_data)
        await acquire_database_slot()
        try:
            result = await _run_bounded_database_call(
                slots,
                service.ensure_player_account,
                player_id,
                user.get("username", "") if isinstance(user.get("username", ""), str) else "",
            )
            if (not isinstance(result, dict) or type(result.get("coins")) is not int
                    or result["coins"] < 0 or type(result.get("banned")) is not bool):
                raise RuntimeError("account provisioning returned an invalid result")
            return {"ok": True, "coins": result["coins"], "banned": result["banned"]}
        except ShotRejected:
            raise HTTPException(status_code=401, detail="telegram_auth_invalid") from None
        except Exception as exc:
            logger.error("Balance lookup failed: %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="balance_service_unavailable") from None

    @router.post("/api/shoot")
    async def shoot(
        body: ShotCommandBody,
        request: Request,
        init_data: str = Header(default="", alias="X-Telegram-Init-Data"),
    ):
        user, player_id = await authenticated_player(request, init_data)
        await acquire_database_slot()

        def provision_and_fire():
            service.ensure_player_account(
                player_id,
                user.get("username", "") if isinstance(user.get("username", ""), str) else "",
            )
            return service.fire(player_id, body.command_id, body.x, body.y, body.amount)

        try:
            return await _run_bounded_database_call(slots, provision_and_fire)
        except ShotRejected:
            raise HTTPException(status_code=422, detail="invalid_shot_command") from None
        except Exception as exc:
            logger.error("Shot command failed: %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="shot_service_unavailable") from None

    router.state = type("ShotRouterState", (), {"shot_service": service})()
    return router
