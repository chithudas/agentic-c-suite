"""API keys and the model gateway, managed from the UI's Settings tab.

Keys live in one private file (chmod 600), by default ~/.config/agentic-os/keys.env, and are never sent back
to the browser. Non-Claude providers are reached through a LiteLLM gateway that this module starts on a free
localhost port, with a config generated from providers.yaml, and restarts whenever keys change."""
import collections
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import yaml

import agentic_os

KEYS_FILE = Path(os.environ.get("AGENTIC_OS_KEYS", "~/.config/agentic-os/keys.env")).expanduser()
OLD_KEYS_FILE = Path("~/.config/nvidia/agent.env").expanduser()  # from the manual setup, imported once
CLAUDE_KEY = "ANTHROPIC_API_KEY"  # optional: without it Claude uses your `ant auth login`
TOKEN = "AGENTIC_OS_GATEWAY_TOKEN"
PROVIDER = "AGENTIC_OS_PROVIDER"
SWITCH = "AGENTIC_OS_KEY_SWITCH"  # "off" = only ever use each provider's first key, never move on
SPREAD = "AGENTIC_OS_KEY_SPREAD"  # "off" = try a provider's keys in order; otherwise share the calls across them
PACE = 0.9  # use at most this share of the keys' requests per minute, so calls rarely meet the limit and wait a minute
_VALUE = re.compile(r"^[A-Za-z0-9._\-:+/=]{8,512}$")  # what API keys look like; no quotes, spaces or newlines


def keys_where(path=None):
    """Where the keys are kept, for the Settings page: a local file readable by you alone, never the database."""
    return str(path or KEYS_FILE).replace(str(Path.home()), "~", 1)


def read_keys(path=None):
    path = path or KEYS_FILE
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text().splitlines():
        m = re.match(r"^\s*(?:export\s+)?([A-Z][A-Z0-9_]*)\s*=\s*(['\"]?)(.*)\2\s*$", line)
        if m and m.group(3):
            out[m.group(1)] = m.group(3)
    return out


def write_keys(values, path=None):
    path = path or KEYS_FILE
    body = "".join(f"{k}='{v}'\n" for k, v in sorted(values.items()) if v)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(body)
    os.chmod(path, 0o600)


_MCP_VALUE = re.compile(r"^[^\s'\"\\]{1,2048}$")  # MCP settings can be URLs or connection strings: no spaces, quotes or backslashes


def save_mcp_key(name, value, allowed, path=None):
    """Set (or with "" remove) an MCP server's key, `name` being one of the env vars a server needs (`allowed`).
    Kept with the LLM keys in the local keys file (never the database) and put in this process's environment, so
    servers started from now on get it. The value never goes back to the page."""
    if name not in allowed:
        raise ValueError(f"No MCP server needs {name}.")
    keys = read_keys(path)
    value = (value or "").strip()
    if value:
        if not _MCP_VALUE.match(value):
            raise ValueError(f"{name} can't have spaces, quotes or backslashes.")
        keys[name] = os.environ[name] = value
    else:
        keys.pop(name, None)
        os.environ.pop(name, None)
    write_keys(keys, path)
    return bool(value)


MAX_KEYS = 10       # key slots per gateway provider: NVIDIA_API_KEY, NVIDIA_API_KEY_2 ... NVIDIA_API_KEY_10
RETIRE_S = 1200     # after a key change, the old gateway keeps serving calls already in progress this long
COOLDOWN_S = 60     # a key that hits its rate limit rests this long before it is tried again (limits are per minute)
_LABEL = re.compile(r"^[\w .@&()+-]{0,40}$")  # a key's owner or nickname, e.g. "Asha" or "team key 2"


def key_names(providers):
    """Env var holding each provider's first key; Claude's is optional."""
    return {name: (p.get("key") if name != "claude" else CLAUDE_KEY) for name, p in providers.items()}


def slot_names(base, provider_name=None):
    """Every env var that may hold a key for this provider, in the order they are tried. Gateway providers move
    on in LiteLLM; Claude calls go straight to Anthropic and move on in agentic_os._Rotate."""
    if not base:
        return []
    return [base] + [f"{base}_{i}" for i in range(2, MAX_KEYS + 1)]


def all_slots(providers):
    return {slot for name, base in key_names(providers).items() for slot in slot_names(base, name)}


