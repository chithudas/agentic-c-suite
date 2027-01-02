"""Local web UI. A run works in a background thread and checkpoints everything to agentic-os.db beside the YAML;
the page follows it through /stream, so closing or reloading the page doesn't stop it. Stopped, failed and
interrupted runs can be resumed. Files the team saves can be viewed, edited and downloaded."""
import base64
import io
import json
import os
import shutil
import threading
import time
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import yaml

import agentic_os
from agentic_os import attachments
from agentic_os.store import ACTIVE, Store

PAGE = Path(__file__).parent / "ui.html"  # read per request, so edits show on reload
SUPER_PAGE = Path(__file__).parent / "super.html"  # the super-team designer: design, review as cards, then run
# Installed dependencies and build output: tens of thousands of files nobody reads in the page.
SKIP_DIRS = {".trash", "node_modules", ".git", ".venv", "venv", "__pycache__", ".next", ".pytest_cache", ".mypy_cache",
             ".turbo", ".cache", "dist", "build", "coverage", "target", ".agent-home", ".playwright-mcp"}


def project_files(root):
    """The project's own files, sorted, leaving out SKIP_DIRS (pruned, not walked)."""
    out = []
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        out += [Path(d) / f for f in files]
    return sorted(out)


RAW_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
             ".svg": "image/svg+xml", ".pdf": "application/pdf"}  # previewed inline; everything else is text or a download
UPLOAD_MAX = 20 << 20
UPLOAD_EXT = {".pdf", ".docx", ".xlsx", ".pptx", ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml",
              ".html", ".htm", ".css", ".js", ".ts", ".tsx", ".jsx", ".py", ".rs", ".go", ".java", ".rb", ".sh", ".sql", ".toml",
              ".ini", ".cfg", ".env.example", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".zip", ".log"}


def config(yaml_path, text):
    cfg = yaml.safe_load(text) or {}
    team = {}
    for r in cfg.get("roles", {}).values():
        if r.get("department"):
            team[r["department"]] = team.get(r["department"], 0) + 1
    ws, base = cfg.get("workspace"), ""
    if ws:
        base_path = (yaml_path.parent / ws.split("{project}")[0]).resolve()
        try:
            base = os.path.relpath(base_path)
        except ValueError:
            base = str(base_path)
    from agentic_os import outdir
    return {"departments": agentic_os.departments(cfg), "team": team, "has_workspace": bool(ws),
            "workspace_abs": str((yaml_path.parent / ws.split("{project}")[0]).resolve()) if ws else "",
            "output_roots": [str(r) for r in outdir.roots()],
            "org": agentic_os.org_chart(cfg), "workspace_base": base, "model": cfg.get("model", ""),
            "providers": {k: {"label": agentic_os.LABELS.get(k, k), "models": [v[t][0] for t in agentic_os.LADDER]}
                          for k, v in agentic_os.load_providers(yaml_path.parent).items()},
            "default_provider": agentic_os.tier_set("auto"),
            "topic": cfg.get("topic", ""), "project": cfg.get("project", ""), "title": cfg.get("title", ""),
            "setup": setup(cfg), "readonly": readonly()}


def readonly():
    """AGENTIC_OS_READONLY=1: a look-only server (a preview or a demo): nothing can run, stop, approve or be saved."""
    return os.environ.get("AGENTIC_OS_READONLY", "") not in ("", "0", "false", "no")


def setup(cfg):
    """What the Workflow tab shows as configured: each role's place, skills and MCP servers, what those are, and how
    the work flows (process, QA, hiring)."""
    from agentic_os import mcp_servers, talent
    roles = cfg.get("roles") or {}
    boss = {m: k for k, r in roles.items() for m in r.get("manages", [])}
    entries = talent.local_entries()
    about = {e["name"]: e["about"] for e in entries if e["kind"] == "skill"}
    mcp_cfg = cfg.get("mcp") or {}
    out_roles = [{"key": k, "name": r.get("name", k), "role": r.get("role", k), "department": r.get("department"),
                  "boss": roles.get(boss.get(k), {}).get("name", boss.get(k)) if boss.get(k) else None,
                  "manages": [roles[m].get("name", m) for m in r.get("manages", []) if m in roles],
                  "skills": list(r.get("skills") or []), "mcp": list(r.get("mcp") or []),
                  "instructions": str(r.get("instructions") or "").strip()} for k, r in roles.items()]
    used_skills = sorted({s for r in out_roles for s in r["skills"]})
    servers = {}
    for name, c in mcp_cfg.items():
        try:
            sp = mcp_servers.spec(name, c)
            servers[name] = {"about": sp.get("about", ""), "kind": "remote" if sp.get("url") else "local",
                             "needs": [k for k in sp.get("env", []) if not os.environ.get(k)] if sp.get("url") else []}
        except ValueError as e:
            servers[name] = {"about": str(e), "kind": "invalid", "needs": []}
    qa_key = cfg.get("qa", "qa_engineer")
    return {"process": cfg.get("process", "sequential"), "top": roles.get(cfg.get("manager"), {}).get("name"),
            "roles": out_roles, "skills": {s: about.get(s, "(not in the catalog)") for s in used_skills},
            "catalog_skills": len(about), "profiles": sum(1 for e in entries if e["kind"] == "agent"),
            "mcp": servers, "qa": roles.get(qa_key, {}).get("name") if qa_key and qa_key in roles else None,
            "qa_key": qa_key if qa_key and qa_key in roles else None,
            "qa_fix_rounds": int(cfg.get("qa_fix_rounds", 2)), "hiring": cfg.get("hiring", True),
            "max_hires": cfg.get("max_hires"), "mcp_off": os.environ.get("AGENTIC_OS_MCP", "1") in ("0", "false", "no")}


