#!/usr/bin/env python3
"""Launch the installed Claude Code CLI against an explicitly selected gateway."""
import argparse
import os
import subprocess
import sys
from urllib.parse import urlsplit

def gateway_url(value):
    try:
        u = urlsplit(value)
        if (not u.hostname or u.username is not None or u.password is not None
                or u.query or u.fragment or u.scheme not in ("https", "http")):
            raise ValueError
        if u.scheme == "http" and u.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError
        _ = u.port
    except ValueError:
        raise argparse.ArgumentTypeError("use HTTPS or loopback HTTP; no embedded credentials, query or fragment")
    return value.rstrip("/")

def launch_env(base, gateway, model, token):
    if not token or not token.strip():
        raise ValueError("set CLAUDE_GATEWAY_TOKEN to the gateway credential")
    env = dict(base)
    for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_CUSTOM_HEADERS",
                "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
                "CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CODE_USE_AGENT_PLATFORM",
                "ANTHROPIC_SMALL_FAST_MODEL", "CLAUDE_CODE_SUBAGENT_MODEL",
                "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL",
                "ANTHROPIC_DEFAULT_HAIKU_MODEL"):
        env.pop(key, None)
    env.update({
        "ANTHROPIC_BASE_URL": gateway,
        "ANTHROPIC_AUTH_TOKEN": token,
        "ANTHROPIC_MODEL": model,
        "ANTHROPIC_DEFAULT_OPUS_MODEL": model,
        "ANTHROPIC_DEFAULT_SONNET_MODEL": model,
        "ANTHROPIC_DEFAULT_HAIKU_MODEL": model,
        "ANTHROPIC_SMALL_FAST_MODEL": model,
        "CLAUDE_CODE_SUBAGENT_MODEL": model,
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    })
    return env

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--gateway", required=True, type=gateway_url)
    p.add_argument("--model", required=True, help="exact model ID exposed by the gateway")
    p.add_argument("--claude-bin", default="claude")
    p.add_argument("args", nargs=argparse.REMAINDER, help="Claude arguments after --")
    a = p.parse_args(argv)
    args = a.args[1:] if a.args[:1] == ["--"] else a.args
    if not a.model.strip() or a.model.startswith("-") or any(c.isspace() for c in a.model):
        p.error("provide a nonempty model ID without whitespace")
    if any(s == "--model" or s.startswith("--model=") for s in args):
        p.error("select the model with the launcher's --model option")
    try:
        env = launch_env(os.environ, a.gateway, a.model, os.environ.get("CLAUDE_GATEWAY_TOKEN"))
        return subprocess.call([a.claude_bin, "--model", a.model, *args], env=env)
    except (ValueError, OSError) as e:
        print("universal-models:", e, file=sys.stderr)
        return 2

if __name__ == "__main__":
    sys.exit(main())
