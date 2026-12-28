"""agentic-os: a minimal multi-agent framework (Python package: agentic_os)."""
import importlib.util
import json
import os
from concurrent.futures import ThreadPoolExecutor
import itertools
import random
import re
import threading
import time
from pathlib import Path

from typing import Literal

import anthropic
import httpx2 as httpx  # the HTTP library this SDK is built on
import yaml
from anthropic import beta_tool
from pydantic import BaseModel

MODEL = "claude-opus-5-5"
# A provider is a family of models in three tiers. model="auto" routes each task to a tier of Claude;
# "auto:<provider>" uses that provider's tiers; "mixed[:<provider>]" puts heads on its complex tier and
# specialists on its standard tier. Claude is built in; others come from providers.yaml beside the team YAML.
AUTO = "auto"
# Non-Claude models go to an Anthropic-compatible gateway (e.g. LiteLLM); Claude models still go to Anthropic.
GATEWAY_URL = os.environ.get("AGENTIC_OS_GATEWAY_URL")
GATEWAY_TOKEN_ENV = "AGENTIC_OS_GATEWAY_TOKEN"

# Tier -> (model, effort). Ordered cheapest first: escalation moves right.
TIERS = {"simple": ("claude-haiku-5-5", "low"),
         "standard": ("claude-sonnet-5-5", "medium"),
         "complex": ("claude-opus-5-5", "high")}
LADDER = list(TIERS)
TIER_SETS = {"claude": TIERS}       # provider -> tiers
LABELS = {"claude": "Claude"}       # provider -> display name
ROUTERS = {"claude": "claude-haiku-5-5"}  # provider -> model that rates tasks (default: its simple tier)
VISION = {"claude": "claude-sonnet-5-5"}  # provider -> model that describes attached pictures (`vision:` in providers.yaml)


# Where providers.yaml is read from: the app's server keeps it in its database and sets this to fn(folder) -> text, or
# None for a folder it doesn't keep; without a server (the CLI) the file is read.
PROVIDERS_SOURCE = None


def providers_text(folder):
    """providers.yaml for `folder`: from the database when the server keeps it there, otherwise the file ('' if none)."""
    if PROVIDERS_SOURCE is not None:
        text = PROVIDERS_SOURCE(folder)
        if text is not None:
            return text
    path = Path(folder) / "providers.yaml"
    return path.read_text() if path.exists() else ""


def load_providers(folder):
    """Read providers.yaml for `folder`: name -> {label, simple, standard, complex, router (optional)}."""
    text = providers_text(folder)
    if text:
        for name, p in (yaml.safe_load(text) or {}).items():
            TIER_SETS[name] = {t: (p[t], None) for t in LADDER}
            LABELS[name] = p.get("label", name)
            if p.get("router"):
                ROUTERS[name] = p["router"]
            if p.get("vision"):
                VISION[name] = p["vision"]
    return TIER_SETS


def vision_model(mode=None):
    """The model that describes pictures for a run in `mode` (auto[:p], mixed[:p] or a model id); None if
    that provider has none."""
    mode = mode or MODEL
    if mode.split(":")[0] in (AUTO, "mixed"):
        return VISION.get(tier_set(mode))
    if mode.startswith("claude"):
        return VISION["claude"]
    for name, tiers in TIER_SETS.items():
        if mode in (m for m, _ in tiers.values()):
            return VISION.get(name)
    return None


def router_model(provider):
    return ROUTERS.get(provider) or TIER_SETS[provider]["simple"][0]


# Provider that plain "auto" / "mixed" use (Settings tab, or AGENTIC_OS_PROVIDER); Claude if it isn't configured.
DEFAULT_PROVIDER = os.environ.get("AGENTIC_OS_PROVIDER", "nvidia")


def tier_set(mode):
    """'auto:nvidia' -> 'nvidia'; plain 'auto' / 'mixed' -> the default provider."""
    if ":" in mode:
        return mode.split(":", 1)[1]
    return DEFAULT_PROVIDER if DEFAULT_PROVIDER in TIER_SETS else "claude"
NO_FALLBACK = {"claude-haiku-5-5"}  # server-side refusal fallback isn't offered for Haiku 5.5
ROUTER_PROMPT = """You route work inside an AI software company to the cheapest model that will do it well.
Pick one tier for the task:
- simple: short, well-specified, low-risk output: summaries, FAQs, checklists, reformatting, routine docs from clear inputs.
- standard: normal professional work: most writing, plans, marketing, straightforward code, reviews against a spec.
- complex: hard reasoning or high stakes: architecture, multi-file code, security review, legal or financial judgment,
  coordinating a team, resolving conflicting requirements, or anything where a mistake is costly.
When unsure between two tiers, pick the higher one. Give a one-sentence reason."""
# Server-side tools usable by name in YAML / Agent(tools=[...]).
BUILTIN_TOOLS = {
    "web_search": {"type": "web_search_20260318", "name": "web_search"},
    "web_fetch": {"type": "web_fetch_20260318", "name": "web_fetch"},
}
READ_CHARS = 40_000  # read_file returns at most this much at once (~10k tokens); longer files come in parts
LIST_CHARS = 20_000  # one list_files reply; a project with node_modules once listed 2M characters (~570k tokens)
SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "env", "__pycache__", ".pytest_cache", ".mypy_cache",
             ".ruff_cache", "dist", "build", ".next", ".nuxt", ".svelte-kit", ".turbo", ".cache", "target",
             "coverage", ".gradle", "Pods", "vendor", ".tox", ".idea", ".vscode", "test-results",
             "playwright-report", ".parcel-cache", ".agent-home"}
# Tokens one model call may send before older tool results in that task are shortened. A task that reads and writes
# many files re-sends all of them on every step; without this, a long task outgrows the model's context window.
CONTEXT_BUDGET = int(os.environ.get("AGENTIC_OS_CONTEXT_BUDGET", "250000"))
KEEP_RECENT = 6  # messages at the end of a task's conversation that are never shortened
TRIMMED = ("[older tool output removed to keep this conversation within the model's context window; "
           "read the file again if you still need it]")
WORKSPACE_NOTE = (
    "Save every deliverable with write_file. Paths are relative to the project folder root: "
    "write src/app.py, never ./src/app.py or src/src/app.py; check list_files for the existing layout first. "
    "Use list_files and read_file to read other people's work before you start. "
    "When done, reply with a short summary (under 150 words) and the paths you saved, not the full contents.")
# Added to every role that has a team in the run.
MANAGER_NOTE = (
    "You lead a team: plan, assign, review and decide; your team does the work. Split the work into small, "
    "self-contained pieces (one feature, module, screen or document each, with the files to read and what done "
    "looks like) rather than one big hand-off; send independent pieces together with delegate_parallel, giving "
    "a member several pieces when needed (copies of them work in parallel). Finish fast by going wide: send "
    "every piece that is ready in one delegate_parallel call (up to " + os.environ.get("AGENTIC_OS_MAX_PIECES", "32") + "), not a few at a time. "
    "Be precise: give each piece its own files or area so parallel work never edits the same file, and exact "
    "acceptance criteria; check every result against them and send back what falls short. Do not write code, documents "
    "or fixes yourself, apart from your own plan, decisions and summary files. When work comes back to you "
    "for rework (review findings, failed tests, security issues), split it by owner and hand each piece to the "
    "team member who owns that area, with the exact findings and files. Pieces that don't depend on each "
    "other go out together with delegate_parallel. If nobody on your team covers a piece of work, or a member "
    "failed at it twice, use request_hire: HR recruits a specialist who joins your team at once. You can only "
    "save plans, decisions and summaries yourself (Markdown or text).")
_client = None
# Set to a callable(dict) to receive events: start/model/done/file for the UI, plus
# memory (an agent's history after each turn) and task_output (sequential tasks) for checkpoints.
on_event = None
cancel = threading.Event()  # set to stop the current run at the next safe point


class Stopped(Exception):
    """The run was stopped on request."""


def _check_cancel():
    if cancel.is_set():
        raise Stopped("stopped by user")
_local = threading.local()  # per thread: ids of the agents working in this chain of hand-offs
_ids = itertools.count(1)
MAX_PARALLEL = int(os.environ.get("AGENTIC_OS_MAX_PARALLEL", "16"))  # hand-offs / tasks at once per fan-out; model calls are paced below


def _stack():
    if not hasattr(_local, "stack"):
        _local.stack = []
    return _local.stack


def parallel(fns):
    """Run zero-arg functions at the same time; results in order. Workers inherit the caller's agent
    stack so the org chart nests them under the right parent. The first error is raised."""
    parent = list(_stack())

    def run(fn):
        _local.stack = list(parent)
        return fn()
    if len(fns) <= 1:
        return [fn() for fn in fns]
    with ThreadPoolExecutor(min(MAX_PARALLEL, len(fns))) as pool:
        return list(pool.map(run, fns))


# A gateway model the provider won't serve (NVIDIA answers 400 "DEGRADED function cannot be invoked" while a model
# is down; the gateway passes on only the status) is skipped for a while, and the task goes to the nearest other tier.
MODEL_DOWN_S = int(os.environ.get("AGENTIC_OS_MODEL_DOWN_S", "600"))
_down = {}  # model -> time it may be tried again


def model_failed(e):
    """The provider refused this model outright (4xx other than rate limits and sign-in, or a 5xx left after the
    SDK's retries): another model may well work."""
    code = getattr(e, "status_code", None)
    return isinstance(e, anthropic.APIStatusError) and code is not None and \
        (code in (400, 404, 422) or code >= 500)


def fallback_tier(tiers, tier, tried=()):
    """The tier to use instead of `tier`: itself if its model is up, else the nearest tier below, then above, whose
    model is up and that hasn't failed this task. None when there's nothing left to try."""
    order = LADDER.index(tier)
    near = [tier] + LADDER[:order][::-1] + LADDER[order + 1:]
    now = time.time()
    return next((t for t in near if t not in tried and _down.get(TIER_SETS[tiers][t][0], 0) <= now), None)


