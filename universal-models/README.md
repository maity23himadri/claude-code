# Universal model launcher (experimental)

This independent integration keeps the installed Claude Code runtime, tools and permission settings unchanged. It uses the documented Anthropic Messages gateway interface. The repository does not contain the proprietary core runtime. No upstream binary is patched or redistributed here.

## Use an existing gateway

Install Claude Code through its official distribution. Install Python 3.9+. Obtain a credential for an Anthropic Messages-compatible gateway (not a browser-session token). In a shell:

```sh
read -r -s CLAUDE_GATEWAY_TOKEN
export CLAUDE_GATEWAY_TOKEN
python3 universal-models/run.py --gateway https://your-gateway.example --model your-model-id
```

Use the gateway's actual model ID. For noninteractive mode append `-- -p "your task"`. Switch models by relaunching with another ID. No global config file is written. The launcher configures main and default tier/subagent model environment variables. Existing managed settings, agent-specific model overrides or CLI-version behavior may take precedence; verify actual model identity at the gateway. Do not point a gateway at an untrusted service; prompts, source code and tool results go there.

## Run a local gateway

Create a virtual environment and install an independently reviewed, pinned LiteLLM proxy release according to its official installation documentation. Copy gateway.example.yaml to a private config file, remove unused routes, and replace example upstream IDs with valid model IDs. Set only the provider API keys needed for the selected routes, via environment or a secret manager. Set LITELLM_MASTER_KEY to a strong random admin secret in the gateway process only. Provision a separate scoped virtual key using the gateway's supported key-management mechanism (which may require a database). Set CLAUDE_GATEWAY_TOKEN to that client key, not the master key. For a local OpenAI-compatible backend with no authentication, set LOCAL_MODEL_API_KEY to a non-secret placeholder; the backend must be bound to loopback.

```sh
litellm --config /path/to/private-config.yaml --host 127.0.0.1 --port 4000
```

In another shell set the scoped CLAUDE_GATEWAY_TOKEN and run:

```sh
python3 universal-models/run.py --gateway http://127.0.0.1:4000 --model claude-compatible-local
```

Example routes cover Anthropic, OpenAI, Gemini, DeepSeek, OpenRouter and a local OpenAI-compatible endpoint (e.g. llama.cpp, Ollama or vLLM configured to expose chat completions). Other providers can be configured using their supported LiteLLM provider prefix and credentials. Gateway aliases are routing names, not claims that an upstream model is Claude.

## Compatibility and validation

Provider/model support is conditional on Messages translation, streaming, tool calls and tool results. Text-only models cannot provide every coding-agent feature. Vision, context length, thinking, cache semantics, token accounting and model selection can vary. Do not disable permission prompts to work around model incompatibilities. Never send provider keys to an untrusted gateway or commit credentials. Use HTTPS for remote gateways and bind local services to loopback.

Run launcher unit tests:
```sh
python3 -m unittest discover -s universal-models -p 'test_*.py' -v
```

These tests validate launcher behavior with mocked process execution, not actual model capability. Before production use, test live streaming, multi-turn tool calls, tool result handling, file edits with approval, cancellation, session resume and all model roles on the installed CLI version. No claim of universal compatibility is made.

References: https://code.claude.com/docs/en/llm-gateway and https://docs.litellm.ai/docs/proxy/client_setup/claude_code .

## Per-role routing and opt-in qualification

Use --opus, --sonnet, --haiku, --fast and --subagent to override individual roles with gateway model aliases; unspecified roles default to --model. Use --discover to request model discovery on supported Claude Code versions. Managed settings and agent-specific overrides remain authoritative.

Run the following explicit, potentially billable compatibility check before starting a session:

    python3 universal-models/run.py --gateway http://127.0.0.1:4000 --model claude-compatible-local --check

The check makes two synthetic Messages calls per distinct selected alias: a forced echo tool call, then a tool-result continuation over SSE. It does not execute arbitrary tools, prove model identity, or validate every Claude Code feature. It may reject models that support ordinary tools but not forced tool selection. No probe runs by default. The probe's per-operation network timeout is not an overall deadline.

The launcher removes a defined list of known provider credentials from the child environment, rejects malformed endpoint/model/token inputs, and refuses redirects during its own probe. This is defense in depth, not a sandbox: the gateway bearer token, other inherited variables, local credential stores, hooks and settings may still be accessible to the installed CLI and its subprocesses. Run the gateway and CLI under separate least-privilege accounts where feasible; review managed/user/project settings, and use a scoped budget-limited key. No changes to permission enforcement or authentication mechanisms are made.

## Audit evidence

Baseline: f10c662e2d5ff2f80de8b71104b239096adf3b02.
Python 3.13.5 local unit suite: 12 passed, 0 failures; HTTP and child process are mocked. No actual provider or Claude binary was tested because the verification environment has no Claude installation or external DNS. This is not production qualification.
