import argparse
import os
import unittest
from unittest.mock import patch
from run import gateway_url, launch_env, main

class LauncherTests(unittest.TestCase):
    def test_urls(self):
        for url in ("http://127.0.0.1:4000", "http://[::1]:4000", "https://gateway.example"):
            self.assertEqual(gateway_url(url + "/"), url)
        for url in ("http://remote.example", "ftp://localhost", "https://user:pass@example.com",
                    "https://example.com?token=x", "http://localhost.evil.test", "https://example.com:abc"):
            with self.assertRaises(argparse.ArgumentTypeError):
                gateway_url(url)

    def test_routes_all_tiers_and_preserves_parent(self):
        base = {"ANTHROPIC_API_KEY": "old", "CLAUDE_CODE_USE_BEDROCK": "1",
                "ANTHROPIC_CUSTOM_HEADERS": "secret", "PATH": "/bin"}
        env = launch_env(base, "http://localhost:4000", "custom/model", "gateway-key")
        for name in ("ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL",
                     "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_HAIKU_MODEL",
                     "ANTHROPIC_SMALL_FAST_MODEL", "CLAUDE_CODE_SUBAGENT_MODEL"):
            self.assertEqual(env[name], "custom/model")
        self.assertEqual(env["ANTHROPIC_AUTH_TOKEN"], "gateway-key")
        self.assertNotIn("ANTHROPIC_API_KEY", env)
        self.assertNotIn("CLAUDE_CODE_USE_BEDROCK", env)
        self.assertNotIn("ANTHROPIC_CUSTOM_HEADERS", env)
        self.assertEqual(base["ANTHROPIC_API_KEY"], "old")
        self.assertEqual(env["PATH"], "/bin")

    def test_missing_token(self):
        with self.assertRaises(ValueError):
            launch_env({}, "https://gateway.example", "m", "")

    @patch("run.subprocess.call", return_value=7)
    def test_invocation(self, call):
        with patch.dict(os.environ, {"CLAUDE_GATEWAY_TOKEN": "key"}, clear=True):
            result = main(["--gateway", "http://localhost:4000", "--model", "m",
                           "--", "-p", "hello; echo not-a-shell"])
        self.assertEqual(result, 7)
        self.assertEqual(call.call_args.args[0],
                         ["claude", "--model", "m", "-p", "hello; echo not-a-shell"])
        self.assertEqual(call.call_args.kwargs["env"]["ANTHROPIC_AUTH_TOKEN"], "key")

    @patch("run.subprocess.call")
    def test_reject_duplicate_model(self, call):
        with self.assertRaises(SystemExit):
            main(["--gateway", "http://localhost:4000", "--model", "m", "--", "--model=other"])
        call.assert_not_called()

if __name__ == "__main__":
    unittest.main()
