"""Run checkpoints in a local SQLite file: run settings and status, the event log,
each agent's memory, and finished task outputs. Enough to replay a run in the UI and resume it."""
import json
import sqlite3
import threading
import time
import uuid

ACTIVE = ("running", "awaiting_approval")


class Store:
    def __init__(self, path, secret=None):
        """secret: bytes from the database key file (vault.load_secret()); with it, the catalog, team YAMLs and
        providers.yaml are encrypted at rest. A database that has been encrypted won't open without its key."""
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock, self.db:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, created REAL, updated REAL, status TEXT,
                    yaml TEXT, options TEXT, final TEXT, error TEXT, pending_result TEXT);
                CREATE TABLE IF NOT EXISTS events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, ts REAL, data TEXT);
                CREATE INDEX IF NOT EXISTS events_run ON events (run_id, seq);
                CREATE TABLE IF NOT EXISTS memory (
                    run_id TEXT, agent TEXT, history TEXT, PRIMARY KEY (run_id, agent));
                CREATE TABLE IF NOT EXISTS task_outputs (
                    run_id TEXT, task TEXT, output TEXT, PRIMARY KEY (run_id, task));
                CREATE TABLE IF NOT EXISTS projects (
                    name TEXT PRIMARY KEY, topic TEXT, created REAL, updated REAL);
                CREATE TABLE IF NOT EXISTS teams (
                    file TEXT PRIMARY KEY, yaml TEXT, source TEXT, created REAL, updated REAL);
                CREATE TABLE IF NOT EXISTS config (
                    name TEXT PRIMARY KEY, text TEXT, source TEXT, created REAL, updated REAL);
                CREATE TABLE IF NOT EXISTS catalog (
                    kind TEXT, name TEXT, source TEXT, data TEXT, body TEXT, created REAL, updated REAL,
                    PRIMARY KEY (kind, name));
                CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
            """)
            if "folder" not in {r[1] for r in self.db.execute("PRAGMA table_info(projects)")}:
                self.db.execute("ALTER TABLE projects ADD COLUMN folder TEXT")  # an output folder you chose, else NULL
            # projects that only exist in older runs
            self.db.execute("""INSERT OR IGNORE INTO projects (name, topic, created, updated)
                               SELECT COALESCE(json_extract(options, '$.project'), ''), json_extract(options, '$.topic'),
                                      MIN(created), MAX(updated) FROM runs GROUP BY 1""")
        self.vault = None
        self._cat = None  # the catalog, opened once and kept in memory until it changes
        self._open_vault(secret)

    # encryption at rest (vault.py): seal on write, open on read; plain text when no key is set
    SEALED = (("catalog", ("data", "body"), ("kind", "name")), ("teams", ("yaml",), ("file",)), ("config", ("text",), ("name",)))

    def _open_vault(self, secret):
        from agentic_os import vault
        meta = {r["k"]: r["v"] for r in self._all("SELECT k, v FROM meta")}
        if secret is None:
            if "vault_check" in meta:
                raise ValueError("This database is encrypted: set AGENTIC_OS_DB_KEY_FILE to the file that holds its key.")
            return
        import base64
        import os
        salt = base64.b64decode(meta["vault_salt"]) if "vault_salt" in meta else os.urandom(16)
        v = vault.Vault(secret, salt)
        if "vault_check" in meta:
            try:
                if v.open(meta["vault_check"]) != vault.CHECK:
                    raise ValueError
            except Exception:
                raise ValueError("The database key doesn't match the one this database was encrypted with.") from None
        self.vault = v
        with self.lock, self.db:
            if "vault_check" not in meta:
                self.db.execute("INSERT OR REPLACE INTO meta VALUES ('vault_salt', ?)", (base64.b64encode(salt).decode(),))
                self.db.execute("INSERT OR REPLACE INTO meta VALUES ('vault_check', ?)", (v.seal(vault.CHECK),))
            for table, cols, keys in self.SEALED:  # seal what is still plain (a first start with the key, or old rows)
                for r in self.db.execute(f"SELECT {', '.join(keys + cols)} FROM {table}").fetchall():
                    plain = [c for c in cols if r[c] is not None and not vault.sealed(r[c])]
                    if plain:
                        self.db.execute(f"UPDATE {table} SET {', '.join(c + ' = ?' for c in plain)} WHERE {' AND '.join(k + ' = ?' for k in keys)}",
                                        [v.seal(r[c]) for c in plain] + [r[k] for k in keys])

    def _seal(self, text):
        return self.vault.seal(text) if self.vault else text

    def _open(self, value):
        return self.vault.open(value) if self.vault else value

    def encrypted(self):
        return self.vault is not None

    def _exec(self, sql, args=()):
        with self.lock, self.db:
            return self.db.execute(sql, args)

    def _all(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    # team files (the company YAMLs): kept here; files on disk are only taken in (the bundled ones, or edits made there)
    def sync_teams(self, files):
        """files: [(name, text, mtime)] from disk. A team not here yet is added; one whose file changed on disk after
        it was last saved here takes the file's text (an edit made outside the app); otherwise the database wins."""
        now = time.time()
        have = {r["file"]: {"yaml": self._open(r["yaml"]), "updated": r["updated"]} for r in self._all("SELECT file, yaml, updated FROM teams")}
        with self.lock, self.db:
            for name, text, mtime in files:
                row = have.get(name)
                if row is None:
                    self.db.execute("INSERT INTO teams VALUES (?,?,?,?,?)", (name, self._seal(text), "file", mtime, mtime))
                elif mtime > (row["updated"] or 0) + 1 and text != row["yaml"]:
                    self.db.execute("UPDATE teams SET yaml = ?, source = 'file', updated = ? WHERE file = ?", (self._seal(text), now, name))

    def teams(self):
        return [dict(r) | {"yaml": self._open(r["yaml"])} for r in self._all("SELECT * FROM teams ORDER BY file")]

    def team(self, name):
        r = self._all("SELECT yaml FROM teams WHERE file = ?", (name,))
        return self._open(r[0]["yaml"]) if r else None

    def save_team(self, name, text, source="you"):
        now = time.time()
        self._exec("""INSERT INTO teams VALUES (?,?,?,?,?) ON CONFLICT(file) DO UPDATE SET yaml = excluded.yaml,
                      source = excluded.source, updated = excluded.updated""", (name, self._seal(text), source, now, now))

    # settings files (providers.yaml): kept here like the teams, with the same rule for edits made on disk
    def sync_config(self, name, text, mtime):
        """A settings file from disk: added if new; taken in if the file changed after it was last saved here."""
        now = time.time()
        row = (self._all("SELECT text, updated FROM config WHERE name = ?", (name,)) or [None])[0]
        if row is None:
            self._exec("INSERT INTO config VALUES (?,?,?,?,?)", (name, self._seal(text), "file", mtime, mtime))
        elif mtime > (row["updated"] or 0) + 1 and text != self._open(row["text"]):
            self._exec("UPDATE config SET text = ?, source = 'file', updated = ? WHERE name = ?", (self._seal(text), now, name))

    def config(self, name):
        r = self._all("SELECT text FROM config WHERE name = ?", (name,))
        return self._open(r[0]["text"]) if r else None

    def save_config(self, name, text, source="you"):
        now = time.time()
        self._exec("""INSERT INTO config VALUES (?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET text = excluded.text,
                      source = excluded.source, updated = excluded.updated""", (name, self._seal(text), source, now, now))

    # the catalog: skills, agent profiles and MCP servers the app knows; seeded from the bundled files, then added to
    def seed_catalog(self, entries):
        """Add the entries not in the table yet (by kind and name); ones already there, and added ones, are kept."""
        now = time.time()
        have = {(r["kind"], r["name"]) for r in self._all("SELECT kind, name FROM catalog")}
        new = [e for e in entries if (e["kind"], e["name"]) not in have]  # only these are sealed
        self._cat = None
        with self.lock, self.db:
            self.db.executemany("INSERT OR IGNORE INTO catalog VALUES (?,?,?,?,?,?,?)",
                                [(e["kind"], e["name"], e.get("source", "ours"), self._seal(json.dumps(e.get("data") or {})), self._seal(e.get("body") or ""), now, now)
                                 for e in new])

    def catalog(self, kind=None):
        if self._cat is None:
            rows = self._all("SELECT * FROM catalog ORDER BY kind, name")
            self._cat = [{"kind": r["kind"], "name": r["name"], "source": r["source"], "data": json.loads(self._open(r["data"]) or "{}"), "body": self._open(r["body"]),
                          "created": r["created"], "updated": r["updated"]} for r in rows]
        return [dict(r, data=json.loads(json.dumps(r["data"]))) for r in self._cat if not kind or r["kind"] == kind]  # copies: callers may change them

    def add_catalog(self, kind, name, data, body="", source="you"):
        """A new entry; ValueError if one with that kind and name exists."""
        now = time.time()
        self._cat = None
        try:
            self._exec("INSERT INTO catalog VALUES (?,?,?,?,?,?,?)", (kind, name, source, self._seal(json.dumps(data)), self._seal(body or ""), now, now))
        except sqlite3.IntegrityError:
            raise ValueError(f"{name} exists already.")

    def save_project(self, name, topic=None):
        """Create a project, or update its idea. name '' holds runs of teams without a project folder."""
        now = time.time()
        self._exec("""INSERT INTO projects (name, topic, created, updated) VALUES (?,?,?,?)
                      ON CONFLICT(name) DO UPDATE SET topic = COALESCE(excluded.topic, topic), updated = excluded.updated""",
                   (name or "", topic, now, now))

    def project_folder(self, name):
        row = self._all("SELECT folder FROM projects WHERE name = ?", (name or "",))
        return row[0]["folder"] if row and row[0]["folder"] else None

    def set_project_folder(self, name, folder):
        self.save_project(name)
        self._exec("UPDATE projects SET folder = ? WHERE name = ?", (str(folder), name or ""))

    def projects(self):
        """Every project with its most recently active run and that run's task counts, most recently active first."""
        out = []
        for p in self._all("SELECT * FROM projects ORDER BY updated DESC"):
            runs = self._all("""SELECT id, status, error, created, updated FROM runs
                                WHERE COALESCE(json_extract(options, '$.project'), '') = ? ORDER BY updated DESC""",
                             (p["name"],))
            latest = dict(runs[0]) if runs else None
            if latest:  # ponytail: counts read the latest run's events; cache them if runs get huge
                latest |= self.task_counts(latest["id"])
            out.append(dict(p) | {"runs": len(runs), "latest": latest,
                                  "updated": max([p["updated"]] + [r["updated"] for r in runs])})
        return sorted(out, key=lambda p: -p["updated"])

    def run_stats(self, rid):
        """One pass over a run's events: tokens and model calls by model, agents, task outcomes by agent and
        department, files, approval rounds and decisions, stops and resumes (the run's checkpoints), and per-day
        series, for the Runs, Projects and Summary pages."""
        models, agents, depts, days, files, marks = {}, {}, {}, {}, set(), []
        started, outcome, first, last, seq = {}, {}, None, None, 0
        day = lambda ts: time.strftime("%Y-%m-%d", time.localtime(ts))
        for s, ev in self.events(rid):
            seq, ts, kind = s, ev.get("ts"), ev.get("type")
            if ts:  # the span runs from the first task (one event with a wrong clock can't stretch it back)
                if kind == "start":
                    first = ts if first is None else min(first, ts)
                last = ts if last is None else max(last, ts)
            if kind == "tokens":
                m = models.setdefault(ev.get("model") or "unknown", {"calls": 0, "input": 0, "output": 0})
                m["calls"] += 1; m["input"] += ev.get("input") or 0; m["output"] += ev.get("output") or 0
                if ts:
                    d = days.setdefault(day(ts), {"done": 0, "failed": 0, "tokens": 0, "started": 0})
                    d["tokens"] += (ev.get("input") or 0) + (ev.get("output") or 0)
            elif kind == "start":
                started[ev["id"]] = (ev.get("agent") or "?", ev.get("department") or "Leadership", ts)
                if ts:
                    days.setdefault(day(ts), {"done": 0, "failed": 0, "tokens": 0, "started": 0})["started"] += 1
            elif kind == "done" and ev.get("id") in started:
                res = "done" if not ev.get("error") else "stopped" if (ev.get("text") or "").startswith("Stopped") else "failed"
                outcome[ev["id"]] = (res, ts)
            elif kind == "file":
                files.add(ev.get("path"))
            elif kind in ("approval", "decision", "interrupted", "resumed", "stopped", "error", "final"):
                marks.append({"seq": s, "ts": ts, "type": kind, "round": ev.get("round"), "approved": ev.get("approved"),
                              "text": (ev.get("feedback") or ev.get("text") or "")[:300]})
        for tid, (agent, dept, ts0) in started.items():
            res, ts1 = outcome.get(tid, ("working", None))
            for book, key in ((agents, agent), (depts, dept)):
                b = book.setdefault(key, {"tasks": 0, "done": 0, "failed": 0, "stopped": 0, "busy": 0.0})
                b["tasks"] += 1
                if res in b:
                    b[res] += 1
                if ts0 and ts1:
                    b["busy"] += max(0.0, ts1 - ts0)
            if res in ("done", "failed") and ts1:
                days.setdefault(day(ts1), {"done": 0, "failed": 0, "tokens": 0, "started": 0})[res] += 1
        n = {r: sum(1 for x, _ in outcome.values() if x == r) for r in ("done", "failed", "stopped")}
        return {"run": rid, "seq": seq, "first": first, "last": last, "tasks": len(started), **n,
                "working": len(started) - sum(n.values()), "models": models, "agents": agents, "departments": depts,
                "days": days, "files": len(files), "checkpoints": marks,
                "tokens": sum(m["input"] + m["output"] for m in models.values())}

    def task_counts(self, rid):
        """How the run's tasks (one per agent hand-off) stand: done, failed, working, and stopped (halted by Stop;
        a resume starts them again as new tasks, so they're left out of the total)."""
        started, finished, failed, stopped = set(), set(), set(), set()
        for _, ev in self.events(rid):
            if ev["type"] == "start":
                started.add(ev["id"])
            elif ev["type"] == "done":
                bucket = finished if not ev.get("error") else \
                    stopped if (ev.get("text") or "").startswith("Stopped") else failed
                bucket.add(ev["id"])
        failed -= finished
        stopped -= finished | failed
        live = started - stopped
        return {"total": len(live), "done": len(finished), "failed": len(failed), "stopped": len(stopped),
                "working": len(live - finished - failed)}

    def new_run(self, yaml_text, options):
        rid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
        now = time.time()
        self.save_project(options.get("project") or "", options.get("topic"))
        self._exec("INSERT INTO runs (id, created, updated, status, yaml, options) VALUES (?,?,?,?,?,?)",
                   (rid, now, now, "running", yaml_text, json.dumps(options)))
        return rid

    def get(self, rid):
        rows = self._all("SELECT * FROM runs WHERE id = ?", (rid,))
        return dict(rows[0]) if rows else None

    def set(self, rid, **fields):
        cols = ", ".join(f"{k} = ?" for k in fields)
        self._exec(f"UPDATE runs SET {cols}, updated = ? WHERE id = ?", (*fields.values(), time.time(), rid))

    def add_event(self, rid, ev):
        ts = ev.setdefault("ts", time.time())
        return self._exec("INSERT INTO events (run_id, ts, data) VALUES (?,?,?)", (rid, ts, json.dumps(ev))).lastrowid

    def events(self, rid, after=0):
        return [(r["seq"], json.loads(r["data"])) for r in
                self._all("SELECT seq, data FROM events WHERE run_id = ? AND seq > ? ORDER BY seq", (rid, after))]

    def save_memory(self, rid, agent, history):
        self._exec("INSERT OR REPLACE INTO memory VALUES (?,?,?)", (rid, agent, json.dumps(history)))

    def memory(self, rid):
        return {r["agent"]: json.loads(r["history"]) for r in self._all("SELECT * FROM memory WHERE run_id = ?", (rid,))}

    def memory_of(self, rid, agent):
        """One agent's saved conversation in a run (the Agents page's Memory tab), [] if none."""
        r = self._all("SELECT history FROM memory WHERE run_id = ? AND agent = ?", (rid, agent))
        return json.loads(r[0]["history"]) if r else []

    def save_task_output(self, rid, task, output):
        self._exec("INSERT OR REPLACE INTO task_outputs VALUES (?,?,?)", (rid, task, output))

    def task_outputs(self, rid):
        return {r["task"]: r["output"] for r in self._all("SELECT * FROM task_outputs WHERE run_id = ?", (rid,))}

    def runs(self, limit=50, project=None):
        where, args = ("WHERE COALESCE(json_extract(r.options, '$.project'), '') = ?", (project,)) \
            if project is not None else ("", ())
        rows = self._all(f"""SELECT r.id, r.created, r.updated, r.status, r.options, r.error,
                                   (SELECT COUNT(*) FROM events e WHERE e.run_id = r.id AND e.data LIKE '{{"type": "start"%') AS tasks
                            FROM runs r {where} ORDER BY r.created DESC LIMIT ?""", (*args, limit))
        return [dict(r) | {"options": json.loads(r["options"])} for r in rows]

    def mark_interrupted(self):
        """Runs that were working when the server stopped can't still be running: mark them resumable.
        A run waiting for your approval with its result saved stays waiting: approve it or ask for changes as before."""
        for r in self._all("SELECT id FROM runs WHERE status = 'running' OR (status = 'awaiting_approval' "
                           "AND (pending_result IS NULL OR pending_result = ''))"):
            self.add_event(r["id"], {"type": "interrupted", "text": "The server stopped while this run was active."})
            self.set(r["id"], status="interrupted")