def gateway_config(providers, token_env=TOKEN, keys=None):
    """LiteLLM config for every non-Claude provider in providers.yaml.

    Each saved key of a provider becomes its own deployment of the same model, with `order` set by its slot.
    Shared (the default): the keys are equal and LiteLLM spreads the calls across them. In order (SPREAD off):
    LiteLLM sends calls to the lowest-order key that is healthy. Either way, when a key fails with a rate limit (429),
    used-up credit (402) or a bad key (401), it is cooled down for COOLDOWN_S and the call is retried on the
    next key, so a team's work carries on when one member's key runs out."""
    keys = keys if keys is not None else read_keys()
    models, seen = [], set()
    for name, p in providers.items():
        if not p.get("key") or name == "claude":
            continue
        slots = [s for s in slot_names(p["key"], name) if keys.get(s)] or [p["key"]]
        if keys.get(SWITCH) == "off":
            slots = slots[:1]
        for tier in ("simple", "standard", "complex", "vision"):  # vision: describes attached pictures
            mid = p.get(tier)
            if not mid or mid in seen:
                continue
            seen.add(mid)
            spread = len(slots) > 1 and keys.get(SPREAD) != "off"
            for order, slot in enumerate(slots, 1):
                params = {"model": p.get("litellm_model", "{id}").format(id=mid), "api_key": f"os.environ/{slot}"}
                if spread:  # every key equal: LiteLLM shares the calls among them, weighted by each one's rpm
                    if p.get("rpm"):
                        params["rpm"] = int(p["rpm"])
                else:
                    params["order"] = order
                if p.get("api_base"):
                    params["api_base"] = p["api_base"]
                if len(slots) > 1:
                    params["max_retries"] = 0  # on a limit, move to the next key at once instead of retrying this one
                models.append({"model_name": mid, "litellm_params": params,
                               "model_info": {"id": f"{mid}@{slot}", "key_slot": slot}})
    return {"model_list": models, "litellm_settings": {"drop_params": True},
            "router_settings": {"num_retries": MAX_KEYS, "allowed_fails": 0, "cooldown_time": COOLDOWN_S,
                                "retry_after": 0},
            "general_settings": {"master_key": f"os.environ/{token_env}"}}


def read_providers(folder):
    import agentic_os
    out = {"claude": {"label": "Claude", "signup": "https://console.anthropic.com/settings/keys"}}
    text = agentic_os.providers_text(folder)
    if text:
        out.update(yaml.safe_load(text) or {})
    return out


class KeyUsage:
    """Tokens and requests each API key has served: in the last minute, today and in all.

    Kept by a fingerprint of the key, never the key itself, because keys move between slots when reordered.
    Providers like NVIDIA have no daily quota and don't report what a key has left; their limit is requests per
    minute (`rpm:` in providers.yaml), so the last minute is counted here. The day is local time."""

    def __init__(self, path):
        self.path, self.lock = Path(path), threading.Lock()
        self.recent = collections.defaultdict(collections.deque)  # fingerprint -> times of recent requests
        try:
            self.data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self.data = {}
        self.data.setdefault("keys", {})
        self.data.pop("limits", None)

    @staticmethod
    def fingerprint(value):
        return hashlib.sha256(value.encode()).hexdigest()[:16]

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.data, f, indent=1)
        os.replace(tmp, self.path)

    def add(self, fp, inp, out, now=None):
        now = now or time.time()
        with self.lock:
            self.recent[fp].append(now)
            e = self.data["keys"].setdefault(fp, {"day": "", "today": 0, "today_calls": 0, "total": 0, "calls": 0})
            today = time.strftime("%Y-%m-%d", time.localtime(now))
            if e["day"] != today:
                e.update(day=today, today=0, today_calls=0)
            e["today"] += inp + out
            e["today_calls"] += 1
            e["total"] += inp + out
            e["calls"] += 1
            e["last"] = now
            self._save()

    def get(self, fp, now=None):
        """{minute, today, today_calls, total, calls} for one key; minute = requests in the last 60 seconds."""
        now = now or time.time()
        with self.lock:
            q = self.recent[fp]
            while q and q[0] <= now - 60:
                q.popleft()
            minute, e = len(q), dict(self.data["keys"].get(fp) or {})
        if e.get("day") != time.strftime("%Y-%m-%d", time.localtime(now)):
            e.update(today=0, today_calls=0)
        return {"minute": minute, "today": e.get("today", 0), "today_calls": e.get("today_calls", 0),
                "total": e.get("total", 0), "calls": e.get("calls", 0)}


