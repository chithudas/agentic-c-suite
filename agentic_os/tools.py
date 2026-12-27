"""Programs the app installs for you before it starts: today, the Obscura headless browser (an MCP server).

`agentic-os ui` and `agentic-os setup` call ensure_tools() first. Each time it asks GitHub for Obscura's latest
release and installs it when it's missing or older than that release. The download is checked against the
SHA-256 digest GitHub publishes for the file, and the plain build is used (never the "stealth" ones).

The programs go in ~/.local/bin, the one folder of your home that the agents' sandbox can still read.
Set AGENTIC_OS_NO_INSTALL=1 to skip all of this. A failure is reported and the app starts anyway."""
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

OBSCURA_REPO = "h4ckf0r0day/obscura"
API = "https://api.github.com/repos/{repo}/releases/latest"


def bin_dir():
    return Path.home() / ".local" / "bin"


def obscura_asset():
    """The release file for this machine (plain build), or None where Obscura ships no Linux/macOS tarball."""
    arch = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "aarch64", "arm64": "aarch64"}.get(platform.machine().lower())
    system = {"linux": "linux", "darwin": "macos"}.get(sys.platform if sys.platform != "linux2" else "linux")
    return f"obscura-{arch}-{system}.tar.gz" if arch and system else None


def installed_version(exe):
    try:
        out = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"(\d+(?:\.\d+)+)", out)
    return m.group(1) if m else None


def _ver(v):
    return [int(x) for x in re.findall(r"\d+", v or "")]


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "agentic-os-installer", "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def latest_release(repo=OBSCURA_REPO):
    with _get(API.format(repo=repo)) as r:
        return json.load(r)


def install_obscura(release=None, dest=None, log=print):
    """Install or update Obscura from its latest GitHub release. Returns the installed version, or None."""
    name = obscura_asset()
    if not name:
        log(f"Obscura: no build for {platform.machine()} {sys.platform}; skipped")
        return None
    dest = Path(dest or bin_dir())
    release = release or latest_release()
    tag = release.get("tag_name", "")
    want = tag.lstrip("v")
    have = installed_version(dest / "obscura")
    if have and _ver(have) >= _ver(want):
        return have
    asset = next((a for a in release.get("assets", []) if a.get("name") == name), None)
    digest = (asset or {}).get("digest") or ""
    if not asset or not digest.startswith("sha256:"):
        log(f"Obscura {tag}: {name} or its checksum isn't in the release; skipped")
        return have
    log(f"Obscura: installing {tag} ({name}) into {dest} ...")
    with tempfile.TemporaryDirectory(prefix="agentic-os-obscura-") as tmp:
        tgz, sha = Path(tmp) / name, hashlib.sha256()
        with _get(asset["browser_download_url"], timeout=300) as r, open(tgz, "wb") as f:
            for chunk in iter(lambda: r.read(1 << 20), b""):
                sha.update(chunk)
                f.write(chunk)
        if sha.hexdigest() != digest.split(":", 1)[1]:
            raise RuntimeError(f"checksum mismatch for {name}: not installed")
        out = Path(tmp) / "x"
        out.mkdir()
        with tarfile.open(tgz) as t:
            members = [m for m in t.getmembers() if m.isfile() and "/" not in m.name.strip("./")
                       and m.name.strip("./").startswith("obscura")]
            for m in members:
                t.extract(m, out, filter="data") if hasattr(tarfile, "data_filter") else t.extract(m, out)
        if not (out / "obscura").is_file():
            raise RuntimeError(f"{name} has no obscura program in it")
        dest.mkdir(parents=True, exist_ok=True)
        for f in out.iterdir():  # copies, not links: the sandbox sees ~/.local/bin and nothing else in home
            part = dest / (f.name + ".part")
            shutil.copyfile(f, part)
            part.chmod(0o755)
            part.replace(dest / f.name)
    got = installed_version(dest / "obscura")
    log(f"Obscura {got or want} installed")
    return got or want


def ensure_tools(log=print):
    """Before the app starts: install or update the programs it uses. Never stops the app from starting."""
    if os.environ.get("AGENTIC_OS_NO_INSTALL", "").strip().lower() in ("1", "true", "yes"):
        return
    try:
        install_obscura(log=log)
    except Exception as e:  # offline, rate-limited, a bad download: say so and carry on
        have = installed_version(bin_dir() / "obscura")
        log(f"Obscura: couldn't check for or install the latest release ({e})"
            + (f"; keeping {have}" if have else "; the obscura MCP server won't start until it's installed"))
