#!/usr/bin/env python3
"""Launch Claude Code using a selected Messages-compatible gateway."""
import argparse
import json
import os
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROLES = {"opus": "ANTHROPIC_DEFAULT_OPUS_MODEL", "sonnet": "ANTHROPIC_DEFAULT_SONNET_MODEL",
         "haiku": "ANTHROPIC_DEFAULT_HAIKU_MODEL", "fast": "ANTHROPIC_SMALL_FAST_MODEL",
         "subagent": "CLAUDE_CODE_SUBAGENT_MODEL"}
DROP = ("ANTHROPIC_API_KEY", "ANTHROPIC_CUSTOM_HEADERS", "CLAUDE_CODE_OAUTH_TOKEN",
        "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
        "CLAUDE_CODE_USE_AGENT_PLATFORM", "CLAUDE_GATEWAY_TOKEN", "LITELLM_MASTER_KEY",
        "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "DEEPSEEK_API_KEY",
        "OPENROUTER_API_KEY", "LOCAL_MODEL_API_KEY", "ZAI_API_KEY", "GLM_API_KEY",
        "DASHSCOPE_API_KEY", "MOONSHOT_API_KEY", "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AZURE_OPENAI_API_KEY")


def gateway_url(value):
    try:
        u = urlsplit(value)
        if (not u.hostname or u.username is not None or u.password is not None
                or u.query or u.fragment or u.scheme not in ("https", "http")
                or any(ord(c) <= 32 or ord(c) == 127 for c in value) or "\\" in value):
            raise ValueError
        if u.scheme == "http" and u.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError
        _ = u.port
    except ValueError:
        raise argparse.ArgumentTypeError("use HTTPS or loopback HTTP; no credentials, whitespace, query or fragment")
    return value.rstrip("/")


def model_id(value):
    if not value or value.startswith("-") or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value):
        raise argparse.ArgumentTypeError("invalid model ID")
    return value


def valid_token(token):
    if not token or any(ord(c) < 33 or ord(c) > 126 for c in token):
        raise ValueError("set CLAUDE_GATEWAY_TOKEN to a printable gateway credential without whitespace")
    return token


def launch_env(base, gateway, model, token, roles=None, discover=False):
    env = dict(base)
    for key in DROP:
        env.pop(key, None)
    env.update({"ANTHROPIC_BASE_URL": gateway, "ANTHROPIC_AUTH_TOKEN": valid_token(token),
                "ANTHROPIC_MODEL": model, "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY": "1" if discover else "0"})
    for role, key in ROLES.items():
        env[key] = (roles or {}).get(role) or model
    if urlsplit(gateway).hostname in ("localhost", "127.0.0.1", "::1"):
        entries = [env.get("NO_PROXY", ""), env.get("no_proxy", ""), "localhost", "127.0.0.1", "::1"]
        env["NO_PROXY"] = env["no_proxy"] = ",".join(filter(None, entries))
    return env


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def probe(gateway, model, token, timeout=30):
    """Paid opt-in probe: synthetic tool call, tool result, and text SSE response."""
    opener = build_opener(NoRedirect())
    tool = {"name": "probe_echo", "description": "Echo a value", "input_schema": {
        "type": "object", "properties": {"value": {"type": "string"}}, "required": ["value"]}}
    messages = [{"role": "user", "content": "Call probe_echo with value ping."}]
    payload = {"model": model, "max_tokens": 256, "messages": messages, "tools": [tool],
               "tool_choice": {"type": "tool", "name": "probe_echo"}}
    def request(data):
        req = Request(gateway + "/v1/messages", json.dumps(data).encode(), headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + valid_token(token),
            "anthropic-version": "2023-06-01"})
        return opener.open(req, timeout=timeout)
    try:
        with request(payload) as response:
            raw = response.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise ValueError("oversized response")
            result = json.loads(raw)
        calls = [b for b in result["content"] if b.get("type") == "tool_use"]
        if (result.get("stop_reason") != "tool_use" or len(calls) != 1
                or calls[0].get("name") != "probe_echo" or not isinstance(calls[0].get("id"), str)
                or not calls[0]["id"] or calls[0].get("input") != {"value": "ping"}):
            raise ValueError("forced tool call did not match schema")
        messages += [{"role": "assistant", "content": result["content"]},
                     {"role": "user", "content": [{"type": "tool_result", "tool_use_id": calls[0]["id"],
                         "content": "ping"}, {"type": "text", "text": "Reply with the echoed value."}]}]
        payload.update(stream=True, tool_choice={"type": "auto"})
        with request(payload) as response:
            if response.headers.get_content_type() != "text/event-stream":
                raise ValueError("expected SSE content type")
            started = stopped = False
            text = []
            size = 0
            while True:
                line = response.readline(65537)
                size += len(line)
                if len(line) > 65536 or size > 1024 * 1024:
                    raise ValueError("oversized SSE response")
                if not line:
                    break
                if not line.startswith(b"data:"):
                    continue
                event = json.loads(line[5:].strip())
                kind = event.get("type")
                if kind == "error":
                    raise ValueError("SSE error event")
                if kind == "message_start":
                    started = True
                if kind == "content_block_delta" and event.get("delta", {}).get("type") == "text_delta":
                    text.append(event["delta"]["text"])
                if kind == "message_stop":
                    stopped = True
                    break
            if not (started and stopped and "ping" in "".join(text).lower()):
                raise ValueError("incomplete or incorrect streamed tool result")
    except HTTPError as e:
        raise ValueError(f"gateway HTTP {e.code}") from None
    except (URLError, OSError, KeyError, TypeError, AttributeError, ValueError) as e:
        raise ValueError("gateway compatibility probe failed (transport or response)") from None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--gateway", required=True, type=gateway_url)
    p.add_argument("--model", required=True, type=model_id)
    p.add_argument("--claude-bin", default="claude")
    for role in ROLES:
        p.add_argument("--" + role, type=model_id)
    p.add_argument("--discover", action="store_true", help="enable supported CLI gateway model discovery")
    p.add_argument("--check", action="store_true", help="run paid compatibility probes without launching Claude")
    p.add_argument("args", nargs=argparse.REMAINDER)
    a = p.parse_args(argv)
    args = a.args[1:] if a.args[:1] == ["--"] else a.args
    if any(s == "--model" or s.startswith("--model=") for s in args):
        p.error("select the model with the launcher's --model option")
    roles = {role: getattr(a, role) for role in ROLES}
    try:
        token = valid_token(os.environ.get("CLAUDE_GATEWAY_TOKEN"))
        if a.check:
            if args:
                p.error("--check cannot be combined with Claude arguments")
            for model in dict.fromkeys([a.model, *filter(None, roles.values())]):
                probe(a.gateway, model, token)
                print(f"PASS {model}: tool call, tool result, SSE")
            return 0
        env = launch_env(os.environ, a.gateway, a.model, token, roles, a.discover)
        status = subprocess.call([a.claude_bin, "--model", a.model, *args], env=env)
        return status if status >= 0 else 128 - status
    except (ValueError, OSError) as e:
        print("universal-models:", e, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130

if __name__ == "__main__":
    sys.exit(main())
