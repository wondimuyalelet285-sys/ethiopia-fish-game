import tempfile
import unittest
from pathlib import Path

from scripts.build_staging_frontend import (
    FrontendBuildError,
    build_frontend_package,
    validate_frontend_config,
)


VALID_ENV = {
    "STAGING_FRONTEND_ORIGIN": "https://fish-ui-staging.example.test",
    "STAGING_SHOT_API_URL": "https://fish-shot-staging.example.test/api/shoot",
    "STAGING_GATEWAY_WSS_URL": "wss://fish-ws-staging.example.test/ws/world",
}


class StagingFrontendBuildTests(unittest.TestCase):
    def test_validates_only_public_staging_urls(self):
        self.assertEqual(
            validate_frontend_config(VALID_ENV),
            {
                "origin": "https://fish-ui-staging.example.test",
                "shot": VALID_ENV["STAGING_SHOT_API_URL"],
                "socket": VALID_ENV["STAGING_GATEWAY_WSS_URL"],
            },
        )

    def test_rejects_live_render_host_even_with_trailing_dot(self):
        for key, value in (
            ("STAGING_FRONTEND_ORIGIN", "https://ethiopia-fish-game.onrender.com."),
            ("STAGING_SHOT_API_URL", "https://ethiopia-fish-game.onrender.com./api/shoot"),
            ("STAGING_GATEWAY_WSS_URL", "wss://ethiopia-fish-game.onrender.com./ws/world"),
        ):
            env = dict(VALID_ENV)
            env[key] = value
            with self.subTest(key=key), self.assertRaisesRegex(FrontendBuildError, "live Render"):
                validate_frontend_config(env)

    def test_rejects_insecure_or_wrong_endpoint_paths(self):
        for key, value in (
            ("STAGING_FRONTEND_ORIGIN", "http://fish-ui-staging.example.test"),
            ("STAGING_SHOT_API_URL", "http://fish-shot-staging.example.test/api/shoot"),
            ("STAGING_SHOT_API_URL", "https://fish-shot-staging.example.test/other"),
            ("STAGING_GATEWAY_WSS_URL", "ws://fish-ws-staging.example.test/ws/world"),
            ("STAGING_GATEWAY_WSS_URL", "wss://fish-ws-staging.example.test/other"),
        ):
            env = dict(VALID_ENV)
            env[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(FrontendBuildError):
                validate_frontend_config(env)

    def test_rejects_missing_configuration_and_credentials(self):
        env = dict(VALID_ENV)
        del env["STAGING_SHOT_API_URL"]
        with self.assertRaisesRegex(FrontendBuildError, "Missing"):
            validate_frontend_config(env)
        env = dict(VALID_ENV)
        env["STAGING_GATEWAY_WSS_URL"] = "wss://user:secret@fish-ws-staging.example.test/ws/world"
        with self.assertRaisesRegex(FrontendBuildError, "no credentials"):
            validate_frontend_config(env)

    def test_builds_only_allowlisted_assets_and_injects_urls(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "repo"
            output = Path(temp) / "published"
            root.mkdir()
            (root / "staging-fish-arcade.html").write_text(
                '<div data-shot-endpoint="https://STAGING_SHOT_API_HOST/api/shoot" '
                'data-world-socket="wss://STAGING_GATEWAY_HOST/ws/world"></div>'
                '<script type="module">import { startStagingFishArcade } from "./staging_fish_arcade.js"; '
                'startStagingFishArcade();</script>',
                encoding="utf-8",
            )
            for name in ("staging_fish_arcade.js", "realtime_client.js", "shot_command_client.js"):
                (root / name).write_text("// browser asset", encoding="utf-8")
            (root / "main.py").write_text("SECRET = 'not published'", encoding="utf-8")

            build_env = {
                **VALID_ENV,
                "TELEGRAM_BOT_TOKEN": "123456:must-never-be-published",
                "DATABASE_URL": "postgresql://private:db-secret@db.example.test/game",
                "REDIS_URL": "rediss://private:redis-secret@redis.example.test/0",
                "STAGING_PRIVATE_SECRET": "staging-secret-must-never-be-published",
            }
            result = build_frontend_package(root, output, build_env)
            self.assertEqual(result, output)
            expected_assets = {
                "index.html", "staging_fish_arcade.js",
                "realtime_client.js", "shot_command_client.js",
            }
            self.assertEqual({path.name for path in output.iterdir()}, expected_assets)
            page = (output / "index.html").read_text(encoding="utf-8")
            self.assertIn(VALID_ENV["STAGING_SHOT_API_URL"], page)
            self.assertIn(VALID_ENV["STAGING_GATEWAY_WSS_URL"], page)
            self.assertNotIn("STAGING_", page)
            self.assertIn('./staging_fish_arcade.js', page)
            for asset in output.iterdir():
                published = asset.read_text(encoding="utf-8")
                for secret in (
                    "TELEGRAM_BOT_TOKEN",
                    "must-never-be-published",
                    "postgresql://private",
                    "db-secret",
                    "rediss://private",
                    "redis-secret",
                    "STAGING_PRIVATE_SECRET",
                    "staging-secret-must-never-be-published",
                ):
                    with self.subTest(asset=asset.name, secret=secret):
                        self.assertNotIn(secret, published)
            self.assertFalse((output / "staging-fish-arcade.html").exists())
            self.assertFalse((output / "main.py").exists())

    def test_rejects_missing_or_duplicated_placeholders(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "repo"
            root.mkdir()
            (root / "staging-fish-arcade.html").write_text(
                '<div data-shot-endpoint="placeholder"></div>', encoding="utf-8"
            )
            for name in ("staging_fish_arcade.js", "realtime_client.js", "shot_command_client.js"):
                (root / name).write_text("// browser asset", encoding="utf-8")
            with self.assertRaisesRegex(FrontendBuildError, "data-world-socket"):
                build_frontend_package(root, Path(temp) / "dist", VALID_ENV)

    def test_refuses_nonempty_output_to_prevent_stale_assets(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "repo"
            output = Path(temp) / "dist"
            root.mkdir()
            output.mkdir()
            (output / "old-secret.txt").write_text("stale", encoding="utf-8")
            for name in (
                "staging-fish-arcade.html", "staging_fish_arcade.js",
                "realtime_client.js", "shot_command_client.js",
            ):
                (root / name).write_text("x", encoding="utf-8")
            with self.assertRaisesRegex(FrontendBuildError, "absent or empty"):
                build_frontend_package(root, output, VALID_ENV)

    def test_refuses_repository_root_as_output(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in (
                "staging-fish-arcade.html", "staging_fish_arcade.js",
                "realtime_client.js", "shot_command_client.js",
            ):
                (root / name).write_text("x", encoding="utf-8")
            with self.assertRaisesRegex(FrontendBuildError, "repository root"):
                build_frontend_package(root, root, VALID_ENV)


if __name__ == "__main__":
    unittest.main()
