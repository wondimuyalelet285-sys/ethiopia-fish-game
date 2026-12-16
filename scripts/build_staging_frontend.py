"""Build a safe, staging-only static frontend package.

Only browser assets are copied. Service URLs are injected from build-time
environment variables; server credentials are never accepted or emitted.
"""
from __future__ import annotations

import argparse
import html
import os
import re
import shutil
from pathlib import Path
from urllib.parse import urlsplit

LIVE_HOST = "ethiopia-fish-game.onrender.com"
ASSETS = (
    "staging-fish-arcade.html",
    "staging_fish_arcade.js",
    "realtime_client.js",
    "shot_command_client.js",
)


class FrontendBuildError(ValueError):
    """Raised when staging frontend build configuration is unsafe."""


def _parse_url(value: str, setting: str):
    if not isinstance(value, str) or not value or value != value.strip():
        raise FrontendBuildError(f"{setting} is required and must not contain whitespace")
    try:
        parsed = urlsplit(value)
        _ = parsed.port
        hostname = parsed.hostname
    except ValueError:
        raise FrontendBuildError(f"{setting} is not a valid URL") from None
    if not hostname or parsed.username is not None or parsed.password is not None:
        raise FrontendBuildError(f"{setting} must contain a hostname and no credentials")
    if hostname.rstrip(".").lower() == LIVE_HOST:
        raise FrontendBuildError(f"{setting} must not point to the live Render host")
    return parsed


def validate_frontend_config(env: dict[str, str]) -> dict[str, str]:
    """Validate the three public staging URLs; no secret is read or returned."""
    required = (
        "STAGING_FRONTEND_ORIGIN",
        "STAGING_SHOT_API_URL",
        "STAGING_GATEWAY_WSS_URL",
    )
    missing = [key for key in required if not env.get(key, "").strip()]
    if missing:
        raise FrontendBuildError("Missing frontend build settings: " + ", ".join(missing))

    origin_value = env["STAGING_FRONTEND_ORIGIN"].strip()
    origin = _parse_url(origin_value, "STAGING_FRONTEND_ORIGIN")
    if (
        origin.scheme != "https"
        or origin.path not in ("", "/")
        or origin.query
        or origin.fragment
    ):
        raise FrontendBuildError("STAGING_FRONTEND_ORIGIN must be a bare HTTPS origin")

    shot_value = env["STAGING_SHOT_API_URL"].strip()
    shot = _parse_url(shot_value, "STAGING_SHOT_API_URL")
    if shot.scheme != "https" or shot.path != "/api/shoot" or shot.query or shot.fragment:
        raise FrontendBuildError("STAGING_SHOT_API_URL must be an HTTPS /api/shoot URL")

    socket_value = env["STAGING_GATEWAY_WSS_URL"].strip()
    socket = _parse_url(socket_value, "STAGING_GATEWAY_WSS_URL")
    if socket.scheme != "wss" or socket.path != "/ws/world" or socket.query or socket.fragment:
        raise FrontendBuildError("STAGING_GATEWAY_WSS_URL must be a WSS /ws/world URL")

    return {
        "origin": origin_value.rstrip("/"),
        "shot": shot_value,
        "socket": socket_value,
    }


def build_frontend_package(
    repository_root: str | Path,
    output_dir: str | Path,
    env: dict[str, str],
) -> Path:
    """Copy a strict browser-asset allowlist and inject validated public URLs."""
    root = Path(repository_root).resolve()
    output = Path(output_dir).resolve()
    if output == root:
        raise FrontendBuildError("output directory must not be the repository root")
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise FrontendBuildError("output directory must be absent or empty; refusing to leave stale files")
    config = validate_frontend_config(env)

    sources = {name: root / name for name in ASSETS}
    missing = [name for name, path in sources.items() if not path.is_file()]
    if missing:
        raise FrontendBuildError("Missing browser assets: " + ", ".join(missing))

    html_text = sources["staging-fish-arcade.html"].read_text(encoding="utf-8")
    replacements = {
        "data-shot-endpoint": config["shot"],
        "data-world-socket": config["socket"],
    }
    for attribute, value in replacements.items():
        pattern = re.compile(rf'({re.escape(attribute)}=")[^"]*(")')
        html_text, count = pattern.subn(
            lambda match: match.group(1) + html.escape(value, quote=True) + match.group(2),
            html_text,
        )
        if count != 1:
            raise FrontendBuildError(f"Expected exactly one {attribute} placeholder")

    if "STAGING_" in html_text:
        raise FrontendBuildError("Unresolved staging URL placeholder remains in frontend HTML")

    output.mkdir(parents=True, exist_ok=True)
    # Static hosts serve index.html by default. Publish the staging page under
    # that conventional entry name while keeping its source filename in git.
    (output / "index.html").write_text(html_text, encoding="utf-8")
    for name in ("staging_fish_arcade.js", "realtime_client.js", "shot_command_client.js"):
        shutil.copyfile(sources[name], output / name)
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a staging-only static fish arcade frontend")
    parser.add_argument("--output", default="dist/staging-frontend")
    args = parser.parse_args()
    try:
        destination = build_frontend_package(
            Path(__file__).resolve().parents[1],
            args.output,
            dict(os.environ),
        )
    except FrontendBuildError as exc:
        print(f"STAGING FRONTEND BUILD FAILED: {exc}")
        return 2
    print(f"Staging frontend package created at: {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