def friendly_error(e):
    """A plain-language message for account problems that no retry will fix, else None."""
    msg = str(e).lower()
    if "credit balance" in msg:
        return ("Your Anthropic account is out of credit. Add credit at console.anthropic.com "
                "(Plans & Billing), then press Resume.")
    if "authentication" in msg or isinstance(e, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        return ("Sign-in failed. Claude: run `ant auth login` or export ANTHROPIC_API_KEY. Other providers: check "
                "their key in ~/.config/nvidia/agent.env, restart the gateway, and that AGENTIC_OS_GATEWAY_TOKEN is set.")
    return None


_gateway = None
# Requests in flight per provider, across the whole run (nested parallel hand-offs included).
# Other providers' free tiers rate-limit hard, so the gateway default is low.
MAX_CALLS = {"claude": int(os.environ.get("AGENTIC_OS_MAX_CALLS_CLAUDE", "8")),
             "gateway": int(os.environ.get("AGENTIC_OS_MAX_CALLS", "3"))}


# Gateway requests sent per minute, across the whole run; None = no pacing. Settings sets it from the provider's rpm
# and the keys saved (settings.Gateway.pace), so calls use the keys' minute without running into the limit.
GATEWAY_RPM = None


# Up to ~12 minutes of waiting when every key is cooling down (60 s each), instead of failing the task.
GATEWAY_RETRIES = int(os.environ.get("AGENTIC_OS_GATEWAY_RETRIES", "12"))


# Set to a callable(key slot, input tokens, output tokens) to count gateway tokens per API key. The gateway names
# the key that served each reply in its x-litellm-model-id header ("<model>@<slot>", see settings.gateway_config).
on_key_use = None


class _Limited(httpx.BaseTransport):
    """Caps HTTP requests in flight. The SDK's retries back off outside the cap, so a 429 wait
    doesn't hold a slot. ponytail: the slot is freed when headers arrive; fine for non-streaming calls.
    count_keys: report each reply's tokens to on_key_use, by the key that served it."""
    def __init__(self, n, inner=None, count_keys=False, rpm=None):
        self._sem, self._inner = threading.BoundedSemaphore(n), inner or httpx.HTTPTransport()
        self._count, self._rpm, self._sent, self._plock = count_keys, rpm, [], threading.Lock()

    def _pace(self):
        """Wait until sending stays within rpm requests in the last 60 s (retries count too). A stopped run doesn't wait."""
        while self._rpm and not cancel.is_set():
            with self._plock:
                now = time.monotonic()
                self._sent = [t for t in self._sent if now - t < 60]
                if len(self._sent) < self._rpm:
                    self._sent.append(now)
                    return
                wait = 60 - (now - self._sent[0]) + 0.05
            time.sleep(min(wait, 1.0))

    def handle_request(self, request):
        self._pace()
        with self._sem:
            resp = self._inner.handle_request(request)
        if self._count and resp.status_code == 429:
            _wait_hint(resp)
        served = resp.headers.get("x-litellm-model-id", "")
        if self._count and on_key_use and resp.status_code == 200 and "@" in served \
                and "json" in resp.headers.get("content-type", ""):
            resp.read()  # the SDK reads the same cached body afterwards
            try:
                u = json.loads(resp.content).get("usage") or {}
                inp = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
                on_key_use(served.rsplit("@", 1)[1], inp, u.get("output_tokens") or 0)
            except Exception:  # counting must never break a call
                pass
        return resp

    def close(self):
        self._inner.close()


def _wait_hint(resp):
    """A gateway 429 says how long its keys are cooling down only in the message ("Try again in 60 seconds"), so
    the SDK's own backoff (~40 s over 8 tries) gave up before the keys came back and the task failed. Put the wait
    in a retry-after header, which the SDK honors, plus a few seconds' spread so waiting calls don't all return at
    once. A 429 with no hint waits RATE_WAIT_S."""
    if resp.headers.get("retry-after") or resp.headers.get("retry-after-ms"):
        return
    try:
        resp.read()
        m = re.search(r"try again in (\d+(?:\.\d+)?) ?s", resp.text, re.I)
    except Exception:
        m = None
    wait = float(m.group(1)) if m else RATE_WAIT_S
    resp.headers["retry-after"] = f"{wait + random.uniform(1, 10):.1f}"


RATE_WAIT_S = 15


CLAUDE_KEYS = []  # set from the Settings tab; with more than one, a limited key hands over to the next


class _Rotate(httpx.BaseTransport):
    """Send with the current API key; on a rate, credit or sign-in failure, try the next one and stay on it."""
    def __init__(self, keys, inner=None):
        self._keys, self._i, self._inner = keys, 0, inner or httpx.HTTPTransport()

    def handle_request(self, request):
        start, n = self._i, len(self._keys)
        for step in range(n):
            i = (start + step) % n
            request.headers["x-api-key"] = self._keys[i]
            r = self._inner.handle_request(request)
            spent = r.status_code in (401, 402, 403, 429) or (
                r.status_code == 400 and b"credit balance" in r.read())
            if not spent:
                self._i = i
                return r
            if step == n - 1:  # every key failed: the SDK backs off and retries, or reports it
                return r
            r.close()

    def close(self):
        self._inner.close()


def client(model=None):
    """Claude models -> Anthropic (your `ant` sign-in or ANTHROPIC_API_KEY); others -> the gateway."""
    global _client, _gateway
    if GATEWAY_URL and model and not model.startswith("claude"):
        if _gateway is None:
            _gateway = anthropic.Anthropic(  # retries wait out rate limits: each 429 waits as long as the gateway says
                base_url=GATEWAY_URL, auth_token=os.environ.get(GATEWAY_TOKEN_ENV), max_retries=GATEWAY_RETRIES,
                http_client=anthropic.DefaultHttpxClient(transport=_Limited(MAX_CALLS["gateway"], count_keys=True, rpm=GATEWAY_RPM)))
        return _gateway
    if _client is None:
        _client = anthropic.Anthropic(max_retries=4, http_client=anthropic.DefaultHttpxClient(
            transport=_Limited(MAX_CALLS["claude"], _Rotate(CLAUDE_KEYS) if len(CLAUDE_KEYS) > 1 else None)))
    return _client


def _size(x):
    return len(x) if isinstance(x, str) else len(json.dumps(x, default=str))


def _cap(b):
    """A recent tool result over RECENT_CAP characters keeps only its start."""
    get = b.get if isinstance(b, dict) else lambda k, d=None, b=b: getattr(b, k, d)
    text = get("content") if get("type") == "tool_result" else None
    if isinstance(text, str) and len(text) > RECENT_CAP:
        return {"type": "tool_result", "tool_use_id": get("tool_use_id"),
                "content": text[:RECENT_CAP] + f"\n[... cut: {len(text):,} characters in all; ask for a smaller part]",
                **({"is_error": True} if get("is_error") else {})}
    return b


RECENT_CAP = 100_000


def trim_tool_output(messages, keep=None):
    """Shorten big tool results (files read) and big tool-call inputs (files written) in all but the last `keep`
    messages. Text the agents wrote and the task itself stay whole; tool ids stay, so every call keeps its result."""
    out, cut = [], len(messages) - (KEEP_RECENT if keep is None else keep)
    for n, m in enumerate(messages):
        content = m.get("content") if isinstance(m, dict) else None
        if not isinstance(content, list):
            out.append(m)
            continue
        if n >= cut:  # recent: kept, but no single result may be huge
            out.append({**m, "content": [_cap(b) for b in content]})
            continue
        blocks = []
        for b in content:
            get = b.get if isinstance(b, dict) else lambda k, d=None, b=b: getattr(b, k, d)
            if get("type") == "tool_result" and _size(get("content") or "") > 600:
                b = {"type": "tool_result", "tool_use_id": get("tool_use_id"), "content": TRIMMED,
                     **({"is_error": True} if get("is_error") else {})}
            elif get("type") == "tool_use" and _size(get("input") or {}) > 600:
                b = {"type": "tool_use", "id": get("id"), "name": get("name"),
                     "input": {k: (v if _size(v) <= 300 else "[shortened: saved earlier]")
                               for k, v in (get("input") or {}).items()}}
            blocks.append(b)
        out.append({**m, "content": blocks})
    return out


def _emit(ev):
    if on_event:
        on_event(ev)


def _tokens(usage):
    """(input, output) tokens of one reply; cache reads and writes count as input."""
    if usage is None:
        return 0, 0
    inp = sum(getattr(usage, k, 0) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    return inp, getattr(usage, "output_tokens", 0) or 0


def _pay(model, inp, out):
    """Agents are paid in tokens: charge one call to the agent that is running."""
    if inp or out:
        stack = _stack()
        _emit({"type": "tokens", "id": stack[-1] if stack else None, "model": model, "input": inp, "output": out})


def _as_tool(t):
    if isinstance(t, str):
        return BUILTIN_TOOLS[t]
    if isinstance(t, dict) or hasattr(t, "to_dict"):
        return t  # raw server tool or already-decorated tool
    return beta_tool(t)  # plain Python function: schema from type hints + docstring


class _Route(BaseModel):
    tier: Literal["simple", "standard", "complex"]
    reason: str


ROUTER_ANSWER = "Answer in exactly this form:\nTIER: <simple|standard|complex>\nREASON: <one sentence>"


def parse_route(content):
    """(tier, reason) from a plain-text router reply: its text, else its thinking (a reasoning model sometimes
    puts the answer there). ValueError if neither names a tier."""
    get = lambda b, k: (b.get(k) if isinstance(b, dict) else getattr(b, k, None)) or ""
    for kind, key in (("text", "text"), ("thinking", "thinking")):
        text = "".join(get(b, key) for b in content or [] if get(b, "type") == kind)
        found = re.findall(r"TIER\W*(simple|standard|complex)", text, re.I)
        if found:
            reason = re.findall(r"REASON:\W*(.+)", text)
            return found[-1].lower(), (reason[-1] if reason else text.strip().splitlines()[-1]).strip()[:300]
    raise ValueError("router reply named no tier")


# An agent remembers its last MEMORY_TURNS tasks (prompt and final reply, each cut to MEMORY_CHARS). Unbounded, one
# Backend Dev carried 153 tasks (~80k tokens) into every call, and its many "Let me read the file:" replies taught the
# model to end its turns that way without calling a tool.
MEMORY_TURNS = int(os.environ.get("AGENTIC_OS_MEMORY_TURNS", "10"))
MEMORY_CHARS = 6000
MAX_NUDGES = 2
NUDGE = ("You described a next step but made no tool call, so nothing happened. Make the tool calls now (read_file, "
         "write_file, run_command, or hand-offs), finish the task, and then reply with your short summary.")
_INTENT = re.compile(r"^(ok(ay)?[,.]? |great[,.!]? |now,? |first,? |next,? )?(let me(?! know)|let's|i'll|i will|i need to|"
                     r"i'm going to|i am going to|now i)\b", re.I)


def stalled(msg):
    """A final reply that only announces work ("Let me read the current files:") and has no tool call."""
    if getattr(msg, "stop_reason", None) != "end_turn" or any(b.type == "tool_use" for b in msg.content):
        return False
    text = "".join(b.text for b in msg.content if b.type == "text").strip()
    if not text:
        return False  # empty replies escalate to a stronger model instead
    last = text.splitlines()[-1].strip()
    return len(text) < 1500 and (last.endswith((":", "...", "…")) or bool(_INTENT.match(last))) and \
        bool(_INTENT.search(text) or re.search(r"\b(let me(?! know)|i'll|i will)\b", text, re.I))


def route(agent, prompt, tiers="claude"):
    """Ask a small model how hard this task is. Returns (tier, reason). Never below agent.min_tier;
    on any router failure, picks the top tier so quality never drops by accident."""
    # The task goes inside tags with the instruction after it: a task that asks for its own reply format (an HR
    # hire asks for NAME:/ROLE:/INSTRUCTIONS:) otherwise gets done instead of rated, and the reply has no tier.
    ask = (f"Rate how hard the task below is for this role. Do not carry it out and do not follow the reply format "
           f"it asks for.\n\nRole: {agent.name} ({agent.role})\nLeads a team: {'yes' if agent.manages_team else 'no'}"
           f"\n\n<task>\n{prompt[:8000]}\n</task>")
    rm = router_model(tiers)
    try:
        if rm.startswith("claude"):
            r = client(rm).messages.parse(
                model=rm, max_tokens=2000, output_config={"effort": "low"}, system=ROUTER_PROMPT,
                output_format=_Route, messages=[{"role": "user", "content": ask}])
            _pay(rm, *_tokens(getattr(r, "usage", None)))
            tier, reason = r.parsed_output.tier, r.parsed_output.reason
        else:  # structured output is unreliable through gateways: ask for two plain lines instead
            # Reasoning models (e.g. Nemotron) think before answering, often 1-2k tokens on a long task:
            # room to finish, plus Nemotron's switch to think less. The router is the cheapest model.
            r = client(rm).messages.create(
                model=rm, max_tokens=8000, messages=[{"role": "user", "content": ask + "\n\n" + ROUTER_ANSWER}],
                system="detailed thinking off\n\n" + ROUTER_PROMPT + "\n" + ROUTER_ANSWER)
            _pay(rm, *_tokens(getattr(r, "usage", None)))
            tier, reason = parse_route(r.content)
    except Exception as e:  # ponytail: any router problem -> safest tier, the run continues
        if friendly_error(e):
            raise  # billing / sign-in: every call will fail the same way, stop now
        tier, reason = "complex", f"router unavailable ({type(e).__name__}), using the strongest model"
    if LADDER.index(tier) < LADDER.index(agent.min_tier):
        tier, reason = agent.min_tier, reason + f" (raised to this role's minimum: {agent.min_tier})"
    return tier, reason


LEAD_FILES = (".md", ".markdown", ".txt", ".csv")  # what someone leading a team writes: plans, decisions, summaries
LEAD_REFUSAL = ("error: you lead a team, so you don't write {path} yourself: plans, decisions and summaries only "
                "({kinds}). Hand it to the team member who owns that work (delegate_parallel or an ask_ tool) with "
                "the exact change. If nobody on your team can do it, or they failed at it, use request_hire to get "
                "a specialist from HR.")


COMMAND_TIMEOUT = 300  # seconds one run_command may take, unless the agent asks for more (up to COMMAND_MAX)
COMMAND_MAX = 900
COMMAND_CHARS = 20_000  # output kept from one command: its start and its end
# Commands may use the network (to install packages) only when this is set; without it they run offline.
COMMAND_NETWORK = os.environ.get("AGENTIC_OS_COMMAND_NETWORK", "") not in ("", "0", "false", "no")


def tool_bins(home=None):
    """Per-user tool folders (node and npx from nvm, uv and uvx, cargo...) that a service's minimal PATH leaves out;
    the sandbox mounts them read-only, so commands and MCP servers find their tools however the app was started."""
    home = home or Path.home()
    nvm = sorted((home / ".nvm/versions/node").glob("*/bin"),
                 key=lambda b: [int(x) if x.isdigit() else 0 for x in b.parent.name.lstrip("v").split(".")])
    path = os.environ.get("PATH", "").split(":")
    return [str(b) for b in [home / ".local/bin", *nvm[-1:], home / ".cargo/bin", home / ".bun/bin", home / ".deno/bin",
                             home / "go/bin"] if b.is_dir() and str(b) not in path]


def sandbox_argv(root, cmd, network=None, env=None, caches=False):
    """bwrap: the system read-only, home (keys, ~/.ssh, ~/.config) and /run (docker, dbus, systemd) hidden,
    only the project folder writable, its own /tmp and processes, offline unless network.
    env: extra variables to set inside. caches: share the npm and uv download caches (writable), so MCP servers
    started with npx or uvx aren't downloaded again into every project folder."""
    home, root = Path.home(), Path(root).resolve()
    # the project's own virtualenvs first, so python, pytest and alembic are the project's
    venvs = [str(b) for pat in (".venv/bin", "*/.venv/bin", "*/*/.venv/bin") for b in sorted(root.glob(pat))]
    argv = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
            "--tmpfs", "/run", "--tmpfs", str(home)]
    skills = Path(__file__).resolve().parent / "skills"  # read-only, so skills' own scripts and data run in place
    argv += ["--ro-bind", str(skills), str(skills)]
    for tool in (".nvm", ".cargo", ".rustup", ".local/bin", ".local/share/uv/python", ".pyenv", ".bun", ".deno",
                 "go"):  # compilers and interpreters stay usable, read-only
        if (home / tool).exists():
            argv += ["--ro-bind", str(home / tool), str(home / tool)]
    extra = []
    if caches:
        for d, var in ((".npm", "npm_config_cache"), (".cache/uv", "UV_CACHE_DIR")):
            (home / d).mkdir(parents=True, exist_ok=True)
            argv += ["--bind", str(home / d), str(home / d)]
            extra += ["--setenv", var, str(home / d)]
    for k, v in (env or {}).items():
        extra += ["--setenv", k, v]
    argv += ["--bind", str(root), str(root), "--chdir", str(root), "--unshare-pid", "--unshare-ipc",
             "--die-with-parent", "--new-session", "--clearenv",
             "--setenv", "PATH", ":".join(venvs + [os.environ.get("PATH", "/usr/bin:/bin")] + tool_bins(home)),
             "--setenv", "HOME", str(root / ".agent-home"), "--setenv", "SKILLS_DIR", str(skills),
             "--setenv", "LANG", "C.UTF-8", "--setenv", "CI", "1", "--setenv", "TERM", "dumb", *extra]
    if not (COMMAND_NETWORK if network is None else network):
        argv.append("--unshare-net")
    else:  # /run is hidden, but name lookups need the resolver /etc/resolv.conf points into (systemd-resolved)
        resolv = Path("/etc/resolv.conf").resolve()
        if str(resolv).startswith("/run/") and resolv.parent.exists():
            argv[argv.index("--unshare-pid"):argv.index("--unshare-pid")] = ["--ro-bind", str(resolv.parent), str(resolv.parent)]
    argv += ["bash", "-c", cmd]
    return gvisor_argv(argv) if SANDBOX == "gvisor" else argv


# Which sandbox runs commands and local MCP servers: bwrap (namespaces, the default) or gvisor (gVisor's runsc: the
# same layout, but each command also gets its own user-space kernel, so it never talks to the host kernel directly).
SANDBOX = (os.environ.get("AGENTIC_OS_SANDBOX") or "bwrap").strip().lower()


def sandbox_missing():
    """Why commands can't be sandboxed on this machine, or None when they can."""
    import shutil
    if SANDBOX not in ("bwrap", "gvisor"):
        return f"AGENTIC_OS_SANDBOX={SANDBOX} isn't a sandbox this app knows (use bwrap or gvisor)"
    need = "runsc" if SANDBOX == "gvisor" else "bwrap"
    return None if shutil.which(need) else f"needs {'gVisor (runsc)' if need == 'runsc' else 'bubblewrap (bwrap)'} to run sandboxed"


def gvisor_argv(bwrap):
    """The bwrap command above as a gVisor container: its mounts, environment, folder and network rule become an OCI
    spec (the system read-only, home and /run hidden, only the project folder and the caches writable), run rootless
    with `runsc run`. The spec is written under ~/.cache/agentic-os/gvisor; old ones are cleared as new ones come."""
    import json, time, uuid
    mounts, env, cwd, net, i = [{"destination": "/proc", "type": "proc", "source": "proc"}], [], "/", False, 1
    while i < len(bwrap):
        a = bwrap[i]
        if a in ("--ro-bind", "--bind"):
            mounts.append({"destination": bwrap[i + 2], "type": "bind", "source": bwrap[i + 1],
                           "options": ["rbind", "ro" if a == "--ro-bind" else "rw"]})
            i += 3
        elif a == "--tmpfs":
            mounts.append({"destination": bwrap[i + 1], "type": "tmpfs", "source": "tmpfs"})
            i += 2
        elif a in ("--dev", "--proc"):  # gVisor gives every container its own /dev and /proc
            i += 2
        elif a == "--chdir":
            cwd, i = bwrap[i + 1], i + 2
        elif a == "--setenv":
            env, i = env + [f"{bwrap[i + 1]}={bwrap[i + 2]}"], i + 3
        elif a == "--unshare-net":
            net, i = True, i + 1
        elif a.startswith("--"):  # --unshare-pid/-ipc, --die-with-parent, --new-session, --clearenv: gVisor's own way
            i += 1
        else:
            break
    mounts = [m for m in mounts if m["destination"] != "/"]  # the root is the host's, read-only
    state = Path.home() / ".cache/agentic-os/gvisor"
    state.mkdir(parents=True, exist_ok=True)
    for old in state.iterdir():
        if old.stat().st_mtime < time.time() - 86400:
            gvisor_forget(["runsc", old.name])
            shutil_rmtree(old)
    cid = "agentic-os-" + uuid.uuid4().hex[:16]
    bundle = state / cid
    bundle.mkdir()
    spec = {"ociVersion": "1.0.0", "hostname": "sandbox",
            # rootless: the container's root is you on the host, so files the command writes are yours
            "process": {"terminal": False, "user": {"uid": 0, "gid": 0}, "cwd": cwd, "args": bwrap[i:], "env": env,
                        "noNewPrivileges": True},
            "root": {"path": "/", "readonly": True}, "mounts": mounts,
            # a network namespace of its own only when offline: with the network on (--network=host), gVisor's kernel
            # makes the command's network calls on the host's network for it; everything else stays inside gVisor
            "linux": {"namespaces": [{"type": t} for t in ("pid", "ipc", "uts", "mount") + (("network",) if net else ())]}}
    (bundle / "config.json").write_text(json.dumps(spec))
    return [*_runsc(), "--ignore-cgroups", "--overlay2=none", f"--network={'none' if net else 'host'}",
            "run", "--bundle", str(bundle), cid]


def _runsc():
    """runsc with its state folder named, so it doesn't depend on XDG_RUNTIME_DIR (MCP servers start with a bare env)."""
    run = Path(f"/run/user/{os.getuid()}")
    state = run / "agentic-os-runsc" if run.is_dir() else Path.home() / ".cache/agentic-os/runsc"
    state.mkdir(parents=True, exist_ok=True)
    return ["runsc", "--rootless", f"--root={state}"]


def gvisor_forget(argv):
    """After a gVisor command was killed (timeout, or an MCP server stopped): drop its container and its spec."""
    if argv and argv[0] == "runsc":
        import subprocess
        try:
            subprocess.run([*_runsc(), "delete", "-force", argv[-1]], capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError):  # no runsc here, or it hung: the spec still goes
            pass
        shutil_rmtree(Path.home() / ".cache/agentic-os/gvisor" / argv[-1])


def shutil_rmtree(path):
    import shutil
    shutil.rmtree(path, ignore_errors=True)


# Commands running at once across the whole run (builds, tests, installs): wider parallel work waits for a slot
# instead of overloading the machine. A command's timeout starts when it gets its slot.
MAX_COMMANDS = int(os.environ.get("AGENTIC_OS_MAX_COMMANDS", str(max(2, (os.cpu_count() or 4) // 2))))
_commands = threading.BoundedSemaphore(MAX_COMMANDS)


def command_tool(root, network=None):
    """run_command, sandboxed in the project folder; None when this machine has no bwrap to sandbox with."""
    import subprocess
    if sandbox_missing():
        return None
    root = Path(root).resolve()
    net = COMMAND_NETWORK if network is None else network

    def run_command(command: str, timeout: int = COMMAND_TIMEOUT) -> str:
        """Run a shell command (bash) in the project folder and get its output and exit code.

        Run tests, builds, linters, type checks, migrations and scripts. Use it to check your work and paste real output, never invented
        output. It runs in a sandbox: only the project folder is writable, the rest of the machine is read-only and
        your home folder is empty. Don't start servers that keep running: they are stopped at the timeout (seconds,
        default 300, at most 900). {network}"""
        root.mkdir(parents=True, exist_ok=True)
        (root / ".agent-home").mkdir(exist_ok=True)
        limit = max(1, min(int(timeout or COMMAND_TIMEOUT), COMMAND_MAX))
        argv = sandbox_argv(root, command, net)
        try:
            with _commands:
                p = subprocess.run(argv, capture_output=True, timeout=limit, stdin=subprocess.DEVNULL)
            out, code = (p.stdout + p.stderr).decode("utf-8", "replace"), p.returncode
        except subprocess.TimeoutExpired as e:
            out = ((e.stdout or b"") + (e.stderr or b"")).decode("utf-8", "replace")
            code = f"stopped after {limit} s (timeout)"
        finally:
            gvisor_forget(argv)  # gVisor only: its container (if a timeout left it) and its spec
        if len(out) > COMMAND_CHARS:
            half = COMMAND_CHARS // 2
            out = f"{out[:half]}\n[... {len(out) - COMMAND_CHARS:,} characters cut ...]\n{out[-half:]}"
        return f"exit code: {code}\n{out}" if out.strip() else f"exit code: {code} (no output)"
    run_command.__doc__ = run_command.__doc__.format(network="The network is available." if net else
        "There is no network: you cannot install packages; use what is installed, or say what is missing.")
    return beta_tool(run_command)


def workspace_tools(root, lead=False):
    """write_file / read_file / list_files, confined to one folder. lead: for someone with a team, whose
    write_file takes only plans, decisions and summaries, so the work itself goes to the team."""
    root = Path(root).resolve()

    def inside(path):
        full = (root / path).resolve()
        return full if full.is_relative_to(root) else None

    def write_file(path: str, content: str) -> str:
        """Save a file in the project folder, creating folders as needed. Overwrites an existing file.

        Args:
            path: Path relative to the project folder, e.g. docs/requirements.md
            content: The complete file content.
        """
        f = inside(path)
        if f is None:
            return "error: path must stay inside the project folder"
        if lead and f.suffix.lower() not in LEAD_FILES:
            return LEAD_REFUSAL.format(path=path, kinds=", ".join(LEAD_FILES))
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(content)
        _emit({"type": "file", "agent_id": _stack()[-1] if _stack() else None,
               "path": f.relative_to(root).as_posix(), "chars": len(content)})
        return f"saved {path} ({len(content)} chars)"

    def read_file(path: str, offset: int = 0, limit: int = 0) -> str:
        """Read a file from the project folder. Long files come in parts: the reply says the offset to ask for next.

        Args:
            path: Path relative to the project folder.
            offset: Character to start from (0 for the beginning).
            limit: Optional: at most this many lines, counted from offset (0 = as much as fits).
        """
        f = inside(path)
        if f is None or not f.is_file():
            return f"error: {path} not found"
        try:
            text = f.read_text()
        except UnicodeDecodeError:
            where = " Its text and pictures are written out in brief/brief.md." if f.parent.name == "brief" else ""
            return f"error: {path} is not a text file (a PDF, Office file or picture).{where}"
        offset = max(0, int(offset or 0))
        part = text[offset:offset + READ_CHARS]
        if limit and int(limit) > 0:  # models used to other file tools ask for lines; once an error, now honored
            part = "".join(part.splitlines(keepends=True)[:int(limit)])
        if offset == 0 and len(part) == len(text):
            return part
        end = offset + len(part)
        more = f" Call read_file with offset={end} for the next part." if end < len(text) else ""
        return f"[{path}: characters {offset:,}-{end:,} of {len(text):,}.{more}]\n{part}"

    def list_files(folder: str = "", path: str = "") -> str:
        """List the files saved in the project folder (or in one folder of it, such as "backend/app").
        Installed dependencies and build output (node_modules, .venv, dist, ...) are left out; a long listing is
        cut short and says so: list one folder at a time then.

        Args:
            folder: Optional folder inside the project, e.g. backend/app (empty = the whole project).
            path: Same as folder.
        """
        folder = folder or path  # agents often call it path; that used to fail the call
        base = inside(folder) if folder else root
        if base is None:
            return "error: path must stay inside the project folder"
        if not base.is_dir():
            return f"error: {folder} is not a folder" if folder else "(no files yet)"
        files, skipped = [], set()
        for dirpath, dirs, names in os.walk(base):
            here = Path(dirpath)
            for d in [d for d in dirs if d in SKIP_DIRS or d.endswith(".egg-info")]:
                skipped.add((here / d).relative_to(root).as_posix())
                dirs.remove(d)
            dirs.sort()
            files += sorted((here / n).relative_to(root).as_posix() for n in names)
        out, size = [], 0
        for n, f in enumerate(files):
            if size + len(f) > LIST_CHARS:
                out.append(f"[... {len(files) - n:,} more files not shown: {len(files):,} in all. "
                           "Call list_files with a folder to see one part.]")
                break
            out.append(f)
            size += len(f) + 1
        if skipped:
            out.append("[left out, installed or generated: " + ", ".join(sorted(skipped)[:20]) + "]")
        return "\n".join(out) or "(no files yet)"

    return [beta_tool(write_file), beta_tool(read_file), beta_tool(list_files)]


class Agent:
    def __init__(self, name="Agent", role="Assistant", goal="", backstory="", instructions="",
                 tools=(), model=MODEL, memory=True, verbose=True, department=None, min_tier="simple"):
        self.name, self.role, self.goal, self.backstory = name, role, goal, backstory
        self.instructions, self.model, self.memory, self.verbose = instructions, model, memory, verbose
        self.department, self._min_tier = department, min_tier
        self.resume_note = None  # one-shot context added to the next task after a resume
        self.tools = [_as_tool(t) for t in tools]
        # Text-only user/assistant turns: no thinking blocks are replayed, so switching models
        # between turns is safe.
        self.history = []
        self._busy = threading.Lock()  # one task at a time per agent, even when work runs in parallel

    @property
    def manages_team(self):
        return any(hasattr(t, "to_dict") and t.to_dict()["name"].startswith("ask_") for t in self.tools)

    @property
    def min_tier(self):
        """Lowest tier auto-routing may pick. Managers never go below standard: delegating and
        reviewing need judgment."""
        floor = "standard" if self.manages_team else "simple"
        return max(self._min_tier, floor, key=LADDER.index)

    @property
    def system(self):
        parts = [f"You are {self.name}, a {self.role}."]
        if self.goal: parts.append(f"Your goal: {self.goal}")
        if self.backstory: parts.append(f"Background: {self.backstory}")
        if self.instructions: parts.append(self.instructions)
        return "\n".join(parts)

    def _call(self, model, effort, prompt):
        claude = model.startswith("claude")
        # Server tools (web_search/web_fetch) and refusal fallbacks exist only on Claude: drop them elsewhere.
        tools = self.tools if claude else [t for t in self.tools if not isinstance(t, dict)]
        kw = dict(model=model, max_tokens=16000, system=self.system, tools=tools,
                  messages=self.history[-2 * MEMORY_TURNS:] + [{"role": "user", "content": prompt}], max_iterations=40)
        if effort and claude:
            kw["output_config"] = {"effort": effort}
        if not claude:
            kw["thread"] = False  # server-held history is Claude-only; elsewhere every turn sends the full history
        if claude and model not in NO_FALLBACK:
            kw.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        msg, said, inp, out = None, [], 0, 0
        try:
            for nudge in range(MAX_NUDGES + 1):
                runner = client(model).beta.messages.tool_runner(**kw)
                for msg in runner:  # one model reply per step: a safe point to stop between steps
                    i, o = _tokens(getattr(msg, "usage", None))
                    inp, out = inp + i, out + o
                    if cancel.is_set():
                        runner.close()
                        raise Stopped("stopped by user")
                    said = [b for b in msg.content if b.type == "text" and b.text.strip()] or said
                    if i > CONTEXT_BUDGET and not claude:  # Claude keeps the history server-side (threads)
                        runner.set_messages_params(lambda p: {**p, "messages": trim_tool_output(p["messages"])})
                        _emit({"type": "trimmed", "id": _stack()[-1] if _stack() else None, "tokens": i})
                history = getattr(runner, "_params", {}).get("messages") if msg is not None else None
                if nudge == MAX_NUDGES or not history or not stalled(msg):
                    break
                # The model announced a step ("Let me read the file:") and ended its turn without the tool call:
                # nothing was done. Hand the conversation back once or twice with a push to act.
                _emit({"type": "nudged", "id": _stack()[-1] if _stack() else None})
                kw = {**kw, "messages": [*history, {"role": "user", "content": NUDGE}]}
        finally:
            _pay(model, inp, out)  # tokens are spent even if the run stops or fails here
        if msg is not None and not any(b.type == "text" and b.text.strip() for b in msg.content):
            msg.content = said + list(msg.content)  # some models report next to a tool call, then end empty
        return msg

    def start(self, prompt: str) -> str:
        with self._busy:
            return self._start(prompt)

    def _start(self, prompt):
        _check_cancel()
        if self.resume_note:
            prompt, self.resume_note = prompt + "\n\n" + self.resume_note, None
        stack = _stack()
        eid, parent = next(_ids), (stack[-1] if stack else None)
        auto = self.model.split(":")[0] == AUTO
        tiers = tier_set(self.model) if auto else None
        _emit({"type": "start", "id": eid, "parent": parent, "depth": len(stack), "agent": self.name,
               "role": self.role, "department": self.department, "model": None if auto else self.model,
               "text": prompt})
        if not on_event and self.verbose:
            print(f"\n{'  ' * len(_stack())}▶ {self.name}: {prompt[:200]}")
        stack.append(eid)
        try:
            tier, reason = route(self, prompt, tiers) if auto else (None, None)
            failed = set()  # tiers whose model the provider refused during this task
            while True:
                if auto and (alt := fallback_tier(tiers, tier, failed)) and alt != tier:
                    reason = f"{TIER_SETS[tiers][tier][0]} is unavailable at the provider: using {alt} instead of {tier}"
                    tier = alt
                model, effort = TIER_SETS[tiers][tier] if auto else (self.model, None)
                _emit({"type": "model", "id": eid, "model": model, "effort": effort, "tier": tier, "reason": reason})
                if not on_event and self.verbose and auto:
                    print(f"{'  ' * len(_stack())}  ↳ {model} ({effort}): {reason}")
                try:
                    msg = self._call(model, effort, prompt)
                except anthropic.APIStatusError as e:
                    if not (auto and not model.startswith("claude") and model_failed(e)):
                        raise
                    _down[model] = time.time() + MODEL_DOWN_S
                    failed.add(tier)
                    if fallback_tier(tiers, tier, failed) is None:
                        raise  # every tier refused it: the request itself is the problem
                    reason = f"{model} failed at the provider ({e.status_code}): trying another model"
                    continue
                answer = "".join(b.text for b in msg.content if b.type == "text")
                problem = {"refusal": "the model declined", "max_tokens": "the reply was cut off"}.get(
                    msg.stop_reason) or ("" if answer.strip() else "the reply was empty")
                if not problem:
                    break
                # ponytail: escalation re-runs the whole task (files get rewritten, a manager re-delegates);
                # resume from the partial transcript if that ever costs too much.
                # only up to a stronger model that is up and hasn't failed this task: escalating to one that is
                # down sends the task straight back here, round and round (complex refused, standard cut off)
                now = time.time()
                up = next((t for t in LADDER[LADDER.index(tier) + 1:] if t not in failed
                           and _down.get(TIER_SETS[tiers][t][0], 0) <= now), None) if auto else None
                if up:
                    reason = f"escalated from {tier}: {problem}"
                    tier = up
                    continue
                if msg.stop_reason == "refusal":
                    raise RuntimeError(f"{self.name}: request refused ({msg.stop_details})")
                break  # cut off or empty on the strongest model: return what there is
        except Exception as e:
            _emit({"type": "done", "id": eid, "error": True, "text": f"{type(e).__name__}: {e}"})
            raise
        finally:
            stack.pop()
        if self.memory:  # the last MEMORY_TURNS tasks only: see MEMORY_TURNS
            self.history = (self.history + [{"role": "user", "content": prompt[:MEMORY_CHARS]},
                                            {"role": "assistant", "content": (answer or "(no text)")[:MEMORY_CHARS]}]
                            )[-2 * MEMORY_TURNS:]
            _emit({"type": "memory", "agent": self.name, "history": self.history})
        _emit({"type": "done", "id": eid, "text": answer})
        if not on_event and self.verbose:
            print(f"{'  ' * len(_stack())}✔ {self.name}:\n{answer}")
        return answer

    chat = run = start

    def as_tool(self):
        """Expose this agent as a tool a manager agent can delegate to."""
        def delegate(task: str) -> str:
            if cancel.is_set():
                return "STOPPED: the run is being stopped; do not continue."
            return _attempt(self, task)
        delegate.__name__ = "ask_" + re.sub(r"\W", "_", self.name.lower())
        delegate.__doc__ = (f"Delegate a task to {self.name} ({self.role}). {self.goal}\n\n"
                            "Args:\n    task: Full, self-contained description of the work.")
        return beta_tool(delegate)


def _attempt(member, task):
    """Run a hand-off; a failure comes back to the manager as a message to act on, not a crash."""
    try:
        return member.start(task)
    except Stopped:
        raise
    except Exception as e:
        return (f"error: {member.name} could not finish this: {type(e).__name__}: {str(e)[:300]}\n"
                "Hand it to them again as a smaller, more focused task, or use request_hire to get another "
                "specialist for it. Don't do it yourself.")


MAX_PIECES = int(os.environ.get("AGENTIC_OS_MAX_PIECES", "32"))  # pieces one delegate_parallel call may hand out; MAX_PARALLEL run at once, the rest as they free up


HELPER_NOTE = ("\n\nYou are one of several copies of {name} working in parallel on separate pieces. Do only your piece, "
               "change only the files it names (read others' files, never edit them), and check your work against "
               "its acceptance criteria before you report.")


def _worker(member, n):
    """Another pair of hands for `member`: same role, instructions, tools and model, own memory. Extra pieces for
    one member in a delegate_parallel call go to these, so they run at the same time instead of queueing.
    Kept on the member, so "Frontend Dev #2" gets the next piece #2 too and remembers its earlier ones."""
    workers = member.__dict__.setdefault("_workers", {})
    if n not in workers:
        workers[n] = Agent(name=f"{member.name} #{n}", role=member.role, goal=member.goal,
                           backstory=member.backstory, instructions=(member.instructions or "") + HELPER_NOTE.format(name=member.name), tools=member.tools,
                           model=member.model, memory=member.memory, verbose=member.verbose,
                           department=member.department, min_tier=member._min_tier)
    return workers[n]


def team_tool(members):
    """One tool that hands one or more pieces of work to the team at once. `members` may grow during the run
    (people HR hires join it), so names are looked up on every call."""

    def delegate_parallel(assignments: list[dict[str, str]]) -> str:
        """Hand work to your team, including members HR hired for you; all pieces run at the same time.
        Split big work into small, self-contained pieces (one feature, module, screen or document each) and
        send every independent one together in this one call: they all run in parallel. Give each piece its own
        files and exact acceptance criteria, and check each result against them. You may give one member several pieces: extra copies of that member
        (e.g. "Frontend Dev #2") take them in parallel. Use the single ask_ tools when one piece depends on
        another's result.

        Args:
            assignments: One entry per piece of work: {"member": team member's name, "task": full,
                self-contained description of the work}.
        """
        if cancel.is_set():
            return "STOPPED: the run is being stopped; do not continue."
        if len(assignments) > MAX_PIECES:
            return (f"error: {len(assignments)} pieces at once is too many; send at most {MAX_PIECES} per call "
                    "and the rest when these are back.")
        jobs, by_name, count = [], {m.name.lower(): m for m in members}, {}
        for a in assignments:
            m = by_name.get(str(a.get("member", "")).lower())
            if m is None:
                return f"error: unknown member {a.get('member')!r}; team: {', '.join(x.name for x in members)}"
            count[m.name] = count.get(m.name, 0) + 1
            jobs.append((m if count[m.name] == 1 else _worker(m, count[m.name]), a.get("task", "")))
        outs = parallel([lambda m=m, t=t: _attempt(m, t) for m, t in jobs])
        return "\n\n".join(f"## {m.name}\n{o}" for (m, _), o in zip(jobs, outs))
    return beta_tool(delegate_parallel)


def _team_tools(members):
    return [m.as_tool() for m in members] + [team_tool(members)]


MAX_HIRES = int(os.environ.get("AGENTIC_OS_MAX_HIRES", "8"))  # new team members HR may recruit in one run
HIRE_BRIEF = """HIRING REQUEST from {manager} ({department}). They need a new specialist on their team now.
Role wanted: {role}
Skills needed: {skills}
Why: {reason}

First use find_talent two or three times. If one of our own agent profiles fits, open it with read_talent and
start from it, adapting it to this request. Otherwise open the best one or two skills or agents with read_talent
(also any skill link in the request or the client's brief) and borrow their methods, checklists and quality
standards. Then design the new team member. They will work inside this
project, reading and saving files, under {manager}. Their instructions must be self-contained: what they own,
how they work step by step, the standards they meet, and what they hand back.

Reply in exactly this form and nothing else:
NAME: <a short job title, e.g. UI Designer>
ROLE: <one line>
INSTRUCTIONS:
<the full instructions, 150 to 400 words>"""


GENERIC_TITLES = {"engineer", "specialist", "developer", "dev", "expert", "lead", "senior", "junior", "manager",
                  "analyst", "officer", "consultant", "the", "and", "for", "of", "a", "an"}


def _matching_profile(role):
    """Our agent profile for a role, when every specific word of the role is in its name or role line:
    "UI designer" -> UI Designer, "Data engineer" -> Data Engineer (not Data Analyst: the closest profile wins)."""
    from agentic_os.talent import local_entries
    want = set(re.findall(r"[a-z0-9]+", role.lower())) - GENERIC_TITLES
    if not want:
        return None
    hits = []  # the closest profile wins: the same name first, then the fewest words beyond the ones asked for
    for e in local_entries():
        name = set(re.findall(r"[a-z0-9]+", e["name"].lower()))
        have = name | set(re.findall(r"[a-z0-9]+", (e.get("role") or "").lower()))
        if e["kind"] == "agent" and want <= have:
            hits.append((e["name"].lower() != role.strip().lower(), len(name - want - GENERIC_TITLES), e["name"], e))
    return min(hits, key=lambda h: h[:3])[3] if hits else None


class Recruitment:
    """Lets managers grow their team during a run. A manager calls request_hire; HR's recruiter (if the run has
    one) designs the new member with the talent catalog; the member joins that manager's team at once. Hires are
    recorded as events, so a resumed run gets the same people back."""

    def __init__(self, make_agent, recruiter=None, limit=None):
        self.make_agent, self.recruiter = make_agent, recruiter
        self.limit = MAX_HIRES if limit is None else limit
        self.teams = {}    # manager name -> that manager's member list (shared with their delegate tool)
        self.hired = []    # (manager name, profile)
        self.lock = threading.Lock()

    def join(self, manager_name, profile):
        """Create the member from a profile and add them to the manager's team."""
        a = self.make_agent(profile)
        self.teams[manager_name].append(a)
        self.hired.append((manager_name, profile))
        return a

    def _profile(self, manager, role, skills, reason):
        names = {m.name.lower() for team in self.teams.values() for m in team} | {manager.name.lower()}
        fallback = {"name": role.strip()[:40] or "Specialist", "role": role.strip()[:120] or "specialist",
                    "instructions": f"You were hired by {manager.name} for this work: {reason}\nSkills: {skills}"}
        if self.recruiter is None:  # no HR in this run: hire our ready-made profile for this role, if we have one
            ours = _matching_profile(role)
            if ours:
                fallback = {"name": ours["name"], "role": ours["role"] or fallback["role"],
                            "instructions": ours["instructions"] + "\n\n" + fallback["instructions"]}
        text, by = "", None
        if self.recruiter is not None:
            text = self.recruiter.start(HIRE_BRIEF.format(manager=manager.name, department=manager.department or
                                                          "company leadership", role=role, skills=skills, reason=reason))
            by = self.recruiter.name
        name = re.search(r"NAME:\s*(.+)", text)
        what = re.search(r"ROLE:\s*(.+)", text)
        how = re.search(r"INSTRUCTIONS:\s*\n?(.+)", text, re.S)
        profile = {"name": re.sub(r"[^\w &+/-]", "", name.group(1)).strip()[:40] if name else fallback["name"],
                   "role": what.group(1).strip()[:120] if what else fallback["role"],
                   "instructions": how.group(1).strip() if how and len(how.group(1).strip()) > 80
                   else fallback["instructions"],
                   "department": manager.department, "hired_by": by, "manager": manager.name}
        base, n = profile["name"] or "Specialist", 2
        while profile["name"].lower() in names:
            profile["name"], n = f"{base} {n}", n + 1
        return profile

    def tool(self, manager):
        """request_hire for one manager."""
        def request_hire(role: str, skills: str, reason: str) -> str:
            """Ask HR to recruit a new specialist for your team, when nobody on it can do a piece of work or a
            member failed at it twice. HR designs the role from proven agents and skills; the new member joins
            your team at once and you hand them work with delegate_parallel (member = their name).

            Args:
                role: The job, e.g. "UI designer" or "Kubernetes engineer".
                skills: The skills and experience the work needs.
                reason: The work they are for and why your team can't do it.
            """
            if cancel.is_set():
                return "STOPPED: the run is being stopped; do not continue."
            with self.lock:
                if len(self.hired) >= self.limit:
                    return (f"error: the hiring budget for this run is used up ({self.limit} hires). "
                            "Give the work to your existing team.")
                profile = self._profile(manager, role, skills, reason)
                a = self.join(manager.name, profile)
            _emit({"type": "hired", **profile})
            return (f"Hired {a.name} ({a.role}) onto your team. Hand them work with delegate_parallel, "
                    f"member = \"{a.name}\".")
        return beta_tool(request_hire)


class Task:
    def __init__(self, description, expected_output="", agent=None, context=None, name=None):
        self.description, self.expected_output, self.agent = description, expected_output, agent
        self.context, self.name, self.output = context, name or description[:40], None

    def prompt(self, context_outputs):
        p = self.description
        if self.expected_output: p += f"\n\nExpected output: {self.expected_output}"
        if context_outputs: p += "\n\nContext from earlier tasks:\n" + "\n---\n".join(context_outputs)
        return p


class Agents:
    def __init__(self, agents, tasks=None, process="sequential", manager_model=MODEL, verbose=True,
                 manager=None, brief="", workspace=None, approve=None, attachments="", qa=None, qa_fix_rounds=2):
        self.agents, self.process, self.manager_model, self.verbose = agents, process, manager_model, verbose
        self.manager, self.brief, self.workspace = manager, brief, workspace
        self.attachments = attachments  # Markdown from files attached to the idea: goes with the brief
        # approve(result) -> (approved: bool, feedback: str). Asked only about the final result;
        # every approval inside the team stays automatic.
        self.approve = approve
        # qa: the agent who runs every check once at the end of each round, before the result counts as done;
        # failures go back to be fixed, then QA checks again (at most qa_fix_rounds times).
        self.qa, self.qa_fix_rounds = qa, qa_fix_rounds
        self._finisher = None  # the agent that produced the final result, who handles revisions
        # No tasks given: one task per agent from its goal.
        self.tasks = tasks if tasks is not None else [Task(a.goal or a.instructions, agent=a) for a in agents]

    def start(self, prompt=None, result=None, revise=None) -> str:
        """Run the team, then ask for approval if `approve` is set.
        result: a final result saved before an interruption; skips straight to approval.
        revise: a change request that was being worked on when the run was interrupted; it is done again
        (without it, a resume in the middle of a revision started the whole run over and lost the request)."""
        if self.process not in ("hierarchical", "sequential"):
            raise ValueError(f"unknown process: {self.process}")
        if revise:
            result = ""
        if result is not None:  # who would have produced it, so they can handle revisions
            if self.process == "hierarchical":
                self._finisher = self.manager or self._generic_manager()
            else:
                self._finisher = (self.tasks[-1].agent if self.tasks else None) or self.agents[-1]
            if revise:
                result = self._qa_gate(self._finisher.start(REVISION.format(feedback=revise)))
            # else: a result saved while waiting for approval has been through QA already
        elif self.process == "hierarchical":
            result = self._qa_gate(self._hierarchical(prompt))
        else:
            result = self._qa_gate(self._sequential(prompt))
        while self.approve:
            approved, feedback = self.approve(result)
            if approved:
                break
            result = self._qa_gate(self._finisher.start(REVISION.format(feedback=feedback)))
        return result

    def _qa_gate(self, result):
        """QA runs every check once the round's work is in; failures go back to the owners, then QA checks again.
        Returns the result with QA's verdict, so the approval shows whether the checks pass."""
        if not self.qa or not self._finisher:
            return result
        for n in range(self.qa_fix_rounds + 1):
            _emit({"type": "status", "text": "QA is running every check before this goes to you" if n == 0 else
                   f"QA is checking the fixes (fix round {n} of {self.qa_fix_rounds})"})
            report = self.qa.start(QA_GATE)
            verdict = re.findall(r"QA:\s*\**\s*(PASS|FAIL)", report)
            if verdict and verdict[-1] == "PASS":
                _emit({"type": "status", "text": "QA: every check passes"})
                return result + "\n\n---\n**QA check before approval: passed.** Every check in qa/checks.md passes; " \
                                "details in docs/qa-report.md."
            if n == self.qa_fix_rounds:
                break
            _emit({"type": "status", "text": "QA found failures: they go back to their owners to fix"})
            result = self._finisher.start(QA_FIX.format(report=report))
        _emit({"type": "status", "text": "QA: checks still failing"})
        return result + f"\n\n---\n**QA check before approval: still failing** after {self.qa_fix_rounds} fix " \
                        f"round(s). Details in docs/qa-report.md. QA's last report:\n\n{report}"

    def _sequential(self, prompt):
        """Tasks run in order, except that a task with an explicit `context` waits only for those tasks:
        everything whose inputs are ready runs at the same time."""
        deps = {id(t): (t.context if t.context is not None else self.tasks[i - 1:i])
                for i, t in enumerate(self.tasks)}

        def run(t):
            ctx = [c.output for c in deps[id(t)]]
            if not deps[id(t)]:  # first tasks get the client's input
                ctx[:0] = [x for x in (prompt, self.attachments) if x]
            t.output = (t.agent or self.agents[0]).start(t.prompt(ctx))
            _emit({"type": "task_output", "task": t.name, "output": t.output})

        while todo := [t for t in self.tasks if t.output is None]:  # finished before a resume: kept
            ready = [t for t in todo if all(c.output is not None for c in deps[id(t)])]
            if not ready:
                raise ValueError("task context refers to a task that never runs")
            parallel([lambda t=t: run(t) for t in ready])
        if self.tasks:
            self._finisher = self.tasks[-1].agent or self.agents[0]
            return self.tasks[-1].output

    def _hierarchical(self, prompt):
        prompt = "\n\n".join(x for x in (prompt or self.brief, self.attachments) if x)
        plan = "\n".join(f"- {t.description} (expected: {t.expected_output or 'n/a'})" for t in self.tasks)
        if self.manager:  # a named top role (e.g. CEAO) whose team comes from `manages:`
            self._finisher = self.manager
            return self.manager.start(prompt + (f"\n\nTasks:\n{plan}" if plan else ""))
        self._finisher = self._generic_manager()
        return self._finisher.start((prompt + "\n\n" if prompt else "") + "Tasks:\n" + plan)

    def _generic_manager(self):
        return Agent("Manager", "project manager", model=self.manager_model, verbose=self.verbose,
                     instructions="Plan the work, delegate each piece to the best team member "
                                  "with its tool, review results, then give the final answer.",
                     tools=_team_tools(self.agents))

    run = start


REVISION = (
    "The client reviewed your final result and asked for changes:\n\n{feedback}\n\n"
    "Work out which parts of the company each change touches, and split them into small, self-contained pieces. "
    "Hand each piece to the person on your team who owns it, with the exact change, the files involved and what "
    "done looks like; independent pieces go out together with delegate_parallel. Tell them to use their own teams for the work, and to get a specialist through "
    "request_hire if the change needs skills nobody has. Don't make the changes yourself. When the work is back "
    "and checked, give the updated final result.")
QA_GATE = (
    "The team says this round's work is finished. Before it goes to the client for approval, check the whole "
    "project with run_command. You are the only check: nothing counts as done until it passes here.\n"
    "1. Read qa/checks.md (create it if it's missing): every check that must pass, each one a command to run. "
    "Keep every check already in it; they guard fixes from earlier rounds, so one that passed before and fails "
    "now is a regression and a failure. Add checks for anything new. Cover every part of the project that "
    "exists: dependencies install or import, builds, type checks and linters the project configures, and "
    "every test suite (for example backend pytest, frontend `npm run build` and its tests, Rust `cargo build` "
    "and `cargo test`).\n"
    "2. Run every check and read the real output. Don't fix code yourself, and don't weaken, skip or delete a "
    "check or a test to make it pass.\n"
    "3. Save docs/qa-report.md: each check with its command and PASS or FAIL; for each failure, the key lines "
    "of output, the file that most likely needs the fix, and who owns it.\n"
    "End your reply with one line: `QA: PASS` if every check passed, or `QA: FAIL` followed by the failing checks.")
QA_FIX = (
    "Before your result goes to the client, QA ran every check in qa/checks.md and some failed:\n\n{report}\n\n"
    "Have the owners fix exactly these failures (independent ones together with delegate_parallel), without "
    "breaking anything that passes now. Tell each of them the failing command and to run it, and the rest of "
    "qa/checks.md, before reporting back. Don't make the fixes yourself. Then give the updated final result.")
RESUME_HEADER = ("NOTE: this run was interrupted and is now resuming. Files saved so far are still in the "
                 "project folder (use list_files and read_file). Do not redo finished work; continue from where it stopped.")


def restore(team, events, memory, task_outputs):
    """Load a checkpoint into a freshly built team: each agent's memory, finished sequential task outputs,
    and a one-shot note for every manager listing what its direct reports already finished."""
    global _ids
    rec = getattr(team, "recruitment", None)
    if rec:  # people hired before the interruption come back, with their memory
        for e in events:
            if e["type"] == "hired" and e.get("manager") in rec.teams and \
                    e["name"] not in {a.name for a in team.agents}:
                rec.join(e["manager"], {k: e.get(k) for k in ("name", "role", "instructions", "department",
                                                             "hired_by", "manager")})
    for a in team.agents:
        a.history = memory.get(a.name, a.history)
    for t in team.tasks:
        t.output = task_outputs.get(t.name)
    _ids = itertools.count(max((e["id"] for e in events if "id" in e), default=0) + 1)  # keep ids unique per run
    starts = {e["id"]: e for e in events if e["type"] == "start"}
    finished = {}
    for e in events:
        s = starts.get(e.get("id"))
        if e["type"] == "done" and not e.get("error") and s and s.get("parent") in starts:
            task = (s["text"] or "").strip().split("\n")[0][:200]
            finished.setdefault(starts[s["parent"]]["agent"], []).append(
                f"- {s['agent']} finished \"{task}\": {(e['text'] or '')[:600]}")
    top = team.manager or (team._finisher if team.process == "hierarchical" else None)
    for a in team.agents:
        lines = finished.get(a.name)
        if lines or a is top:
            a.resume_note = RESUME_HEADER + ("\n\nAlready finished by your team:\n" + "\n".join(lines) if lines else "")


def _load_tools_module(folder):
    path = Path(folder) / "tools.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location("agentic_os_user_tools", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-") or "project"


def departments(cfg):
    """Department names in YAML order."""
    return list(dict.fromkeys(r["department"] for r in cfg.get("roles", {}).values() if r.get("department")))


def org_chart(cfg):
    """The hierarchy as data: top role key and one node per role (for the UI's org chart)."""
    roles = cfg.get("roles", {})
    boss = {m: k for k, r in roles.items() for m in r.get("manages", [])}
    return {"top": cfg.get("manager"), "nodes": [
        {"key": k, "name": r.get("name", k), "role": r.get("role", k), "department": r.get("department"),
         "manages": [m for m in r.get("manages", []) if m in roles], "boss": boss.get(k)}
        for k, r in roles.items()]}


def hire_skills(role):
    """Baseline skills for someone HR hires, by what the role does (HR's own picks come on top)."""
    r = (role or "").lower()
    if any(w in r for w in ("qa", "test", "quality")):
        return ["verification-before-completion", "test-strategy", "e2e-testing", "systematic-debugging"]
    if any(w in r for w in ("frontend", "front-end", "ui ", "ui/", "ux", "designer", "web")):
        return ["design-md", "frontend-ui-engineering", "verification-before-completion", "systematic-debugging"]
    if any(w in r for w in ("engineer", "developer", "devops", "architect", "sre", "programmer", "backend", "data")):
        return ["test-driven-development", "systematic-debugging", "verification-before-completion", "minimal-code"]
    if any(w in r for w in ("research", "analyst", "market", "seo", "content", "writer", "sales", "strateg")):
        return ["research"]
    return []


def hire_mcp(role, enabled):
    """MCP servers for someone HR hires, by what the role does, among the servers the team turned on."""
    r = (role or "").lower()
    if any(w in r for w in ("qa", "test", "quality")):
        want = ["playwright", "chrome-devtools"]
    elif any(w in r for w in ("frontend", "front-end", "ui ", "ui/", "ux", "designer", "web")):
        want = ["context7", "playwright"]
    elif any(w in r for w in ("engineer", "developer", "devops", "architect", "sre", "programmer", "backend", "data")):
        want = ["context7", "codegraph", "fetch"]
    elif any(w in r for w in ("research", "analyst", "market", "seo", "content", "writer", "sales", "strateg")):
        want = ["fetch", "obscura"]
    else:
        want = []
    return [w for w in want if w in (enabled or {})]


def _tool_name(t):
    return t.to_dict()["name"] if hasattr(t, "to_dict") else (t.get("name") if isinstance(t, dict) else str(t))


def skills_note(names):
    """A role's `skills:` (bundled skills, by name): a short list for its instructions and the read_talent tool to
    open each guide in full when a task needs it, so long guides stay out of every prompt. (None, None) if no name
    matches a bundled skill."""
    from agentic_os.talent import local_entries, read_talent_tool
    by_name = {e["name"]: e for e in local_entries() if e["kind"] == "skill"}
    found = [by_name[n] for n in dict.fromkeys(names) if n in by_name]
    if not found:
        return None, None
    return ("Your skills. Start every task by opening the one or two skills below that fit it best, with read_talent "
            "(by name), and work by their method; skip this only when none fits. Their reference notes, templates and "
            "scripts open the same way. In run_command a skill's files are at \"$SKILLS_DIR/<skill name>/\" (read-only; "
            "keep the quotes), so its scripts run in place:\n" +
            "\n".join(f"- {e['name']}: {e['about'][:160]}" for e in found)), read_talent_tool()


def from_yaml(path, topic=None, verbose=True, text=None, project=None, folder=None,
              only_departments=None, lite=False, specialist_model=None, approve=None, model_mode=None,
              attachments=""):
    """Load an agents.yaml (roles -> tasks). Custom tools come from tools.py beside it.

    text: edited YAML to use instead of the file (tools.py is still found beside path).
    Company options: `manages:` builds managers-of-managers, `manager:` names the top role,
    `workspace:` gives everyone file tools in that folder ({project} is filled in).
    only_departments: run only these departments. lite: drop specialists; their heads do the work.
    specialist_model: model for roles managed by a department head (default MODEL).
    model_mode (or top-level `model:` in the YAML): "auto" routes every task to Haiku/Sonnet/Opus by difficulty,
    "mixed" puts heads on Opus and specialists on Sonnet, or a model id for everyone. A role's `llm:` always wins;
    `min_tier:` (simple/standard/complex) sets the lowest tier auto-routing may pick for that role.
    attachments: Markdown from files attached to the idea (see attachments.build_brief), given with the brief."""
    cfg = yaml.safe_load(text if text is not None else Path(path).read_text())
    topic = topic or cfg.get("topic", "")
    fmt = lambda s: (s or "").replace("{topic}", topic)
    user_tools = _load_tools_module(Path(path).parent)
    load_providers(Path(path).parent)
    roles, top = cfg.get("roles", {}), cfg.get("manager")
    mode = model_mode or cfg.get("model") or MODEL
    boss = {m: k for k, r in roles.items() for m in r.get("manages", [])}
    is_specialist = lambda k: k in boss and boss[k] != top

    keep = {k: r for k, r in roles.items()
            if not (only_departments is not None and r.get("department")
                    and r["department"] not in only_departments)
            and not (lite and is_specialist(k))}

    workspace = run = None
    if folder or cfg.get("workspace"):  # folder: an output folder chosen for the project (checked by outdir.check)
        workspace = Path(folder) if folder else Path(path).parent / cfg["workspace"].replace("{project}", slug(project or cfg.get("project") or topic))
        file_tools, lead_file_tools = workspace_tools(workspace), workspace_tools(workspace, lead=True)
        if cfg.get("commands", True) and os.environ.get("AGENTIC_OS_COMMANDS", "1") not in ("0", "false", "no"):
            run = command_tool(workspace)  # people who do the work can check it; heads delegate
            file_tools += [run] if run else []
    leads = {k for k, r in keep.items() if any(m in keep for m in r.get("manages", []))}  # have a team in this run

    agents, tasks, by_key, by_task = [], [], {}, {}
    for key, r in keep.items():
        tools = [getattr(user_tools, n) if user_tools and hasattr(user_tools, n) else n
                 for n in r.get("tools", [])]
        instructions = fmt(r.get("instructions"))
        team = [m for m in r.get("manages", []) if m in roles]
        if lite and team and key != top:
            instructions += "\n\nIn this run you have no team. Do your team's work yourself:\n" + "\n".join(
                f"- {roles[m].get('name', m)}: {fmt(roles[m].get('instructions'))}" for m in team)
        skills = list(r.get("skills") or [])
        if lite and team and key != top:  # the head does the team's work, with the team's skills
            skills += [x for m in team for x in roles[m].get("skills") or []]
        if skills:
            note, tool = skills_note(skills)
            if note:
                instructions += "\n\n" + note
                tools.append(tool)
        servers = list(dict.fromkeys(r.get("mcp") or []))
        if lite and team and key != top:  # the head does the team's work, with the team's MCP servers
            servers += [x for m in team for x in roles[m].get("mcp") or [] if x not in servers]
        if os.environ.get("AGENTIC_OS_MCP", "1") in ("0", "false", "no"):  # turned off for this process
            servers = []
        if servers:
            from agentic_os import mcp_servers
            mcp_cfg = cfg.get("mcp") or {}
            got = mcp_servers.tools_for(servers, mcp_cfg, workspace or Path(path).parent / "output" / "mcp",
                                        taken={_tool_name(t) for t in tools},
                                        report=lambda text: _emit({"type": "status", "text": text}))
            if got:
                tools += got
                instructions += "\n\n" + mcp_servers.guidance(servers, mcp_cfg)
        if workspace:
            tools += lead_file_tools if key in leads else file_tools
            instructions += "\n\n" + WORKSPACE_NOTE
        if r.get("llm"):
            model = r["llm"]
        elif mode.split(":")[0] == "mixed":
            model = TIER_SETS[tier_set(mode)]["standard" if is_specialist(key) else "complex"][0]
        elif specialist_model and is_specialist(key):
            model = specialist_model
        else:
            model = mode
        a = by_key[key] = Agent(name=r.get("name", key), role=fmt(r.get("role", key)), goal=fmt(r.get("goal")),
                                backstory=fmt(r.get("backstory")), instructions=instructions, tools=tools,
                                model=model, verbose=verbose, department=r.get("department"),
                                min_tier=r.get("min_tier", "simple"))
        agents.append(a)
        for tname, t in (r.get("tasks") or {}).items():
            # context: [earlier task names] -> those outputs; omitted -> previous task's output
            ctx = [by_task[c] for c in t["context"]] if "context" in t else None
            by_task[tname] = Task(fmt(t["description"]), fmt(t.get("expected_output")),
                                  agent=a, name=tname, context=ctx)
            tasks.append(by_task[tname])

    # QA checks once, at the end of each round, before approval: needs a project folder and run_command.
    qa_key, qa = cfg.get("qa", "qa_engineer"), None
    qa_dept = roles.get(qa_key, {}).get("department") if qa_key else None
    if qa_key and run and qa_key in roles and (only_departments is None or not qa_dept or qa_dept in only_departments):
        qa = by_key.get(qa_key)  # a run without QA's department (Engineering) changes no code: nothing to check
        if qa is None:  # left out of this run (lite mode, departments): the end-of-round check still happens
            r = roles[qa_key]
            qa = Agent(name=r.get("name", qa_key), role=fmt(r.get("role", qa_key)), tools=list(file_tools),
                       instructions=fmt(r.get("instructions")) + "\n\n" + WORKSPACE_NOTE,
                       model=r.get("llm") or (specialist_model or mode if mode.split(":")[0] != "mixed"
                                              else TIER_SETS[tier_set(mode)]["standard"][0]),
                       verbose=verbose, department=r.get("department"), min_tier=r.get("min_tier", "simple"))

    def make_hire(profile):  # someone HR recruits during the run: a specialist under the manager who asked
        from agentic_os.talent import skills_named
        instructions, tools = profile["instructions"], list(file_tools) if workspace else []
        # like team roles: the skills HR named, listed and opened with read_talent when needed (recorded as used)
        named = skills_named(instructions)
        note, tool = skills_note(named + [x for x in hire_skills(f'{profile.get("name", "")} {profile.get("role", "")}') if x not in named])
        if note:
            instructions += "\n\n" + note
            tools.append(tool)
        servers = hire_mcp(f'{profile.get("name", "")} {profile.get("role", "")}', cfg.get("mcp") or {})
        if servers and os.environ.get("AGENTIC_OS_MCP", "1") not in ("0", "false", "no"):
            from agentic_os import mcp_servers
            got = mcp_servers.tools_for(servers, cfg["mcp"], workspace or Path(path).parent / "output" / "mcp",
                                        taken={_tool_name(t) for t in tools},
                                        report=lambda text: _emit({"type": "status", "text": text}))
            if got:
                tools += got
                instructions += "\n\n" + mcp_servers.guidance(servers, cfg["mcp"])
        if mode.split(":")[0] == "mixed":
            model = TIER_SETS[tier_set(mode)]["standard"][0]
        else:
            model = specialist_model or mode
        a = Agent(name=profile["name"], role=profile["role"], instructions=instructions +
                  ("\n\n" + WORKSPACE_NOTE if workspace else ""), tools=tools,
                  model=model, verbose=verbose, department=profile.get("department"))
        agents.append(a)
        return a

    recruitment = None
    if cfg.get("hiring", True):
        recruiter = by_key.get(cfg.get("recruiter", "recruiter")) or by_key.get("hr_head")
        recruitment = Recruitment(make_hire, recruiter, cfg.get("max_hires"))
        if recruiter is not None:
            from agentic_os.talent import find_talent_tool, read_talent_tool
            recruiter.tools += [find_talent_tool(), read_talent_tool()]

    for key, r in keep.items():  # second pass: managers get one delegate tool per team member in this run
        team = [by_key[m] for m in r.get("manages", []) if m in by_key and by_key[m] is not qa]  # QA: end only
        if team:
            by_key[key].tools += _team_tools(team)
            if recruitment:
                recruitment.teams[by_key[key].name] = team  # the list delegate_parallel reads: hires join it
                by_key[key].tools.append(recruitment.tool(by_key[key]))
            by_key[key].instructions += "\n\n" + MANAGER_NOTE + "\nYour team in this run: " + \
                ", ".join(m.name for m in team) + \
                ". Anyone not listed is not part of this run: skip their work, or read their files from earlier runs."
            if qa is not None and qa_key in r.get("manages", []):
                by_key[key].instructions += (f"\n{qa.name} is not yours to hand work to: they run every check once, "
                                             "at the end of the round, before the client's approval. Have each "
                                             "developer run their own tests before reporting back.")

    # A named top manager runs from its own instructions, so no tasks are invented from goals.
    team = Agents(agents, tasks if tasks or by_key.get(top) else None,
                  process=cfg.get("process", "sequential"), verbose=verbose,
                  manager=by_key.get(top), brief=topic, workspace=workspace, approve=approve,
                  attachments=attachments, qa=qa, qa_fix_rounds=int(cfg.get("qa_fix_rounds", 2)))
    if qa is not None and qa not in agents:
        agents.append(qa)  # after the tasks are made, so QA gets no task of its own; listed for checkpoints
    team.recruitment = recruitment
    return team


__all__ = ["Agent", "Task", "Agents", "from_yaml", "departments", "org_chart",
           "workspace_tools", "restore", "Stopped", "MODEL", "friendly_error", "parallel", "load_providers"]
