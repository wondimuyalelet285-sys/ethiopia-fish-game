"""Isolated Telegram-authenticated HTTP runtime for virtual-coin shot commands.

This process is separate from the WebSocket gateway and uses only the
SHOT_COMMAND_DATABASE_URL credential. It is staging-only and is not mounted
into the live FastAPI application.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any, Callable
from urllib.parse import urlsplit

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from postgres_shot_service import PostgresShotService, ShotRejected

logger = logging.getLogger("ethiopia_fish_game.shot_runtime")


class ShotCommandBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    command_id: str = Field(
        min_length=36,
        max_length=36,
        pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$",
    )
    x: float = Field(ge=0, le=1, allow_inf_nan=False)
    y: float = Field(ge=0, le=1, allow_inf_nan=False)
    amount: StrictInt = Field(ge=1, le=50)

    @field_validator("x", "y", mode="before")
    @classmethod
    def validate_numeric_coordinates(cls, value):
        if type(value) not in (int, float):
            raise ValueError("coordinates must be JSON numbers")
        return float(value)


async def _run_bounded_database_call(slots: asyncio.Semaphore, operation: Callable[..., Any], *args: Any) -> Any:
    """Hold a DB concurrency slot until its worker thread actually exits."""
    task = asyncio.create_task(asyncio.to_thread(operation, *args))

    def release_slot(completed: asyncio.Task) -> None:
        try:
            completed.exception()
        except asyncio.CancelledError:
            pass
        slots.release()

    try:
        return await asyncio.shield(task)
    finally:
        if task.done():
            release_slot(task)
        else:
            task.add_done_callback(release_slot)


def create_shot_command_app(
    *,
    pool: Any,
    verify_init_data: Callable[[str], dict[str, Any]],
    allowed_origins: tuple[str, ...],
    service_factory: Callable[[Callable[[], Any]], Any] = PostgresShotService,
    max_in_flight: int = 64,
    max_auth_checks: int = 32,
) -> FastAPI:
    """Create the isolated shot API with Telegram identity as the only identity source."""
    if pool is None or not callable(getattr(pool, "open", None)) or not callable(getattr(pool, "close", None)):
        raise ValueError("an unopened staging PostgreSQL pool is required")
    origins = frozenset(allowed_origins)
    if not origins:
        raise ValueError("allowed_origins must contain an explicit HTTPS origin")
    for origin in origins:
        parsed = urlsplit(origin)
        try:
            _ = parsed.port
        except ValueError:
            raise ValueError("allowed_origins must contain valid bare HTTPS origins") from None
        if (not isinstance(origin, str) or parsed.scheme != "https" or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
            raise ValueError("allowed_origins must contain valid bare HTTPS origins")
    if type(max_in_flight) is not int or not 1 <= max_in_flight <= 256:
        raise ValueError("max_in_flight must be between 1 and 256")
    if type(max_auth_checks) is not int or not 1 <= max_auth_checks <= 128:
        raise ValueError("max_auth_checks must be between 1 and 128")

    slots = asyncio.Semaphore(max_in_flight)
    auth_slots = asyncio.Semaphore(max_auth_checks)

    async def verify_request(init_data: str) -> dict[str, Any]:
        try:
            await asyncio.wait_for(auth_slots.acquire(), timeout=0.25)
        except asyncio.TimeoutError:
            raise HTTPException(status_code=429, detail="authentication_service_busy") from None

        task = asyncio.create_task(asyncio.to_thread(verify_init_data, init_data))

        def release_auth_slot(completed: asyncio.Task) -> None:
            # Keep capacity occupied until the underlying worker thread exits.
            try:
                completed.exception()
            except asyncio.CancelledError:
                pass
            auth_slots.release()

        task.add_done_callback(release_auth_slot)
        try:
            result = await asyncio.wait_for(asyncio.shield(task), timeout=5)
        except asyncio.TimeoutError:
            raise HTTPException(status_code=503, detail="authentication_service_unavailable") from None
        except Exception:
            raise HTTPException(status_code=401, detail="telegram_auth_invalid") from None
        if not isinstance(result, dict):
            raise HTTPException(status_code=401, detail="telegram_auth_invalid")
        return result
    service = service_factory(lambda: pool.connection())

    @asynccontextmanager
    async def lifespan(_app):
        opened = False
        try:
            await asyncio.to_thread(pool.open, wait=True)
            opened = True
            yield
        finally:
            if opened:
                await asyncio.to_thread(pool.close)

    app = FastAPI(title="Ethiopia Fish Game — isolated shot command service", lifespan=lifespan)
    app.state.fish_game_environment = "staging"
    app.state.staging_process_role = "shot-command"
    app.state.shot_service = service

    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(origins),
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["content-type", "x-telegram-init-data"],
        max_age=300,
    )

    @app.middleware("http")
    async def prevent_private_api_caching(request: Request, call_next):
        response = await call_next(request)
        if request.url.path in {"/api/balance", "/api/shoot"}:
            # Balances and shot results are player-specific. Explicitly prevent
            # browser, proxy, and CDN caches from retaining private responses,
            # including authentication and validation errors.
            response.headers["Cache-Control"] = "no-store, private"
            response.headers["Pragma"] = "no-cache"
        return response

    @app.get("/healthz")
    async def healthz():
        return {"ok": True, "environment": "staging", "role": "shot-command"}

    @app.get("/readyz")
    async def readyz():
        def check_database():
            with pool.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    row = cursor.fetchone()
            if not row or row[0] != 1:
                raise RuntimeError("database readiness probe failed")

        try:
            await asyncio.wait_for(asyncio.to_thread(check_database), timeout=3)
        except Exception:
            raise HTTPException(status_code=503, detail="staging_dependencies_unavailable") from None
        return {"ok": True, "environment": "staging", "role": "shot-command"}

    @app.get("/api/balance")
    async def balance(
        request: Request,
        init_data: str = Header(default="", alias="X-Telegram-Init-Data"),
    ):
        origin = request.headers.get("origin", "")
        if origin not in origins:
            raise HTTPException(status_code=403, detail="origin_not_allowed")
        if not init_data or len(init_data) > 16_384:
            raise HTTPException(status_code=401, detail="telegram_auth_required")
        user = await verify_request(init_data)
        player_id = user.get("id") if isinstance(user, dict) else None
        if type(player_id) is not int or player_id <= 0:
            raise HTTPException(status_code=401, detail="telegram_auth_invalid")
        try:
            await asyncio.wait_for(slots.acquire(), timeout=0.25)
        except asyncio.TimeoutError:
            raise HTTPException(status_code=429, detail="shot_service_busy") from None
        try:
            result = await _run_bounded_database_call(
                slots,
                service.ensure_player_account,
                player_id,
                user.get("username", "") if isinstance(user.get("username", ""), str) else "",
            )
            if (
                not isinstance(result, dict)
                or type(result.get("coins")) is not int
                or result["coins"] < 0
                or type(result.get("banned")) is not bool
            ):
                raise RuntimeError("account provisioning returned an invalid result")
            # The provisioning transaction already read the authoritative
            # balance. Reuse it instead of opening a second DB transaction.
            result = {
                "ok": True,
                "coins": result["coins"],
                "banned": result["banned"],
            }
        except ShotRejected:
            raise HTTPException(status_code=401, detail="telegram_auth_invalid") from None
        except Exception as exc:
            logger.error("Balance lookup failed: %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="balance_service_unavailable") from None
        if isinstance(result, dict) and result.get("error") == "account_not_found":
            raise HTTPException(status_code=404, detail="player_account_not_initialized")
        return result

    @app.post("/api/shoot")
    async def shoot(
        body: ShotCommandBody,
        request: Request,
        init_data: str = Header(default="", alias="X-Telegram-Init-Data"),
    ):
        origin = request.headers.get("origin", "")
        if origin not in origins:
            raise HTTPException(status_code=403, detail="origin_not_allowed")
        if not init_data or len(init_data) > 16_384:
            raise HTTPException(status_code=401, detail="telegram_auth_required")
        user = await verify_request(init_data)
        player_id = user.get("id") if isinstance(user, dict) else None
        if type(player_id) is not int or player_id <= 0:
            raise HTTPException(status_code=401, detail="telegram_auth_invalid")

        try:
            await asyncio.wait_for(slots.acquire(), timeout=0.25)
        except asyncio.TimeoutError:
            raise HTTPException(status_code=429, detail="shot_service_busy") from None
        def provision_and_fire():
            service.ensure_player_account(
                player_id,
                user.get("username", "") if isinstance(user.get("username", ""), str) else "",
            )
            return service.fire(
                player_id,
                body.command_id,
                body.x,
                body.y,
                body.amount,
            )

        try:
            result = await _run_bounded_database_call(slots, provision_and_fire)
        except ShotRejected:
            raise HTTPException(status_code=422, detail="invalid_shot_command") from None
        except Exception as exc:
            logger.error("Shot command failed: %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="shot_service_unavailable") from None
        return result

    return app
