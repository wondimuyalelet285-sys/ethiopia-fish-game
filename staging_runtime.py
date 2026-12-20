"""Isolated staging runtime lifecycle for the shared fish world.

This module is deliberately opt-in: callers construct staging-only adapters and
inject Telegram verification. It is not imported by the live application.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any, Callable

from fastapi import FastAPI, HTTPException

from postgres_outbox_dispatcher import PostgresOutboxDispatcher
from postgres_outbox_worker import PostgresOutboxWorker
from postgres_world_service import PostgresWorldService
from staging_app import create_staging_app
from shot_command_router import create_shot_command_router


def create_staging_runtime_app(
    *,
    pool: Any,
    broker: Any | None,
    verify_init_data: Callable[[str], dict[str, Any]],
    allowed_origins: tuple[str, ...],
    env: dict[str, str],
    world_id: str = "ethiopia-public-ocean",
    tick_interval: float = 0.25,
    run_world_tick: bool = False,
    run_outbox_worker: bool = False,
    enable_gateway: bool = True,
    shot_pool: Any | None = None,
    world_pool: Any | None = None,
    outbox_pool: Any | None = None,
):
    """Wire already-created staging adapters and own their startup/shutdown.

    The pool must be unopened and bounded. Background workers are disabled by
    default: run the authoritative world tick in exactly one dedicated process
    (or add distributed leader election first), otherwise multiple web replicas
    would advance the same world multiple times. The outbox worker is also an
    explicit opt-in and may be run as a separately managed worker process.
    Redis and PostgreSQL credentials are never read here; adapter construction
    and Telegram token injection remain the launcher's responsibility.
    """
    if pool is None or not callable(getattr(pool, "open", None)) or not callable(getattr(pool, "close", None)):
        raise ValueError("an unopened staging PostgreSQL pool is required")
    needs_broker = enable_gateway or run_outbox_worker
    redis_client = getattr(broker, "redis", None) if broker is not None else None
    if needs_broker and (redis_client is None or not callable(getattr(redis_client, "ping", None))):
        raise ValueError("a staging Redis broker with a ping-capable client is required for gateway/outbox roles")
    if not needs_broker and broker is not None:
        raise ValueError("world-tick-only runtime must not receive Redis credentials")
    optional_pools = {"shot_pool": shot_pool, "world_pool": world_pool, "outbox_pool": outbox_pool}
    for name, candidate in optional_pools.items():
        if candidate is not None and (
            not callable(getattr(candidate, "open", None))
            or not callable(getattr(candidate, "close", None))
            or not callable(getattr(candidate, "connection", None))
        ):
            raise ValueError(f"{name} must be an unopened PostgreSQL pool")
    if shot_pool is not None and not enable_gateway:
        raise ValueError("shot_pool can only be mounted when the gateway is enabled")
    if world_pool is not None and not run_world_tick:
        raise ValueError("world_pool can only be supplied when the world tick is enabled")
    if outbox_pool is not None and not run_outbox_worker:
        raise ValueError("outbox_pool can only be supplied when the outbox worker is enabled")
    selected_pools = [pool] + [item for item in optional_pools.values() if item is not None]
    if len({id(item) for item in selected_pools}) != len(selected_pools):
        raise ValueError("each staging PostgreSQL role must use a distinct pool")
    if isinstance(tick_interval, bool) or not isinstance(tick_interval, (int, float)) or not 0.05 <= tick_interval <= 1:
        raise ValueError("tick_interval must be between 0.05 and 1 second")

    repository = None
    world_database_pool = world_pool or pool
    outbox_database_pool = outbox_pool or pool
    world = PostgresWorldService(lambda: world_database_pool.connection(), world_id=world_id)
    worker = None
    if run_outbox_worker:
        dispatcher = PostgresOutboxDispatcher(
            lambda: outbox_database_pool.connection(),
            broker.publish,
        )
        worker = PostgresOutboxWorker(dispatcher)
    if enable_gateway:
        app = create_staging_app(
            broker=broker,
            snapshot_loader=lambda: repository.load_snapshot(),
            verify_init_data=verify_init_data,
            player_is_banned=lambda user_id: repository.player_is_banned(user_id),
            allowed_origins=allowed_origins,
            env=env,
            world_id=world_id,
        )
    else:
        # Worker-only processes must not expose the WebSocket gateway. Their
        # database and Redis ACLs intentionally lack the web role permissions.
        app = FastAPI(title="Ethiopia Fish Game — private staging worker")
        app.state.fish_game_environment = "staging"
        app.state.staging_process_role = "worker"

    if enable_gateway:
        app.state.staging_process_role = "web"
        if shot_pool is not None:
            app.include_router(create_shot_command_router(
                pool=shot_pool,
                verify_init_data=verify_init_data,
                allowed_origins=allowed_origins,
            ))

    @app.middleware("http")
    async def prevent_private_api_caching(request, call_next):
        response = await call_next(request)
        if request.url.path in {"/api/balance", "/api/shoot"}:
            response.headers["Cache-Control"] = "no-store, private"
            response.headers["Pragma"] = "no-cache"
        return response

    @app.get("/healthz")
    async def healthz():
        return {"ok": True, "environment": "staging", "role": app.state.staging_process_role}

    @app.get("/readyz")
    async def readyz():
        def check_database(candidate_pool):
            with candidate_pool.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    row = cursor.fetchone()
            if not row or row[0] != 1:
                raise RuntimeError("database readiness probe failed")

        try:
            for candidate_pool in selected_pools:
                await asyncio.wait_for(asyncio.to_thread(check_database, candidate_pool), timeout=3)
            if redis_client is not None:
                await asyncio.wait_for(redis_client.ping(), timeout=3)
        except Exception:
            raise HTTPException(status_code=503, detail="staging_dependencies_unavailable") from None
        return {"ok": True, "environment": "staging", "role": app.state.staging_process_role}

    @asynccontextmanager
    async def lifespan(_app):
        nonlocal repository
        opened_pools = []
        tick_lock_context = None
        tick_lock_connection = None
        try:
            for candidate_pool in selected_pools:
                await asyncio.to_thread(candidate_pool.open, wait=True)
                opened_pools.append(candidate_pool)
            if run_world_tick:
                # Hold a session-level advisory lock for the full worker
                # lifetime. A second tick process for this world must fail
                # closed rather than advancing shared fish twice as fast.
                tick_lock_context = world_database_pool.connection()
                tick_lock_connection = tick_lock_context.__enter__()
                try:
                    with tick_lock_connection.cursor() as cur:
                        cur.execute(
                            "SELECT pg_try_advisory_lock(hashtextextended(%s, 0))",
                            (f"ethiopia-fish-world-tick:{world_id}",),
                        )
                        lock_row = cur.fetchone()
                    tick_lock_connection.commit()
                    if not lock_row or not lock_row[0]:
                        raise RuntimeError("another authoritative world tick worker is active")
                except Exception:
                    tick_lock_context.__exit__(*__import__("sys").exc_info())
                    tick_lock_context = None
                    tick_lock_connection = None
                    raise
            if redis_client is not None:
                await asyncio.wait_for(redis_client.ping(), timeout=5)
            from staging_adapters import PostgresStagingRepository
            repository = PostgresStagingRepository(pool, world_id=world_id)

            stop = asyncio.Event()
            tasks = []
            if worker is not None:
                tasks.append(asyncio.create_task(worker.run(stop), name="staging-outbox-worker"))

            async def tick_loop():
                error_delay = float(tick_interval)
                while not stop.is_set():
                    started = asyncio.get_running_loop().time()
                    try:
                        await asyncio.to_thread(world.tick, float(tick_interval))
                        error_delay = float(tick_interval)
                        delay = max(0.0, float(tick_interval) - (asyncio.get_running_loop().time() - started))
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        # Avoid logging exception text because database errors can
                        # contain connection details. Back off instead of silently
                        # killing the authoritative world loop.
                        import logging
                        logging.getLogger("ethiopia_fish_game.staging").error(
                            "World tick failed: %s", type(exc).__name__
                        )
                        delay = error_delay
                        error_delay = min(5.0, error_delay * 2)
                    try:
                        await asyncio.wait_for(stop.wait(), timeout=delay)
                    except asyncio.TimeoutError:
                        pass

            if run_world_tick:
                tasks.append(asyncio.create_task(tick_loop(), name="staging-world-tick"))
            app.state.staging_repository = repository
            app.state.staging_world_service = world
            if worker is not None:
                app.state.staging_outbox_worker = worker
            yield
        finally:
            if "stop" in locals():
                # Let in-flight to_thread database operations finish before the
                # pool is closed. Both DB pool and Redis socket operations have
                # bounded timeouts in the staging adapters.
                stop.set()
                if tasks:
                    await asyncio.gather(*tasks, return_exceptions=True)
            close_broker = (getattr(broker, "aclose", None) or getattr(broker, "close", None)) if broker is not None else None
            close_redis = (getattr(redis_client, "aclose", None) or getattr(redis_client, "close", None)) if redis_client is not None else None
            try:
                if close_broker is not None:
                    result = close_broker()
                    if hasattr(result, "__await__"):
                        await result
                elif close_redis is not None:
                    result = close_redis()
                    if hasattr(result, "__await__"):
                        await result
            finally:
                try:
                    if tick_lock_connection is not None:
                        try:
                            with tick_lock_connection.cursor() as cur:
                                cur.execute(
                                    "SELECT pg_advisory_unlock(hashtextextended(%s, 0))",
                                    (f"ethiopia-fish-world-tick:{world_id}",),
                                )
                            tick_lock_connection.commit()
                        finally:
                            tick_lock_context.__exit__(None, None, None)
                finally:
                    for candidate_pool in reversed(opened_pools):
                        await asyncio.to_thread(candidate_pool.close)

    app.router.lifespan_context = lifespan
    return app
