import argparse
import io
import json
import os
import unittest
from email.message import Message
from unittest.mock import patch
from urllib.error import HTTPError
from run import gateway_url, model_id, launch_env, main, probe, NoRedirect

class Response(io.BytesIO):
    def __init__(self, data, mime="application/json"):
        super().__init__(data)
        self.headers = Message()
        self.headers["Content-Type"] = mime

CALL = {"type": "tool_use", "name": "probe_echo", "id": "t1", "input": {"value": "ping"}}

def first():
    return Response(json.dumps({"content": [CALL], "stop_reason": "tool_use"}).encode())

def stream(stop=True):
    events = [{"type": "message_start"}, {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "ping"}}]
    if stop:
        events.append({"type": "message_stop"})
    return Response(b"".join(b"data: " + json.dumps(e).encode() + b"\n\n" for e in events), "text/event-stream")

class Tests(unittest.TestCase):
    def test_urls(self):
        for url in ("http://127.0.0.1:4000", "http://[::1]:4000", "https://gateway.example"):
            self.assertEqual(gateway_url(url + "/"), url)
        for url in ("http://remote.example", "ftp://localhost", "https://user:pass@example.com", "https://example.com?token=x", "http://localhost.evil.test", "https://example.com:abc", "https://example.com\n", "https://example.com\\x"):
            with self.assertRaises(argparse.ArgumentTypeError):
                gateway_url(url)

    def test_model_ids(self):
        self.assertEqual(model_id("custom/model"), "custom/model")
        for value in ("", "-x", "x y", "x\x00"):
            with self.assertRaises(argparse.ArgumentTypeError):
                model_id(value)

    def test_roles_secrets_and_parent(self):
        base = {"ANTHROPIC_API_KEY": "old", "OPENAI_API_KEY": "secret", "CLAUDE_GATEWAY_TOKEN": "key", "LITELLM_MASTER_KEY": "master", "CLAUDE_CODE_USE_BEDROCK": "1", "ANTHROPIC_CUSTOM_HEADERS": "secret", "PATH": "/bin"}
        env = launch_env(base, "http://localhost:4000", "custom/model", "key", {"fast": "small", "subagent": "other"}, True)
        self.assertEqual(env["ANTHROPIC_DEFAULT_OPUS_MODEL"], "custom/model")
        self.assertEqual(env["ANTHROPIC_SMALL_FAST_MODEL"], "small")
        self.assertEqual(env["CLAUDE_CODE_SUBAGENT_MODEL"], "other")
        self.assertEqual(env["CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY"], "1")
        self.assertEqual(env["ANTHROPIC_AUTH_TOKEN"], "key")
        self.assertIn("localhost", env["NO_PROXY"])
        for key in base.keys() - {"PATH"}:
            self.assertNotIn(key, env)
        self.assertEqual(base["OPENAI_API_KEY"], "secret")
        self.assertEqual(env["PATH"], "/bin")

    def test_bad_tokens(self):
        for token in (None, "", "a\nb", "a b", "é"):
            with self.assertRaises(ValueError):
                launch_env({}, "https://gateway.example", "m", token)

    @patch("run.subprocess.call", return_value=-2)
    def test_launch(self, call):
        with patch.dict(os.environ, {"CLAUDE_GATEWAY_TOKEN": "key"}, clear=True):
            status = main(["--gateway", "http://localhost:4000", "--model", "m", "--", "-p", "hi; no shell"])
        self.assertEqual(status, 130)
        self.assertEqual(call.call_args.args[0], ["claude", "--model", "m", "-p", "hi; no shell"])

    @patch("run.subprocess.call")
    def test_duplicate_model(self, call):
        with self.assertRaises(SystemExit):
            main(["--gateway", "http://localhost:4000", "--model", "m", "--", "--model=other"])
        call.assert_not_called()

    @patch("run.build_opener")
    def test_probe_roundtrip(self, opener):
        op = opener.return_value.open
        op.side_effect = [first(), stream()]
        probe("https://gateway.example", "m", "key")
        req1, req2 = [c.args[0] for c in op.call_args_list]
        self.assertEqual(req1.full_url, "https://gateway.example/v1/messages")
        self.assertEqual(req1.get_header("Authorization"), "Bearer key")
        follow = json.loads(req2.data)
        self.assertTrue(follow["stream"])
        self.assertEqual(follow["messages"][-1]["content"][0]["tool_use_id"], "t1")

    @patch("run.build_opener")
    def test_truncated_stream(self, opener):
        opener.return_value.open.side_effect = [first(), stream(False)]
        with self.assertRaises(ValueError):
            probe("https://gateway.example", "m", "key")

    @patch("run.build_opener")
    def test_bad_tool(self, opener):
        opener.return_value.open.return_value = Response(b'{"content": [], "stop_reason": "end_turn"}')
        with self.assertRaises(ValueError):
            probe("https://gateway.example", "m", "key")

    @patch("run.build_opener")
    def test_http_error_redacted(self, opener):
        opener.return_value.open.side_effect = HTTPError("https://gateway.example", 401, "secret", {}, None)
        with self.assertRaisesRegex(ValueError, "HTTP 401"):
            probe("https://gateway.example", "m", "key")

    def test_redirect_denied(self):
        self.assertIsNone(NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil.example"))

    @patch("run.probe")
    @patch("run.subprocess.call")
    def test_check_distinct_roles(self, call, check):
        with patch.dict(os.environ, {"CLAUDE_GATEWAY_TOKEN": "key"}, clear=True):
            self.assertEqual(main(["--gateway", "http://localhost:4000", "--model", "m", "--fast", "s", "--haiku", "s", "--check"]), 0)
        self.assertEqual([c.args[1] for c in check.call_args_list], ["m", "s"])
        call.assert_not_called()

if __name__ == "__main__":
    unittest.main()