class Runner:
    """At most one active run (agentic_os hooks are global). Owns its thread, stop and approval."""

    def __init__(self, yaml_path, store):
        self.yaml_path, self.store = yaml_path, store
        self.lock = threading.Lock()
        self.run_id = None
        self.approval = None  # threading.Event while the run waits on you
        self.decision = None
        self.parking = False

    def _take(self):
        """The workers for a new start. A run that only waits for your approval isn't working: it steps aside
        (parked: its result stays saved and it keeps waiting for you), so another run can start meanwhile."""
        if self.lock.acquire(blocking=False):
            return True
        waiting = self.approval
        if waiting is None:
            return False  # a run is working
        self.parking = True
        agentic_os.cancel.set()
        waiting.set()
        if not self.lock.acquire(timeout=30):
            return False
        self.parking = False
        return True

    def busy(self):
        """The run that is working now; None while nothing works (a run waiting for approval doesn't count)."""
        return self.run_id if self.run_id and self.approval is None else None

    def start(self, run_id, resume=False, before=None):
        if not self._take():
            return False
        if before:
            before()  # recorded only once the workers are ours, so nothing is left behind that no one works on
        self.run_id = run_id
        agentic_os.cancel.clear()
        self.store.set(run_id, status="running", error=None)  # before replying, so /stream sees it active
        threading.Thread(target=self._work, args=(run_id, resume), daemon=True).start()
        return True

    def reopen(self, run_id, feedback, files=()):
        """A change request after you approved: the run carries on from its delivered result, as a new round.
        files: paths of files attached to the request, read into it when the round starts."""
        return self.start(run_id, resume=True, before=lambda: self.store.add_event(
            run_id, {"type": "decision", "approved": False, "feedback": feedback, "after_approval": True,
                     **({"files": list(files)} if files else {})}))

    def decide_parked(self, run_id, approved, feedback, files=()):
        """Your decision on a parked run (waiting for approval while it isn't loaded). Approving delivers the saved
        result right away; a change request starts the run again from its checkpoint, on that request only."""
        row = self.store.get(run_id)
        if not row or row["status"] != "awaiting_approval" or self.run_id == run_id:
            return "Nothing is waiting for approval."
        if not approved and not feedback:
            return "Say what should change."
        if approved:
            final = row["pending_result"] or ""
            self.store.add_event(run_id, {"type": "decision", "approved": True, "feedback": feedback})
            self.store.add_event(run_id, {"type": "final", "text": final})
            self.store.set(run_id, status="approved", final=final, pending_result=None)
            return None
        if not self.start(run_id, resume=True, before=lambda: (
                self.store.add_event(run_id, {"type": "decision", "approved": False, "feedback": feedback,
                                              **({"files": list(files)} if files else {})}),
                self.store.set(run_id, pending_result=None))):
            return "Another run is working. Your change request can go once it finishes or waits for your approval."
        return None

    def stop(self, run_id):
        if not run_id or self.run_id != run_id:
            return False
        agentic_os.cancel.set()
        self.store.add_event(run_id, {"type": "stopping"})
        if self.approval:
            self.approval.set()  # wake the approval wait so it can stop
        return True

    def approve(self, run_id, approved, feedback, files=()):
        if not run_id or self.run_id != run_id or not self.approval:
            return "Nothing is waiting for approval."
        if not approved and not feedback:
            return "Say what should change."
        self.decision = {"approved": approved, "feedback": feedback, **({"files": list(files)} if files else {})}
        self.approval.set()
        return None

    def _work(self, run_id, resume):
        store = self.store

        def record(ev):
            kind = ev["type"]
            if kind == "memory":
                store.save_memory(run_id, ev["agent"], ev["history"])
            elif kind == "task_output":
                store.save_task_output(run_id, ev["task"], ev["output"])
            else:
                store.add_event(run_id, ev)

        def ask(result):
            """Checkpoint the result, then wait for your decision in the page."""
            rounds = 1 + sum(1 for _, e in store.events(run_id) if e["type"] == "approval")
            store.set(run_id, status="awaiting_approval", pending_result=result)
            self.decision, self.approval = None, threading.Event()
            record({"type": "approval", "text": result, "round": rounds})
            self.approval.wait()
            self.approval = None
            agentic_os._check_cancel()
            d = self.decision
            store.set(run_id, status="running", pending_result=None)
            record({"type": "decision", **d})
            return d["approved"], with_files(d["feedback"], d.get("files"))

        def with_files(feedback, files):
            """The change request with what its attached files say, read like the idea's files."""
            if not files:
                return feedback
            record({"type": "status", "text": f"Reading {len(files)} file(s) attached to your change request…"})
            agentic_os.load_providers(self.yaml_path.parent)
            folder = Path(files[0]).parent
            extra = attachments.build_brief(files, folder, agentic_os.vision_model(opts.get("model_mode")),
                                            status=lambda t: record({"type": "status", "text": t}),
                                            intro=CHANGE_INTRO)
            (folder / "brief.md").write_text(extra)
            record({"type": "status", "text": "Files attached to your change request read"})
            return "\n\n".join(x for x in (feedback, extra) if x)

        agentic_os.on_event = record
        record({"type": "tracking"})  # from here on, skills opened and MCP calls are recorded (the Workflow tab says so)
        try:
            row = store.get(run_id)
            opts = json.loads(row["options"])
            files = opts.pop("attachments", None) or []
            flow = opts.pop("workflow", None)
            brief = ""
            if files:  # re-read on resume too: descriptions are cached, so only new work costs anything
                record({"type": "status", "text": f"Reading {len(files)} attached file(s)…"})
                agentic_os.load_providers(self.yaml_path.parent)
                folder = Path(files[0]).parent
                brief = attachments.build_brief(files, folder, agentic_os.vision_model(opts.get("model_mode")),
                                                status=lambda t: record({"type": "status", "text": t}))
                (folder / "brief.md").write_text(brief)
                record({"type": "status", "text": "Attached files read: the brief is ready"})
            if flow:  # the chosen workflow goes with the brief, so the manager plans along it and every agent sees it
                from agentic_os import workflows
                guide = workflows.guide(flow)
                brief = "\n\n".join(x for x in (brief, guide) if x)
                if guide:
                    record({"type": "status", "text": f"Following the {flow} workflow"})
            team = agentic_os.from_yaml(self.yaml_path, text=row["yaml"], approve=ask, attachments=brief, **opts)
            result = revise = None
            if resume:
                events = [e for _, e in store.events(run_id)]
                agentic_os.restore(team, events, store.memory(run_id), store.task_outputs(run_id))
                result = row["pending_result"]
                asked = [e for e in events if e["type"] in ("approval", "decision")]
                if not result and asked and asked[-1]["type"] == "decision" and not asked[-1].get("approved"):
                    revise = with_files(asked[-1].get("feedback"), asked[-1].get("files"))  # stopped while the change request was being worked on
                record({"type": "resumed", "text": "Waiting for your approval again." if result else
                        "Continuing with your change request." if revise else
                        "Continuing from the last checkpoint."})
            store.set(run_id, status="running", error=None)
            final = team.start(result=result, revise=revise)
            record({"type": "final", "text": final})
            store.set(run_id, status="approved", final=final, pending_result=None)
        except agentic_os.Stopped:
            if self.parking:  # stepped aside for another run: still waiting for you, with its result saved
                store.set(run_id, status="awaiting_approval")
            else:
                record({"type": "stopped", "text": "Stopped. Resume to continue from the last checkpoint."})
                store.set(run_id, status="stopped")
        except Exception as e:
            msg = agentic_os.friendly_error(e) or f"{type(e).__name__}: {e}"
            record({"type": "error", "text": msg})
            store.set(run_id, status="failed", error=msg)
        finally:
            agentic_os.on_event = None
            self.run_id, self.approval = None, None
            self.lock.release()