class Gateway:
    """Runs LiteLLM for the non-Claude providers. status: off / starting / ready / failed / missing."""

    def __init__(self, folder, keys_path=None):
        self.folder, self.keys_path = Path(folder), keys_path or KEYS_FILE
        self.proc, self.status, self.lock = None, "off", threading.Lock()
        self.log = self.keys_path.parent / "gateway.log"
        self.labels_path = self.keys_path.parent / "key_labels.json"  # names only, never key values
        self.retiring = []
        self.usage = KeyUsage(self.keys_path.parent / "key_usage.json")

    def count(self, slot, inp, out):
        """agentic_os.on_key_use: add a reply's tokens and request to the key that served it."""
        value = os.environ.get(slot) or read_keys(self.keys_path).get(slot)
        if value:
            self.usage.add(KeyUsage.fingerprint(value), inp, out)

    def read_labels(self):
        try:
            data = json.loads(self.labels_path.read_text())
            return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def write_labels(self, labels):
        self.labels_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.labels_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({k: v for k, v in sorted(labels.items()) if v}, f, indent=1)

    def load(self):
        """Read keys into this process (first run: import the old manual setup) and pick the default provider."""
        if not self.keys_path.exists() and self.keys_path == KEYS_FILE and OLD_KEYS_FILE.exists():
            old = read_keys(OLD_KEYS_FILE)
            write_keys({k: v for k, v in old.items() if k in ("NVIDIA_API_KEY", "OPENAI_API_KEY", CLAUDE_KEY)},
                       self.keys_path)
        keys = read_keys(self.keys_path)
        if TOKEN not in keys:
            keys[TOKEN] = "sk-" + secrets.token_hex(24)
            write_keys(keys, self.keys_path)
        for k, v in keys.items():
            os.environ[k] = v
        agentic_os.on_key_use = self.count
        claude = [keys[s] for s in slot_names(CLAUDE_KEY, "claude") if keys.get(s)]
        agentic_os.CLAUDE_KEYS = claude[:1] if keys.get(SWITCH) == "off" else claude  # >1: rotate on limits
        agentic_os.DEFAULT_PROVIDER = keys.get(PROVIDER) or agentic_os.DEFAULT_PROVIDER
        agentic_os._client = None  # a new ANTHROPIC_API_KEY takes effect on the next call
        self.pace(keys)
        return keys

    def pace(self, keys):
        """Fit gateway calls to the default provider's limit: rpm per key times the keys in use (one when moving on
        is off), less a margin, per minute; and calls at once to match, so the keys' minute is actually used."""
        try:
            p = read_providers(self.folder).get(agentic_os.DEFAULT_PROVIDER) or {}
        except Exception:
            p = {}
        n = 1 if keys.get(SWITCH) == "off" else max(1, sum(1 for s in slot_names(p.get("key") or "", agentic_os.DEFAULT_PROVIDER) if keys.get(s)))
        rpm = int(p.get("rpm") or 0)
        agentic_os.GATEWAY_RPM = int(rpm * n * PACE) or None
        if "AGENTIC_OS_MAX_CALLS" not in os.environ:
            agentic_os.MAX_CALLS["gateway"] = max(3, min(24, rpm * n // 5)) if rpm else 3
        agentic_os._gateway = None  # new calls use the new limits
        self.calls = {"keys": n, "rpm_per_key": rpm or None, "per_minute": agentic_os.GATEWAY_RPM,
                      "at_once": agentic_os.MAX_CALLS["gateway"], "spread": n > 1 and keys.get(SPREAD) != "off"}

    def save(self, updates, provider=None, labels=None, order=None, switch=None, spread=None):
        """updates: {SLOT: value}; "" leaves a key as it is, None removes it.
        switch: False = only ever use each provider's first key; True = move on to the next when one is limited.
        labels: {SLOT: name}. order: {provider: [SLOT, ...]}, the saved keys in the order to try them;
        keys are moved into slots 1, 2, 3... in that order (with their names)."""
        providers = read_providers(self.folder)
        names = all_slots(providers)
        keys, label_map = read_keys(self.keys_path), self.read_labels()
        for k, v in updates.items():
            if k not in names:
                raise ValueError(f"unknown key {k}")
            if v is None:
                keys.pop(k, None)
                label_map.pop(k, None)
                os.environ.pop(k, None)
            elif v.strip():
                if not _VALUE.match(v.strip()):
                    raise ValueError(f"{k} doesn't look like an API key (no spaces or quotes)")
                keys[k] = v.strip()
        for k, v in (labels or {}).items():
            if k not in names:
                raise ValueError(f"unknown key {k}")
            v = (v or "").strip()
            if not _LABEL.match(v):
                raise ValueError("Key names can use letters, numbers, spaces and . @ & ( ) + - (up to 40).")
            label_map[k] = v
        for pname, wanted in (order or {}).items():
            base = key_names(providers).get(pname)
            slots = slot_names(base, pname)
            if not slots or not isinstance(wanted, list) or any(s not in slots for s in wanted):
                raise ValueError(f"bad key order for {pname}")
            saved = [s for s in wanted if keys.get(s)] + [s for s in slots if keys.get(s) and s not in wanted]
            vals = [(keys[s], label_map.get(s, "")) for s in saved]
            for s in slots:
                keys.pop(s, None)
                label_map.pop(s, None)
                os.environ.pop(s, None)
            for s, (val, lab) in zip(slots, vals):
                keys[s], label_map[s] = val, lab
        if provider:
            if provider not in providers:
                raise ValueError(f"unknown provider {provider}")
            keys[PROVIDER] = provider
        if switch is not None:
            keys[SWITCH] = "on" if switch else "off"
        if spread is not None:
            keys[SPREAD] = "on" if spread else "off"
        write_keys(keys, self.keys_path)
        self.write_labels(label_map)
        self.load()
        self.restart()

    def state(self):
        keys, providers = read_keys(self.keys_path), read_providers(self.folder)
        labels = self.read_labels()
        return {"keys": {env: bool(keys.get(env)) for env in key_names(providers).values() if env},
                "providers": {n: {"label": p.get("label", n), "key": env, "signup": p.get("signup", ""),
                                  "slots": slot_names(env, n), "rpm": p.get("rpm"),
                                  # saved keys in the order they are tried: slot and name only, never the key
                                  "saved": [{"slot": s, "label": labels.get(s, ""),
                                             "usage": self.usage.get(KeyUsage.fingerprint(keys[s]))}
                                            for s in slot_names(env, n) if keys.get(s)]}
                              for n, env in key_names(providers).items() for p in [providers[n]]},
                "cooldown_s": COOLDOWN_S, "switch": keys.get(SWITCH) != "off", "spread": keys.get(SPREAD) != "off",
                "calls": getattr(self, "calls", None),
                "provider": agentic_os.DEFAULT_PROVIDER, "gateway": self.status, "keys_file": keys_where(self.keys_path)}

    def start(self, swap_from=None):
        """Start LiteLLM on a free port. With swap_from (the gateway now serving), calls keep going to the old
        gateway until the new one is ready; then they switch, and the old one is retired once the calls it is
        still serving have had time to finish. So keys can be saved in the middle of a run."""
        with self.lock:
            providers = read_providers(self.folder)
            if not any(p.get("key") for p in providers.values()):
                self.status = "off"
                self._retire(swap_from, 0)
                return
            exe = shutil.which("litellm")
            if not exe:
                self.status = "missing"  # pip install 'litellm[proxy]'
                return
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            cfg = self.keys_path.parent / f"gateway-{port}.yaml"  # its own file: the old gateway may still be running
            cfg.write_text(yaml.safe_dump(gateway_config(providers, keys=read_keys(self.keys_path)), sort_keys=False))
            env = {**os.environ, **read_keys(self.keys_path)}
            mode = os.O_WRONLY | os.O_CREAT | (os.O_APPEND if swap_from else os.O_TRUNC)
            proc = subprocess.Popen([exe, "--config", str(cfg), "--host", "127.0.0.1", "--port", str(port)],
                                    env=env, stdout=os.fdopen(os.open(self.log, mode, 0o600), "w"),
                                    stderr=subprocess.STDOUT)
            proc.cfg = cfg
            self.proc = proc
            if not swap_from:
                agentic_os.GATEWAY_URL, agentic_os._gateway = f"http://127.0.0.1:{port}", None
            self.status = "starting"
        threading.Thread(target=self._wait_ready, args=(proc, port, swap_from), daemon=True).start()

    def _wait_ready(self, proc, port, swap_from=None):
        for _ in range(90):
            if proc.poll() is not None:
                break
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/health/liveliness", timeout=2)
            except OSError:
                time.sleep(1)
                continue
            with self.lock:
                if self.proc is not proc:  # replaced again while starting
                    self._retire(proc, 0)
                    return
                agentic_os.GATEWAY_URL, agentic_os._gateway = f"http://127.0.0.1:{port}", None
                self.status = "ready"
            self._retire(swap_from, RETIRE_S)
            return
        with self.lock:
            if self.proc is proc and swap_from and swap_from.poll() is None:
                self.proc = swap_from  # the new keys didn't start: keep serving with the old gateway
                self.status = "failed"
                self._retire(proc, 0)
                return
            if self.proc is proc:
                self.status = "failed"

    def _retire(self, proc, after):
        """Stop an old gateway `after` seconds from now, giving calls in progress on it time to finish."""
        if not proc:
            return
        def stop_later():
            time.sleep(after)
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    proc.kill()
            try:
                proc.cfg.unlink()
            except (AttributeError, OSError):
                pass
        self.retiring.append(proc)
        threading.Thread(target=stop_later, daemon=True).start()

    def stop(self):
        with self.lock:
            for proc in [self.proc, *self.retiring]:
                if proc and proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
            self.proc, self.status, self.retiring = None, "off", []

    def restart(self):
        """New keys take effect without stopping a run: start the new gateway, then switch over."""
        old = self.proc if self.proc and self.proc.poll() is None else None
        self.start(swap_from=old)
