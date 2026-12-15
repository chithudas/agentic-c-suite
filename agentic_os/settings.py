"""API keys and the model gateway, managed from the UI's Settings tab.

Keys live in one private file (chmod 600), by default ~/.config/agentic-os/keys.env, and are never sent back
to the browser. Non-Claude providers are reached through a LiteLLM gateway that this module starts on a free
localhost port, with a config generated from providers.yaml, and restarts whenever keys change."""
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
SWITCH = "AGENTIC_OS_KEY_SWITCH"  # "off" = only ever use each provider's first key
_VALUE = re.compile(r"^[A-Za-z0-9._\-:+/=]{8,512}$")  # what API keys look like; no quotes, spaces or newlines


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
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "".join(f"{k}='{v}'\n" for k, v in sorted(values.items()) if v)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(body)
    os.chmod(path, 0o600)


def split_keys(value):
    """A provider may hold several keys, stored comma-separated in the order they are tried."""
    return [k for k in (value or "").split(",") if k]


def active_keys(keys, name):
    found = split_keys(keys.get(name))
    return found[:1] if keys.get(SWITCH) == "off" else found


def key_names(providers):
    """Env var holding each provider's key; Claude's is optional."""
    return {name: (p.get("key") if name != "claude" else CLAUDE_KEY) for name, p in providers.items()}


def gateway_config(providers, token_env=TOKEN, counts=None):
    """LiteLLM config for every non-Claude provider in providers.yaml."""
    models = []
    for p in providers.values():
        if not p.get("key"):
            continue
        for tier in ("simple", "standard", "complex"):
            mid = p[tier]
            params = {"model": p.get("litellm_model", "{id}").format(id=mid), "api_key": f"os.environ/{p['key']}"}
            if p.get("api_base"):
                params["api_base"] = p["api_base"]
            if any(m["model_name"] == mid for m in models):
                continue
            n = (counts or {}).get(p["key"], 1)
            for i in range(1, n + 1):  # one deployment per key: LiteLLM moves on from a limited one
                extra = {"api_key": f"os.environ/{p['key']}__{i}"} if n > 1 else {}
                models.append({"model_name": mid, "litellm_params": params | extra})
    cfg = {"model_list": models, "litellm_settings": {"drop_params": True},
           "general_settings": {"master_key": f"os.environ/{token_env}"}}
    most = max((counts or {}).values(), default=1)
    if most > 1:
        cfg["router_settings"] = {"num_retries": most, "cooldown_time": 60}
    return cfg


def read_providers(folder):
    path = Path(folder) / "providers.yaml"
    out = {"claude": {"label": "Claude", "signup": "https://console.anthropic.com/settings/keys"}}
    if path.exists():
        out.update(yaml.safe_load(path.read_text()) or {})
    return out


class Gateway:
    """Runs LiteLLM for the non-Claude providers. status: off / starting / ready / failed / missing."""

    def __init__(self, folder, keys_path=None):
        self.folder, self.keys_path = Path(folder), keys_path or KEYS_FILE
        self.proc, self.status, self.lock = None, "off", threading.Lock()
        self.log = self.keys_path.parent / "gateway.log"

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
        agentic_os.CLAUDE_KEYS = active_keys(keys, CLAUDE_KEY)
        if agentic_os.CLAUDE_KEYS:
            os.environ[CLAUDE_KEY] = agentic_os.CLAUDE_KEYS[0]
        agentic_os.DEFAULT_PROVIDER = keys.get(PROVIDER) or agentic_os.DEFAULT_PROVIDER
        agentic_os._client = None  # a new ANTHROPIC_API_KEY takes effect on the next call
        return keys

    def save(self, updates, provider=None, switch=None):
        """updates: {ENV_NAME: value}. Text adds one or more keys (comma-separated) after the saved ones,
        a number removes the key at that position, None removes them all, "" changes nothing."""
        names = set(key_names(read_providers(self.folder)).values()) - {None}
        keys = read_keys(self.keys_path)
        for k, v in updates.items():
            if k not in names:
                raise ValueError(f"unknown key {k}")
            if v is None:
                keys.pop(k, None)
                os.environ.pop(k, None)
            elif isinstance(v, int):
                left = split_keys(keys.get(k))
                del left[v:v + 1]
                if left:
                    keys[k] = ",".join(left)
                else:
                    keys.pop(k, None)
                    os.environ.pop(k, None)
            elif v.strip():
                new = [x.strip() for x in v.split(",") if x.strip()]
                if not all(_VALUE.match(x) for x in new):
                    raise ValueError(f"{k} doesn't look like an API key (no spaces or quotes)")
                keys[k] = ",".join(dict.fromkeys(split_keys(keys.get(k)) + new))
        if provider:
            if provider not in read_providers(self.folder):
                raise ValueError(f"unknown provider {provider}")
            keys[PROVIDER] = provider
        if switch is not None:
            keys[SWITCH] = "on" if switch else "off"
        write_keys(keys, self.keys_path)
        self.load()
        self.restart()

    def state(self):
        keys, providers = read_keys(self.keys_path), read_providers(self.folder)
        return {"keys": {env: len(split_keys(keys.get(env))) for env in key_names(providers).values() if env},
                "switch": keys.get(SWITCH) != "off",
                "providers": {n: {"label": p.get("label", n), "key": env, "signup": p.get("signup", "")}
                              for n, env in key_names(providers).items() for p in [providers[n]]},
                "provider": agentic_os.DEFAULT_PROVIDER, "gateway": self.status, "keys_file": str(self.keys_path).replace(str(Path.home()), "~", 1)}

    def start(self):
        with self.lock:
            providers = read_providers(self.folder)
            if not any(p.get("key") for p in providers.values()):
                self.status = "off"
                return
            exe = shutil.which("litellm")
            if not exe:
                self.status = "missing"  # pip install 'litellm[proxy]'
                return
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            cfg = self.keys_path.parent / "gateway.yaml"
            saved = read_keys(self.keys_path)
            env, counts = {**os.environ, **saved}, {}
            for name in {p["key"] for p in providers.values() if p.get("key")}:
                found = active_keys({**env, SWITCH: saved.get(SWITCH)}, name)
                counts[name] = len(found)
                if found:
                    env[name] = found[0]
                    env.update({f"{name}__{i}": k for i, k in enumerate(found, 1)})
            cfg.write_text(yaml.safe_dump(gateway_config(providers, counts=counts)))
            self.proc = subprocess.Popen([exe, "--config", str(cfg), "--host", "127.0.0.1", "--port", str(port)],
                                         env=env, stdout=os.fdopen(os.open(self.log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w"),
                                         stderr=subprocess.STDOUT)
            agentic_os.GATEWAY_URL, agentic_os._gateway = f"http://127.0.0.1:{port}", None
            self.status = "starting"
        threading.Thread(target=self._wait_ready, args=(self.proc, port), daemon=True).start()

    def _wait_ready(self, proc, port):
        for _ in range(90):
            if proc.poll() is not None:
                self.status = "failed"
                return
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/health/liveliness", timeout=2)
                self.status = "ready"
                return
            except OSError:
                time.sleep(1)
        self.status = "failed"

    def stop(self):
        with self.lock:
            if self.proc and self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(10)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
            self.proc, self.status = None, "off"

    def restart(self):
        self.stop()
        self.start()