CHANGE_DEFAULT = "Make the changes the attached files describe."
CHANGE_INTRO = ("## Files attached to this change request\nThe client attached these files with the change request. "
                "Pictures are written out as descriptions, so everyone can use them.")


def _is_team(f):
    """A YAML with roles: (a company), not providers.yaml or other settings."""
    try:
        cfg = yaml.safe_load(f.read_text()) or {}
    except (yaml.YAMLError, OSError, UnicodeDecodeError):
        return False
    return isinstance(cfg, dict) and bool(cfg.get("roles"))


def open_store(yaml_path):
    """The database beside the team file; encrypted at rest with the key file's secret when one is set (vault.py)."""
    folder = Path(yaml_path).resolve().parent
    db, old = folder / "agentic-os.db", folder / "agentdas.db"
    if not db.exists() and old.exists():
        old.rename(db)  # history from before the rename comes along
    from agentic_os import vault
    return Store(db, vault.load_secret())


def keep_providers(store, folder):
    """providers.yaml lives in the database from here on: taken in from disk (and again whenever the file is edited
    there), and read from the database by the gateway, the Settings page and every run."""
    folder = Path(folder).resolve()

    def source(f):
        if Path(f).resolve() != folder:
            return None
        p = folder / "providers.yaml"
        if p.exists():
            store.sync_config("providers.yaml", p.read_text(), p.stat().st_mtime)
        return store.config("providers.yaml")
    source(folder)
    agentic_os.PROVIDERS_SOURCE = source


def make_handler(yaml_path, store=None, gateway=None):
    """gateway: a settings.Gateway to manage keys and the model gateway from the Settings tab (None in tests)."""
    yaml_path = Path(yaml_path).resolve()
    store = store or open_store(yaml_path)
    store.mark_interrupted()
    keep_providers(store, yaml_path.parent)
    from agentic_os import talent as _talent
    _talent.use_store(store)
    store.sync_teams([(f.name, f.read_text(), f.stat().st_mtime) for f in sorted(yaml_path.parent.glob("*.yaml")) if _is_team(f)])
    if store.team(yaml_path.name) is None and yaml_path.exists():  # the starting team, whatever it holds
        store.save_team(yaml_path.name, yaml_path.read_text(), "file")  # skills, agent profiles and MCP servers: kept in this database and read from it
    runner = Runner(yaml_path, store)
    stats_cache = {}

    def run_stats(rid):
        """store.run_stats, cached until the run gets new events."""
        seq = store._all("SELECT COALESCE(MAX(seq), 0) AS s FROM events WHERE run_id = ?", (rid,))[0]["s"]
        hit = stats_cache.get(rid)
        if not hit or hit[0] != seq:
            stats_cache[rid] = hit = (seq, store.run_stats(rid))
        return hit[1]
    designs = {}  # super-team design jobs: id -> {status, text, file, yaml, config, error}

    def design_job(job, idea, model_mode, files=(), options=None):
        """Designing takes a minute or more (longer than a proxy waits for one request), so it runs in the background
        and the page polls it. files: requirement documents attached to the idea, read into a brief first."""
        from agentic_os import team_builder
        state = designs[job]
        try:
            brief = ""
            if files:
                state.update(text=f"Reading {len(files)} requirement document(s)…")
                brief = attachments.build_brief(files, Path(files[0]).parent, agentic_os.vision_model(model_mode),
                                                status=lambda s: state.update(text=s))
            text, cfg = team_builder.design(idea, yaml_path.parent, model_mode, brief=brief, options=options,
                                            status=lambda s: state.update(text=s))
            path = team_builder.save(text, cfg, yaml_path.parent, {r["file"] for r in store.teams()}, write=False)
            store.save_team(path.name, text, "super team")
            state.update(status="done", file=path.name, yaml=text, text=f"Your super team is ready: {path.name}",
                         config=config(path, text) | {"file": path.name, "teams": teams()})
        except Exception as e:
            state.update(status="failed", error=agentic_os.friendly_error(e) or f"{type(e).__name__}: {e}")

    def teams():
        """Team files beside the starting one (a YAML with `roles:`), for the company switcher."""
        sync_disk()
        out = []
        for r in sorted(store.teams(), key=lambda r: (r["file"] != yaml_path.name, r["file"])):  # starting team first
            try:
                cfg = yaml.safe_load(r["yaml"]) or {}
            except yaml.YAMLError:
                continue
            if isinstance(cfg, dict) and cfg.get("roles"):
                out.append({"file": r["file"], "label": cfg.get("title") or Path(r["file"]).stem.replace("_", " ").capitalize()})
        return out

    def sync_disk():
        """New team files dropped beside the starting one, or ones edited outside the app, come into the database."""
        store.sync_teams([(f.name, f.read_text(), f.stat().st_mtime) for f in sorted(yaml_path.parent.glob("*.yaml")) if _is_team(f)])

    def team_text(name=None):
        """A team file's YAML, from the database (the starting team if none is named)."""
        name = name or yaml_path.name
        text = store.team(name)
        if text is None and (yaml_path.parent / name).exists():
            text = (yaml_path.parent / name).read_text()
        return text if text is not None else ""

    def save_team(name, text, source="you"):
        """Into the database, the only copy (the CLI reads it from there too)."""
        store.save_team(name, text, source)

    def team_path(name):
        return yaml_path.parent / name if name in {t["file"] for t in teams()} else yaml_path

    def workspace(project):
        chosen = store.project_folder(project) if project else None
        if chosen:  # an output folder chosen when the project started
            return Path(chosen)
        ws = (yaml.safe_load(team_text()) or {}).get("workspace")
        return (yaml_path.parent / ws.replace("{project}", agentic_os.slug(project))).resolve() if ws else None

    def protected():
        """What an output folder must never hold: the app's code, its database and keys, the team files."""
        from agentic_os import settings as _s
        return [Path(agentic_os.__file__).parent, Path(store.db.execute("PRAGMA database_list").fetchone()[2] or yaml_path.parent / "agentic-os.db"),
                yaml_path.parent, _s.KEYS_FILE]

    def choose_folder(project, folder):
        """The output folder for a run: the one the project already has, or `folder` checked and kept for it.
        ValueError with a message for the page."""
        from agentic_os import outdir
        have = store.project_folder(project) if project else None
        if not folder:
            return have
        if not project:
            raise ValueError("Give the project a name to choose its output folder.")
        p = outdir.check(folder, protected())
        if have and Path(have) != p:
            raise ValueError(f"Project {project} already saves to {have}. Start a new project to use another folder.")
        if not have and store.runs(limit=1, project=project):  # its files are in the default folder already
            raise ValueError(f"Project {project} already has runs saving to {workspace(project)}. Start a new project to use another folder.")
        if not have:
            if not store.project_folder(project) and any(Path(x["folder"]) == p for x in store.projects() if x.get("folder")):
                raise ValueError("Another project already saves to that folder.")
            store.set_project_folder(project, p)
        return str(p)

    def in_workspace(project, path):
        root = workspace(project)
        f = (root / path).resolve() if root and path else None
        return f if f and f.is_relative_to(root) else None

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _local(self):
            """Only this machine's pages: a Host check stops DNS rebinding, an Origin check stops other sites
            posting here (keys, runs, file edits)."""
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            origin = self.headers.get("Origin")
            ok_origin = origin is None or urlparse(origin).hostname in ("127.0.0.1", "localhost")
            if host in ("127.0.0.1", "localhost") and (self.command == "GET" or ok_origin):
                return True
            self.send_error(403)
            return False

        def _body(self):
            return json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")

        def _save_uploads(self, d, cfg, sub=None):
            """Write the files sent with a run, as [{name, data: base64}], where the team can read them: the
            project's brief/ folder, or uploads/ beside the YAML for a team without a workspace.
            Returns their paths; raises ValueError with a message for the page."""
            sent = d.get("files") or []
            if not sent:
                return []
            if not isinstance(sent, list) or not all(isinstance(f, dict) for f in sent):
                raise ValueError("Attached files arrived in an unexpected shape.")
            ws = cfg.get("workspace") if isinstance(cfg, dict) else None
            proj = agentic_os.slug(d.get("project") or cfg.get("project") or d.get("topic") or cfg.get("topic") or "")
            chosen = store.project_folder(d.get("project")) if d.get("project") else None
            folder = (Path(chosen) / "brief" if chosen else yaml_path.parent / ws.replace("{project}", proj) / "brief" if ws else
                      yaml_path.parent / "uploads" / f"{proj or 'run'}-{int(time.time())}")
            folder = folder / sub if sub else folder
            files, total = [], 0
            for f in sent:
                name = attachments.safe_name(f.get("name"))
                if not attachments.kind(name):
                    raise ValueError(f"{name}: this file type can't be read. Use " + ", ".join(attachments.ACCEPT) + ".")
                try:
                    data = base64.b64decode(f.get("data") or "", validate=True)
                except ValueError:
                    raise ValueError(f"{name}: the file didn't arrive intact; attach it again.")
                total += len(data)
                if len(data) > attachments.MAX_FILE or total > attachments.MAX_TOTAL:
                    raise ValueError(f"Attachments are limited to {attachments.MAX_FILE >> 20} MB a file and "
                                     f"{attachments.MAX_TOTAL >> 20} MB in all.")
                files.append((name, data))
            folder.mkdir(parents=True, exist_ok=True)
            for name, data in files:
                (folder / name).write_bytes(data)
            return [str(folder / name) for name, _ in files]

        def _change_files(self, d, row):
            """Save the files sent with a change request beside the run's brief, in brief/changes-<time>/."""
            opts = json.loads(row["options"] or "{}")
            try:
                cfg = yaml.safe_load(row["yaml"]) or {}
            except yaml.YAMLError:
                cfg = {}
            sent = {"files": d.get("files"), "project": opts.get("project"), "topic": opts.get("topic")}
            return self._save_uploads(sent, cfg if isinstance(cfg, dict) else {}, sub=f"changes-{int(time.time())}")

        def _send(self, code, data, ctype="text/plain; charset=utf-8", headers=()):
            data = data.encode() if isinstance(data, str) else data
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            if ctype.startswith(("text/html", "application/json")):  # pages and live data: never a stale copy after an update
                self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            for k, v in headers:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj), "application/json")

        def do_GET(self):
            if not self._local():
                return
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path == "/":
                path = team_path(q.get("team"))
                text = team_text(path.name)
                cfg = config(path, text) | {"yaml": text, "file": path.name, "teams": teams()}
                return self._send(200, PAGE.read_text().replace("__CONFIG__", json.dumps(cfg).replace("</", "<\\/")),
                                  "text/html; charset=utf-8")
            if url.path == "/hq.js":  # the 3D HQ view
                return self._send(200, PAGE.with_name("hq.js").read_text(), "text/javascript; charset=utf-8")
            if url.path == "/super":
                cfg = config(yaml_path, team_text())
                page_cfg = {"providers": cfg["providers"], "default_provider": cfg["default_provider"]}
                return self._send(200, SUPER_PAGE.read_text().replace("__CONFIG__", json.dumps(page_cfg).replace("</", "<\\/")),
                                  "text/html; charset=utf-8")
            if url.path == "/supers":  # super teams designed so far, newest first
                out = []
                for r in sorted((r for r in store.teams() if "_team" in r["file"]), key=lambda r: -(r["updated"] or 0)):
                    try:
                        c = yaml.safe_load(r["yaml"]) or {}
                    except yaml.YAMLError:
                        continue
                    if isinstance(c, dict) and c.get("roles"):
                        out.append({"file": r["file"], "label": c.get("title") or Path(r["file"]).stem, "topic": c.get("topic", ""),
                                    "roles": len(c["roles"]), "updated": r["updated"], "source": r["source"],
                                    "departments": len({x.get("department") for x in c["roles"].values() if isinstance(x, dict) and x.get("department")})})
                return self._json(out)
            if url.path == "/team":  # one team file, for review: its text and the page config built from it
                name = q.get("file", "")
                if name not in {t["file"] for t in teams()}:
                    return self._send(404, "unknown team file")
                path = yaml_path.parent / name
                text = team_text(name)
                return self._json({"file": name, "yaml": text, "config": config(path, text) | {"file": name}})
            if url.path == "/providers":  # providers.yaml as the database holds it (model names and key variable names, no keys)
                return self._json({"file": "providers.yaml", "yaml": agentic_os.providers_text(yaml_path.parent), "stored": "database"})
            if url.path == "/teams":  # every team file in the database, for Settings
                sync_disk()
                out = []
                for r in store.teams():
                    try:
                        c = yaml.safe_load(r["yaml"]) or {}
                    except yaml.YAMLError:
                        c = {}
                    out.append({"file": r["file"], "label": (c.get("title") if isinstance(c, dict) else None) or Path(r["file"]).stem, "source": r["source"],
                                "roles": len(c.get("roles") or {}) if isinstance(c, dict) else 0, "updated": r["updated"], "created": r["created"],
                                "chars": len(r["yaml"] or ""), "starting": r["file"] == yaml_path.name})
                return self._json(out)
            if url.path == "/design":
                state = designs.get(q.get("job", ""))
                if not state:
                    return self._send(404, "unknown design job")
                return self._json(state)
            if url.path == "/setup":  # the team a run actually uses: its own saved copy of the team file
                row = store.get(q.get("run", ""))
                if not row:
                    return self._send(404, "unknown run")
                try:
                    return self._json(setup(yaml.safe_load(row["yaml"]) or {}))
                except yaml.YAMLError:
                    return self._send(400, "the run's team file doesn't parse")
            if url.path == "/memories":  # every agent's memory in a run, summarised; with q, only those that mention it (read-only)
                if not store.get(q.get("run", "")):
                    return self._send(404, "unknown run")
                needle, out = q.get("q", "").strip().lower(), []
                for agent, hist in store.memory(q["run"]).items():
                    texts = [m.get("content", "") if isinstance(m, dict) and isinstance(m.get("content"), str) else json.dumps(m) for m in hist]
                    hit = ""
                    if needle:
                        for t in texts:
                            i = t.lower().find(needle)
                            if i >= 0:
                                hit = t[max(0, i - 80): i + 120]
                                break
                        if not hit:
                            continue
                    out.append({"agent": agent, "messages": len(hist), "chars": sum(len(t) for t in texts), "snippet": hit,
                                "last": (texts[-1] if texts else "")[:200]})
                return self._json(sorted(out, key=lambda r: -r["chars"]))
            if url.path == "/memory":  # one agent's saved conversation in a run, read-only (newest last, trimmed)
                if not store.get(q.get("run", "")):
                    return self._send(404, "unknown run")
                hist = store.memory_of(q["run"], q.get("agent", ""))
                def text(c):
                    if isinstance(c, str):
                        return c
                    if isinstance(c, list):
                        return "\n".join(x.get("text", "") if isinstance(x, dict) else str(x) for x in c)
                    return json.dumps(c)
                msgs = [{"role": m.get("role", "?") if isinstance(m, dict) else "?",
                         "text": text(m.get("content", "") if isinstance(m, dict) else m)[:4000]} for m in hist]
                return self._json({"agent": q.get("agent", ""), "total": len(msgs), "messages": msgs[-40:]})
            if url.path == "/runstats":  # one run's totals (read-only; recomputed only when the run has new events)
                rid = q.get("run", "")
                if not store.get(rid):
                    return self._send(404, "unknown run")
                return self._json(run_stats(rid))
            if url.path == "/insights":  # every run active in a date range, added up, for the Summary dashboard (read-only)
                now = time.time()
                lo = float(q.get("from") or now - 86400 * float(q.get("days") or 30))
                hi = float(q.get("to") or now)
                runs, out = store.runs(500), {"runs": [], "models": {}, "agents": {}, "departments": {}, "days": {}}
                for r in runs:
                    if r["updated"] < lo or r["created"] > hi:
                        continue
                    st = run_stats(r["id"])
                    out["runs"].append({k: st[k] for k in ("run", "first", "last", "tasks", "done", "failed", "stopped", "working", "files", "tokens")} |
                                       {"status": r["status"], "project": (r["options"] or {}).get("project", ""), "created": r["created"],
                                        "updated": r["updated"], "approvals": sum(1 for c in st["checkpoints"] if c["type"] == "approval")})
                    for book in ("models", "agents", "departments"):
                        for k, v in st[book].items():
                            tgt = out[book].setdefault(k, {kk: 0 for kk in v})
                            for kk, vv in v.items():
                                tgt[kk] = tgt.get(kk, 0) + vv
                    for d, v in st["days"].items():
                        dts = time.mktime(time.strptime(d, "%Y-%m-%d"))
                        if lo - 86400 <= dts <= hi:
                            tgt = out["days"].setdefault(d, {"done": 0, "failed": 0, "tokens": 0, "started": 0})
                            for kk, vv in v.items():
                                tgt[kk] += vv
                out["projects"] = len({x["project"] for x in out["runs"]})
                out["range"] = [lo, hi]
                return self._json(out)
            if url.path == "/health":  # live checks for Settings: nothing secret, only whether things work
                checks = []
                def check(name, ok, detail):
                    checks.append({"name": name, "ok": ok, "detail": detail})
                check("Backend", True, "this server answered")
                try:
                    n = store._all("SELECT COUNT(*) AS n FROM runs")[0]["n"]
                    dbf = yaml_path.parent / "agentic-os.db"
                    check("Database", True, f"{n} runs · {dbf.stat().st_size >> 20} MB" if dbf.exists() else f"{n} runs")
                except Exception as e:
                    check("Database", False, str(e)[:120])
                gw = gateway.status if gateway else ("external" if os.environ.get("AGENTIC_OS_GATEWAY_URL") else "off")
                check("Model gateway", gw in ("ready", "external", "off"), gw)
                keys = gateway.state()["keys"] if gateway else {}
                check("Provider keys", any(keys.values()), ", ".join(f"{k.split('_')[0].title()} {'set' if v else 'missing'}" for k, v in keys.items()) or "managed outside the app")
                base = workspace("health-check-probe")
                root = base.parent if base else None
                if root:
                    try:
                        free = shutil.disk_usage(root if root.exists() else yaml_path.parent).free
                        check("File storage", os.access(root if root.exists() else yaml_path.parent, os.W_OK), f"{free >> 30} GB free")
                    except OSError as e:
                        check("File storage", False, str(e)[:120])
                else:
                    check("File storage", True, "this team has no project folder")
                from agentic_os import mcp_servers
                ms = mcp_servers.status()
                check("MCP servers", all(m["running"] or not m["error"] for m in ms), f"{sum(m['running'] for m in ms)} running, {sum(bool(m['error']) for m in ms)} with errors" if ms else "none started yet (they start with a run)")
                active = runner.run_id
                check("Agent runtime", True, f"running {active}" if active else "idle")
                limits = {"max_calls": agentic_os.MAX_CALLS, "gateway_retries": agentic_os.GATEWAY_RETRIES, "model_down_s": agentic_os.MODEL_DOWN_S,
                          "max_hires": agentic_os.MAX_HIRES, "memory_turns": agentic_os.MEMORY_TURNS, "context_budget": agentic_os.CONTEXT_BUDGET,
                          "mcp": os.environ.get("AGENTIC_OS_MCP", "1") not in ("0", "false", "no"), "readonly": readonly(),
                          "encrypted": store.encrypted()}
                return self._json({"checks": checks, "limits": limits, "time": time.time()})
            if url.path == "/catalog":  # every skill, agent profile, MCP server and workflow the app knows, with which roles use them
                from agentic_os import mcp_servers, talent, workflows
                if q.get("file"):  # one entry's text, to read it in the page
                    hit = next((e for e in talent.local_entries() if e["kind"] == q.get("kind") and e["name"] == q["file"]), None)
                    return self._send(200, hit.get("body") or (Path(hit["path"]).read_text() if hit.get("path") else "")) if hit else self._send(404, "not in the catalog")
                cfg = yaml.safe_load(team_text()) or {}
                roles = cfg.get("roles") or {}
                used = lambda field, n: [r.get("name", k) for k, r in roles.items() if n in (r.get(field) or [])]
                entries = talent.local_entries()
                cust = mcp_servers.custom()
                from agentic_os import settings as _keys
                saved = _keys.read_keys(gateway.keys_path if gateway else None)
                is_set = lambda k: bool(os.environ.get(k) or saved.get(k))
                servers = ({r["name"]: (r["data"], r["source"] == "builtin") for r in store.catalog("mcp")} if talent._store is not None
                           else {**{n: (c, True) for n, c in mcp_servers.CATALOG.items()}, **{n: (c, False) for n, c in cust.items()}})
                return self._json({
                    "skills": [{"name": e["name"], "about": e["about"], "category": e["category"], "source": e["source"], "used_by": used("skills", e["name"]),
                                "area": "Added by you" if e["category"] == "Added by you" else talent.skill_area(e["name"]), "chars": len(e.get("body") or "")}
                               for e in entries if e["kind"] == "skill"],
                    "agents": [{"name": e["name"], "role": e["role"], "department": e["category"], "about": e["about"], "skills": e["skills"], "source": e["source"]}
                               for e in entries if e["kind"] == "agent"],
                    "mcp": [{"name": n, "about": c.get("about", ""), "kind": "remote" if c.get("url") else "local", "where": c.get("url") or c.get("command", ""),
                             "env": c.get("env", []), "env_set": [k for k in c.get("env", []) if is_set(k)], "key_url": mcp_servers.key_url(n, c, built), "builtin": built, "on_in_team": n in (cfg.get("mcp") or {}), "used_by": used("mcp", n)}
                            for n, (c, built) in servers.items()],
                    "workflows": workflows.entries(),
                    "roles": [{"key": k, "name": r.get("name", k), "role": r.get("role", ""), "department": r.get("department", ""), "skills": r.get("skills") or [], "mcp": r.get("mcp") or []}
                              for k, r in roles.items()],
                    "mcp_file": "the database (agentic-os.db)" if talent._store is not None else str(mcp_servers.CUSTOM_FILE).replace(str(Path.home()), "~", 1),
                    "stored": "database" if talent._store is not None else "files",
                    "keys_where": _keys.keys_where(gateway.keys_path if gateway else None)})
            if url.path == "/mcp":
                from agentic_os import mcp_servers
                return self._json(mcp_servers.status())
            if url.path == "/settings":
                return self._json(gateway.state() if gateway else {"keys": {}, "providers": {}, "gateway": "external"})
            if url.path == "/runs":
                return self._json({"active": runner.run_id, "busy": runner.busy(), "runs": store.runs(project=q.get("project"))})
            if url.path == "/projects":
                out = []
                for p in store.projects():
                    root = workspace(p["name"]) if p["name"] else None
                    files = len(project_files(root)) if root and root.exists() else 0
                    out.append(p | {"files": files})
                return self._json({"active": runner.busy(), "projects": out})  # Resume isn't blocked by a run that only waits
            if url.path == "/stream":
                return self._stream(q.get("run", ""), int(q.get("after", 0)))
            if url.path == "/files":
                root = workspace(q.get("project", ""))
                return self._json([] if not root or not root.exists() else [
                    {"path": p.relative_to(root).as_posix(), "chars": st.st_size, "mtime": st.st_mtime}
                    for p in project_files(root) if p.is_file() for st in [p.stat()]])
            if url.path == "/trash":  # files moved to the project's trash, newest first
                root = workspace(q.get("project", ""))
                t = root / ".trash" if root else None
                out = []
                if t and t.is_dir():
                    for stamp in sorted(t.iterdir(), reverse=True):
                        for p in (sorted(stamp.rglob("*")) if stamp.is_dir() else []):
                            if p.is_file():
                                out.append({"id": stamp.name, "path": p.relative_to(stamp).as_posix(), "chars": p.stat().st_size,
                                            "trashed": stamp.stat().st_mtime})
                return self._json(out)
            if url.path == "/raw":  # an image or PDF shown in the page: sandboxed so nothing in it can run as the app
                f = in_workspace(q.get("project", ""), q.get("path", ""))
                ctype = RAW_TYPES.get(f.suffix.lower()) if f else None
                if not f or not f.is_file() or not ctype:
                    return self._send(404 if not f or not f.is_file() else 415, "not previewable")
                safe = [("X-Content-Type-Options", "nosniff"), ("Content-Disposition", "inline")]
                if ctype != "application/pdf":  # images (SVG can carry script) are sandboxed; Chrome won't show a PDF that is
                    safe.append(("Content-Security-Policy", "sandbox; default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'"))
                return self._send(200, f.read_bytes(), ctype, safe)
            if url.path in ("/file", "/download"):
                f = in_workspace(q.get("project", ""), q.get("path", ""))
                if not f or not f.is_file():
                    return self._send(404, "not found")
                if url.path == "/file":
                    return self._send(200, f.read_text(errors="replace"))
                return self._send(200, f.read_bytes(), "application/octet-stream",
                                  [("Content-Disposition", f"attachment; filename*=UTF-8''{quote(f.name)}")])
            if url.path == "/zip":
                root = workspace(q.get("project", ""))
                if not root or not root.exists():
                    return self._send(404, "no files yet")
                buf = io.BytesIO()
                want = set(filter(None, q.get("paths", "").split("|")))  # a chosen few, or everything
                with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                    for p in project_files(root):
                        rel = p.relative_to(root).as_posix()
                        if p.is_file() and (not want or rel in want):
                            z.write(p, f"{root.name}/{rel}")
                return self._send(200, buf.getvalue(), "application/zip",
                                  [("Content-Disposition", f"attachment; filename*=UTF-8''{quote(root.name)}.zip")])
            self.send_error(404)

        def _stream(self, run_id, after):
            """Send the run's saved events after `after`, then follow live ones until the run is no longer active."""
            if not store.get(run_id):
                return self._send(404, "unknown run")
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()  # HTTP/1.0: the stream ends when the connection closes
            last, idle, caught_up = after, 0.0, False
            try:
                while True:
                    status = store.get(run_id)["status"]  # read status before events, so none are missed
                    evs = store.events(run_id, last)
                    for seq, ev in evs:
                        self.wfile.write((json.dumps(ev | {"seq": seq}) + "\n").encode())
                        last = seq
                    if evs:
                        self.wfile.flush()
                        idle = 0.0
                        continue
                    if not caught_up:  # the saved history is all sent: the page draws once, at the latest state
                        caught_up = True
                        self.wfile.write(b'{"type": "caught_up"}\n')
                        self.wfile.flush()
                    if status not in ACTIVE:
                        return
                    time.sleep(0.4)  # ponytail: polling the db; a condition variable if this ever matters
                    idle += 0.4
                    if idle >= 15:  # a closed page shows up as a failed write; the run itself carries on
                        self.wfile.write(b'{"type": "ping"}\n')
                        self.wfile.flush()
                        idle = 0.0
            except (BrokenPipeError, ConnectionResetError):
                return

        def do_POST(self):
            if not self._local():
                return
            d = self._body()
            if readonly() and self.path in ("/run", "/resume", "/reopen", "/stop", "/approve", "/save", "/file", "/settings", "/design", "/projects", "/upload", "/fs", "/catalog", "/mcpkey"):
                return self._send(403, "This is a read-only preview: nothing runs, stops, gets approved or saved here.")
            if self.path == "/settings":
                if not gateway:
                    return self._send(409, "Keys are managed outside the app (AGENTIC_OS_GATEWAY_URL is set).")
                try:
                    gateway.save(d.get("keys") or {}, d.get("provider"), d.get("labels"), d.get("order"), d.get("switch"), d.get("spread"))
                except ValueError as e:
                    return self._send(400, str(e))
                return self._json(gateway.state())
            if self.path == "/design":
                idea = (d.get("idea") or "").strip()
                try:  # requirement documents go to uploads/super-<time>/ beside the team files
                    files = self._save_uploads(d, {"project": "super"})
                except ValueError as e:
                    return self._send(400, str(e))
                if len(idea) < 10 and not files:
                    return self._send(400, "Describe the idea (a sentence or two) or attach a requirements document, "
                                           "then design a team for it.")
                if files:
                    names = ", ".join(Path(f).name for f in files)
                    idea = (idea + "\n\n" if idea else "Build what the attached requirements describe.\n\n") + \
                        f"Requirements attached: {names}"
                job = f"d{int(time.time() * 1000)}"
                designs[job] = {"status": "running", "text": "Starting the team designer…"}
                from agentic_os import team_builder
                options = team_builder.clean_options(d.get("options"))
                designs[job]["options"] = options
                threading.Thread(target=design_job, args=(job, idea[:4000], d.get("model_mode"), files, options),
                                 daemon=True).start()
                return self._json({"job": job})
            if self.path == "/projects":
                name = (d.get("name") or "").strip()
                if not name or len(name) > 80:
                    return self._send(400, "Give the project a name (up to 80 characters).")
                store.save_project(name, (d.get("topic") or "").strip() or None)
                if d.get("folder"):
                    try:
                        choose_folder(name, d.get("folder"))
                    except ValueError as e:
                        return self._send(400, str(e))
                return self._json({"name": name, "folder": store.project_folder(name)})
            if self.path == "/run":
                try:
                    run_cfg = yaml.safe_load(d["yaml"]) or {}
                except yaml.YAMLError as e:
                    return self._send(400, f"YAML error: {e}")
                if d.get("workflow"):
                    from agentic_os import workflows
                    if not workflows.get(d["workflow"]):
                        return self._send(400, f"No workflow called {d['workflow']}.")
                if runner.busy():  # one that only waits for your approval steps aside
                    return self._send(409, "Another run is working right now. Stop it first, or wait until it reaches your approval.")
                try:
                    folder = choose_folder(d.get("project"), d.get("folder"))
                except ValueError as e:
                    return self._send(400, str(e))
                try:
                    files = self._save_uploads(d, run_cfg)
                except ValueError as e:
                    return self._send(400, str(e))
                opts = {"topic": d.get("topic") or None, "project": d.get("project"),
                        "only_departments": d.get("departments"), "lite": bool(d.get("lite")),
                        "model_mode": d.get("model_mode")}
                if folder:
                    opts["folder"] = folder
                if d.get("workflow"):
                    opts["workflow"] = d["workflow"]
                if files:
                    opts["attachments"] = files
                run_id = store.new_run(d["yaml"], opts)
                if not runner.start(run_id):
                    store.set(run_id, status="failed", error="another run is active")
                    return self._send(409, "Another run is working right now. Stop it first, or wait until it reaches your approval.")
                return self._json({"run": run_id})
            if self.path == "/resume":
                row = store.get(d.get("run", ""))
                if not row:
                    return self._send(404, "unknown run")
                if row["status"] in ACTIVE or row["status"] == "approved":
                    return self._send(409, f"This run is {row['status']}; nothing to resume.")
                if not runner.start(row["id"], resume=True):
                    return self._send(409, "Another run is working right now. Stop it first, or wait until it reaches your approval.")
                return self._json({"run": row["id"]})
            if self.path == "/reopen":  # a change request for a run you already approved
                row, feedback = store.get(d.get("run", "")), (d.get("feedback") or "").strip()
                if not row:
                    return self._send(404, "unknown run")
                if row["status"] != "approved":
                    return self._send(409, f"This run is {row['status']}: use the approval bar or Resume instead.")
                if not feedback and not d.get("files"):
                    return self._send(400, "Say what should change.")
                if runner.busy():
                    return self._send(409, "Another run is working right now. Stop it first, or wait until it reaches your approval.")
                try:
                    files = self._change_files(d, row)
                except ValueError as e:
                    return self._send(400, str(e))
                if not runner.reopen(row["id"], feedback or CHANGE_DEFAULT, files):
                    return self._send(409, "Another run is working right now. Stop it first, or wait until it reaches your approval.")
                return self._json({"run": row["id"]})
            if self.path == "/stop":
                if runner.stop(d.get("run")):
                    return self._send(200, "ok")
                row = store.get(d.get("run") or "")
                if row and row["status"] == "awaiting_approval":  # parked: nothing to wake, just stop it
                    store.add_event(row["id"], {"type": "stopped", "text": "Stopped. Resume to continue from the last checkpoint."})
                    store.set(row["id"], status="stopped")
                    return self._send(200, "ok")
                return self._send(409, "That run isn't active.")
            if self.path == "/approve":
                args = (d.get("run"), bool(d.get("approved")), (d.get("feedback") or "").strip())
                files = []
                if d.get("files") and not args[1]:  # files go with a change request, never with an approval
                    row = store.get(args[0] or "")
                    if not row or row["status"] != "awaiting_approval":
                        return self._send(409, "Nothing is waiting for approval.")
                    try:
                        files = self._change_files(d, row)
                    except ValueError as e:
                        return self._send(400, str(e))
                    args = (args[0], False, args[2] or CHANGE_DEFAULT)
                err = runner.approve(*args, files) if runner.run_id == args[0] else runner.decide_parked(*args, files)
                if err:
                    return self._send(409 if err.startswith("Nothing") else 400, err)
                return self._send(200, "ok")
            if self.path == "/mcpkey":  # an MCP server's key from Settings: saved with the API keys, never sent back
                from agentic_os import mcp_servers, settings as _keys
                allowed = {k for r in store.catalog("mcp") for k in r["data"].get("env", [])} | {k for c in mcp_servers.CATALOG.values() for k in c.get("env", [])}
                try:
                    on = _keys.save_mcp_key(d.get("name"), d.get("value"), allowed, gateway.keys_path if gateway else None)
                except ValueError as e:
                    return self._send(400, str(e))
                return self._json({"name": d.get("name"), "set": on, "stored": _keys.keys_where(gateway.keys_path if gateway else None)})
            if self.path == "/catalog":  # add a skill, an agent profile or an MCP server from the Settings page
                from agentic_os import mcp_servers, talent
                try:
                    kind = d.get("kind")
                    if kind == "skill":
                        return self._json(talent.add_skill(d.get("name"), d.get("description"), d.get("body")))
                    if kind == "agent":
                        return self._json(talent.add_agent(d.get("name"), d.get("role"), d.get("department"), d.get("description"),
                                                           d.get("skills"), d.get("instructions")))
                    if kind == "mcp":
                        return self._json(mcp_servers.add_custom(d.get("name"), d.get("about"), d.get("command"), d.get("url"), d.get("env")))
                    if kind == "workflow":
                        from agentic_os import workflows
                        return self._json(workflows.add(d.get("name"), d.get("about"), d.get("steps")))
                except ValueError as e:
                    return self._send(400, str(e))
                return self._send(400, "Add a skill, an agent, an MCP server or a workflow.")
            if self.path == "/upload":  # one file into the project folder: type, size, duplicate and path checked
                root = workspace(d.get("project", ""))
                if not root:
                    return self._send(400, "This team has no project folder.")
                name = attachments.safe_name(d.get("name"))
                ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
                if ext not in UPLOAD_EXT:
                    return self._send(415, f"{name}: this file type isn't accepted.")
                folder = (d.get("folder") or "").strip("/")
                f = in_workspace(d.get("project", ""), f"{folder}/{name}" if folder else name)
                if not f or f.relative_to(root).parts[0] == ".trash":
                    return self._send(400, "That folder is outside the project.")
                try:
                    data = base64.b64decode(d.get("data") or "", validate=True)
                except ValueError:
                    return self._send(400, f"{name}: the file didn't arrive intact; try again.")
                if len(data) > UPLOAD_MAX:
                    return self._send(413, f"{name}: larger than {UPLOAD_MAX >> 20} MB.")
                if f.exists() and not d.get("overwrite"):
                    return self._json({"exists": True, "path": f.relative_to(root).as_posix(), "chars": f.stat().st_size}, 409)
                root.mkdir(parents=True, exist_ok=True)
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(data)
                return self._json({"path": f.relative_to(root).as_posix(), "chars": len(data)})
            if self.path == "/fs":  # folder, rename, move, copy, trash and restore; never outside the project, never a hard delete
                proj, op = d.get("project", ""), d.get("op")
                root = workspace(proj)
                if not root or not root.exists():
                    return self._send(400, "This project has no folder yet.")
                src = in_workspace(proj, d.get("path", "")) if d.get("path") else None
                dst = in_workspace(proj, d.get("to", "")) if d.get("to") else None
                inside = lambda p: p is not None and p != root and p.relative_to(root).parts[0] != ".trash"
                if op == "mkdir":
                    if not inside(dst) or dst.exists():
                        return self._send(400, "That folder exists already or is outside the project.")
                    dst.mkdir(parents=True)
                    return self._json({"ok": True})
                if op in ("rename", "move", "copy"):
                    if not inside(src) or not src.exists() or not inside(dst):
                        return self._send(400, "Pick a file or folder inside the project, and a place inside it.")
                    if dst.exists():
                        return self._send(409, f"{dst.relative_to(root).as_posix()} exists already.")
                    if src.is_dir() and dst.is_relative_to(src):
                        return self._send(400, "A folder can't go inside itself.")
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    (shutil.copytree if src.is_dir() else shutil.copy2)(src, dst) if op == "copy" else src.rename(dst)
                    return self._json({"ok": True})
                if op == "trash":
                    if not inside(src) or not src.exists():
                        return self._send(400, "Pick a file or folder inside the project.")
                    stamp = root / ".trash" / (time.strftime("%Y%m%d-%H%M%S-") + f"{time.time_ns() % 10**6:06d}")
                    target = stamp / src.relative_to(root)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    src.rename(target)
                    return self._json({"ok": True, "id": stamp.name})
                if op == "restore":
                    sid = d.get("id", "")
                    t = (root / ".trash" / sid / d.get("path", "")).resolve() if sid and d.get("path") else None
                    if not t or not t.is_relative_to(root / ".trash" / sid) or not t.exists():
                        return self._send(404, "Not in the trash.")
                    back = root / d["path"]
                    if not back.resolve().is_relative_to(root):
                        return self._send(400, "That place is outside the project.")
                    if back.exists():
                        return self._send(409, f"{d['path']} exists again: rename or move it first.")
                    back.parent.mkdir(parents=True, exist_ok=True)
                    t.rename(back)
                    return self._json({"ok": True})
                return self._send(400, "Unknown file operation.")
            if self.path == "/file":
                f = in_workspace(d.get("project", ""), d.get("path", ""))
                if not f or not f.is_file():
                    return self._send(404, "Only existing project files can be edited.")
                f.write_text(d.get("content", ""))
                return self._json({"path": d["path"], "chars": f.stat().st_size})
            if self.path == "/save":
                try:
                    cfg = config(yaml_path, d["yaml"])
                except yaml.YAMLError as e:
                    return self._send(400, f"YAML error: {e}")
                save_team(team_path(d.get("file")).name, d["yaml"])
                return self._json(cfg)
            self.send_error(404)

    Handler.runner, Handler.store, Handler.gateway = runner, store, gateway  # for tests
    return Handler


def serve(yaml_path="agents.yaml", port=8000, open_browser=True):
    # Localhost only: the page can run tools.py, write files, overwrite the YAML file and set API keys.
    from agentic_os.settings import Gateway
    gateway = None
    store = open_store(yaml_path)
    keep_providers(store, Path(yaml_path).resolve().parent)  # before the gateway reads its models
    if not os.environ.get("AGENTIC_OS_GATEWAY_URL"):  # set = you run your own gateway; keys stay yours to manage
        gateway = Gateway(Path(yaml_path).resolve().parent)
        gateway.load()
        gateway.start()
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(yaml_path, store=store, gateway=gateway))
    url = f"http://127.0.0.1:{srv.server_port}"
    print(f"agentic-os UI on {url}  (Ctrl+C to stop; runs and memory are saved in agentic-os.db)")
    if open_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if gateway:
            gateway.stop()
    return srv
