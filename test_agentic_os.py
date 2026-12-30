"""Offline check: a fake client stands in for the API. Run: python3 test_agentic_os.py"""
import json
import re
import shutil
import tempfile
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace as NS

import os
import sys
os.environ["AGENTIC_OS_MCP"] = "0"  # team YAMLs turn on MCP servers; the offline checks never start them
os.environ["AGENTIC_OS_PROVIDER"] = "claude"  # these checks were written for Claude tiers; NVIDIA default tested below
import httpx2 as httpx

import agentic_os
from agentic_os import Agent, Agents, Task, from_yaml

calls = []
gate = {"agent": None, "hit": threading.Event(), "open": threading.Event()}
meet = {"names": set(), "barrier": None}  # these agents must be running at the same moment


def fake_runner(**kw):
    """Acts like the model: every manager delegates to its whole team once; anyone with
    write_file saves <their name>.md. Returns a short text reply."""
    calls.append(kw)
    name = re.match(r"You are (.+?), a ", kw["system"]).group(1)
    if name == gate["agent"]:  # simulate a slow call, so a test can stop the run mid-way
        gate["hit"].set()
        gate["open"].wait()
    if name in meet["names"]:
        meet["barrier"].wait()  # times out (BrokenBarrierError) unless they really run in parallel
    if "delegate_parallel" in [t.to_dict()["name"] for t in kw["tools"] if hasattr(t, "to_dict")] \
            and "PARALLEL" in kw["messages"][-1]["content"]:
        team = re.findall(r"ask_(\w+)", " ".join(t.to_dict()["name"] for t in kw["tools"] if hasattr(t, "to_dict")))
        tool = next(t for t in kw["tools"] if hasattr(t, "to_dict") and t.to_dict()["name"] == "delegate_parallel")
        out = tool.call({"assignments": [{"member": m.replace("_", " "), "task": "part"} for m in team]})
        return FakeRunner(NS(stop_reason="end_turn", stop_details=None, content=[NS(type="text", text=out)]))
    tools = {t.to_dict()["name"]: t for t in kw["tools"] if hasattr(t, "call")}
    outs = [t.call({"task": f"work from {name}"}) for n, t in tools.items() if n.startswith("ask_")]
    if "write_file" in tools:
        tools["write_file"].call({"path": f"{agentic_os.slug(name)}.md", "content": "x"})
    text = "FINAL:" + "|".join(outs) if outs else f"out({len(kw['messages'][-1]['content'])})"
    if "EMPTY_ON_HAIKU" in kw["messages"][-1]["content"] and "haiku" in kw["model"]:
        text = ""  # simulate a cheap model failing, to test escalation
    msg = NS(stop_reason="end_turn", stop_details=None, content=[NS(type="text", text=text)])
    return FakeRunner(msg)


class FakeRunner:  # iterates like the SDK's tool runner: one message per step
    def __init__(self, msg):
        self.msg = msg

    def __iter__(self):
        yield self.msg

    def close(self):
        pass


routes = []


def fake_parse(**kw):
    """Plays the router: the tier is whatever word appears in the task, default standard."""
    task = kw["messages"][0]["content"]
    routes.append(kw)
    if "ROUTER_DOWN" in task:
        raise RuntimeError("down")
    tier = next((t for t in ("simple", "complex") if f"[{t}]" in task), "standard")
    return NS(parsed_output=NS(tier=tier, reason=f"looks {tier}"))


agentic_os._client = NS(beta=NS(messages=NS(tool_runner=fake_runner)), messages=NS(parse=fake_parse))

# --- sequential: task 2 receives task 1 output as context
a, b = Agent("A", verbose=False), Agent("B", verbose=False)
t1, t2 = Task("first", agent=a), Task("second", agent=b)
res = Agents([a, b], [t1, t2]).start()
assert t1.output in calls[1]["messages"][-1]["content"], "context not passed"
assert res == t2.output and calls[0]["fallbacks"] == "default"
assert len(a.history) == 2  # memory kept

# --- parallel: tasks whose context is ready run together; a manager fans out with delegate_parallel
meet.update(names={"P1", "P2"}, barrier=threading.Barrier(2, timeout=5))
p1, p2, p3 = Agent("P1", verbose=False), Agent("P2", verbose=False), Agent("P3", verbose=False)
u1, u2 = Task("one", agent=p1), Task("two", agent=p2, context=[])
u3 = Task("three", agent=p3, context=[u1, u2])
assert Agents([p1, p2, p3], [u1, u2, u3]).start("go") == u3.output  # P1 and P2 met at the barrier
assert u1.output in calls[-1]["messages"][-1]["content"] and u2.output in calls[-1]["messages"][-1]["content"]
meet["barrier"] = threading.Barrier(2, timeout=5)
boss = Agents([p1, p2], process="hierarchical", verbose=False)
out = boss.start("PARALLEL please")
assert "## P1" in out and "## P2" in out
starts = []
agentic_os.on_event = lambda e: starts.append(e) if e["type"] == "start" else None
meet["barrier"] = threading.Barrier(2, timeout=5)
boss.start("PARALLEL again")
agentic_os.on_event = None
mgr = next(e for e in starts if e["agent"] == "Manager")
assert {e["agent"] for e in starts if e["parent"] == mgr["id"]} == {"P1", "P2"}  # nested under the manager
meet["names"] = set()

# --- account problems stop the run with a plain message (router included)
def broke(**kw):
    raise RuntimeError("400 Your credit balance is too low to access the Anthropic API")
agentic_os._client.messages.parse, saved = broke, agentic_os._client.messages.parse
try:
    Agent("Z", model=agentic_os.AUTO, verbose=False).start("hi")
    raise AssertionError("expected the billing error to stop the run")
except RuntimeError as e:
    assert "out of credit" in agentic_os.friendly_error(e)
agentic_os._client.messages.parse = saved

# --- generic hierarchical: manager gets one delegate tool per agent and they run
calls.clear()
res = Agents([Agent("Res One", verbose=False), Agent("W", verbose=False)], process="hierarchical",
             verbose=False).start("goal")
assert [t.to_dict()["name"] for t in calls[0]["tools"]] == ["ask_res_one", "ask_w", "delegate_parallel"]
assert res.startswith("FINAL:out(") and res.count("|") == 1

# --- yaml: roles, {topic}, builtin + tools.py tools, task context
team = from_yaml("examples/agents.yaml", topic="X", verbose=False)
r = team.agents[0]
assert "X" in r.goal and r.tools[0]["name"] == "web_search" and r.tools[1].to_dict()["name"] == "word_count"
assert [t.name for t in team.tasks] == ["research", "write"]
ag = from_yaml("examples/agency.yaml", verbose=False)
assert [c.name for c in ag.tasks[3].context] == ["brief", "research", "draft"]

# --- file tools stay inside their folder
tmp = Path(tempfile.mkdtemp())
import agentic_os.settings as _keys_mod
_keys_mod.KEYS_FILE = tmp / "test-keys.env"  # the tests never read or write your real keys file
w, rd, ls = (t.call for t in agentic_os.workspace_tools(tmp / "ws"))
assert w({"path": "docs/a.md", "content": "hi"}).startswith("saved") and rd({"path": "docs/a.md"}) == "hi"
assert w({"path": "../escape.md", "content": "x"}).startswith("error") and not (tmp / "escape.md").exists()
assert w({"path": "/etc/passwd2", "content": "x"}).startswith("error")
assert rd({"path": "../../etc/hosts"}).startswith("error") and ls({}) == "docs/a.md"

# --- company: 3 levels, events carry parent/depth, files land in the workspace
shutil.copy("examples/software_company.yaml", tmp / "co.yaml")
events = []
agentic_os.on_event = events.append
co = from_yaml(tmp / "co.yaml", verbose=False, project="Demo App", only_departments=["Engineering", "Legal"])
co.start()
agentic_os.on_event = None
starts = {e["id"]: e for e in events if e["type"] == "start"}
by_name = {e["agent"]: e for e in starts.values()}
assert set(by_name) == {"CEAO", "CTAO", "General Counsel", "Backend Dev", "Frontend Dev", "DevOps", "QA Engineer",
                        "Tech Writer", "Contracts Counsel", "Compliance Officer"}, set(by_name)
assert by_name["CEAO"]["depth"] == 0 and by_name["CTAO"]["depth"] == 1 and by_name["Backend Dev"]["depth"] == 2
assert starts[by_name["Backend Dev"]["parent"]]["agent"] == "CTAO"
assert starts[by_name["Contracts Counsel"]["parent"]]["agent"] == "General Counsel"
ws = tmp / "output" / "demo-app"
assert (ws / "backend-dev.md").exists() and (ws / "ceao.md").exists()
assert len([e for e in events if e["type"] == "done"]) == len(starts)

# --- smart model routing
events = []
agentic_os.on_event = events.append
calls.clear()
Agent("R", model="auto", verbose=False).start("[simple] list three colours")
assert calls[-1]["model"] == "claude-haiku-5-5" and calls[-1]["output_config"] == {"effort": "low"}
assert "fallbacks" not in calls[-1], "Haiku 5.5 has no server-side fallback"
assert routes[-1]["model"] == "claude-haiku-5-5" and routes[-1]["output_format"].__name__ == "_Route"
Agent("R", model="auto", verbose=False).start("[complex] design the system")
assert calls[-1]["model"] == "claude-opus-5-5" and calls[-1]["fallbacks"] == "default"
Agent("R", model="auto", verbose=False, min_tier="complex").start("[simple] tiny")
assert calls[-1]["model"] == "claude-opus-5-5"  # role minimum wins over the router
boss = Agent("Boss", model="auto", verbose=False, tools=[Agent("Kid", model="auto", verbose=False).as_tool()])
calls.clear(); boss.start("[simple] coordinate")
assert calls[0]["model"] == "claude-sonnet-5-5"  # managers never drop below standard
events.clear(); calls.clear()
Agent("R", model="auto", verbose=False).start("[simple] EMPTY_ON_HAIKU please")
assert [c["model"] for c in calls] == ["claude-haiku-5-5", "claude-sonnet-5-5"]
models = [e for e in events if e["type"] == "model"]
assert len(models) == 2 and models[1]["reason"].startswith("escalated from simple")
calls.clear(); Agent("R", model="auto", verbose=False).start("ROUTER_DOWN")
assert calls[-1]["model"] == "claude-opus-5-5"  # router failure -> strongest model
calls.clear(); Agent("R", model="claude-sonnet-5-5", verbose=False).start("[simple] fixed")
assert calls[-1]["model"] == "claude-sonnet-5-5" and "output_config" not in calls[-1]  # no routing when fixed
agentic_os.on_event = None
co_auto = from_yaml("examples/software_company.yaml", verbose=False)
assert all(a.model == "auto" for a in co_auto.agents)
assert next(a for a in co_auto.agents if a.name == "CEAO").min_tier == "complex"
co_mixed = from_yaml("examples/software_company.yaml", verbose=False, model_mode="mixed")
assert {a.name: a.model for a in co_mixed.agents}["Backend Dev"] == "claude-sonnet-5-5"
assert {a.name: a.model for a in co_mixed.agents}["CTAO"] == "claude-opus-5-5"

# --- approval loop in the framework: the agent that finished revises until approved
answers = iter([(False, "more detail"), (True, "")])
seen = []
appr = Agents([Agent("S", verbose=False)], approve=lambda r: (seen.append(r), next(answers))[1])
appr.start("x")
assert len(seen) == 2 and "more detail" in calls[-1]["messages"][-1]["content"]
assert len(appr.agents[0].history) == 4  # revision kept the earlier turn as context

# --- lite: no specialists; heads carry their team's instructions
lite = from_yaml(tmp / "co.yaml", verbose=False, lite=True)
_qa_extra = 1 if shutil.which("bwrap") else 0  # the end-of-round QA check still runs in lite mode
assert len(lite.agents) == 10 + _qa_extra and "Backend Dev:" in next(a for a in lite.agents if a.name == "CTAO").instructions
assert (lite.qa is not None) == bool(_qa_extra)

# --- QA checks once at the end of each round, before approval; failures go back to be fixed, then QA re-checks
if shutil.which("bwrap"):
    full = from_yaml(tmp / "co.yaml", verbose=False, project="Demo App")
    assert full.qa is not None and full.qa.name == "QA Engineer"
    cto = next(a for a in full.agents if a.name == "CTAO")
    assert not any(hasattr(t, "to_dict") and "QA" in t.to_dict()["name"] for t in cto.tools)  # no mid-run QA
    assert "before the client's approval" in cto.instructions
    assert any(hasattr(t, "to_dict") and t.to_dict()["name"] == "run_command" for t in full.qa.tools)
boss, qa = Agent("Boss", verbose=False), Agent("QA", verbose=False)
log, verdicts = [], iter(["2 failed\nQA: FAIL cargo test", "all green\n**QA: PASS**"])
boss.start = lambda p: log.append(("boss", p)) or ("fixed" if "QA ran every check" in p else "built")
qa.start = lambda p: log.append(("qa", p)) or next(verdicts)
asked = []
g = Agents([boss, qa], tasks=[Task("build", agent=boss)], qa=qa, approve=lambda r: (asked.append(r), (True, ""))[1])
g.start("x")
assert [w for w, _ in log] == ["boss", "qa", "boss", "qa"] and "cargo test" in log[2][1]
assert len(asked) == 1 and asked[0].startswith("fixed") and "QA check before approval: passed" in asked[0]
log.clear(); verdicts = iter(["QA: FAIL"] * 9); asked.clear()
g = Agents([boss, qa], tasks=[Task("build", agent=boss)], qa=qa, qa_fix_rounds=1,
           approve=lambda r: (asked.append(r), (True, ""))[1])
g.start("x")
assert [w for w, _ in log] == ["boss", "qa", "boss", "qa"] and "still failing" in asked[0]  # gives up, you decide
log.clear(); asked.clear(); verdicts = iter(["QA: PASS"] * 9)
g.start(result="saved draft")  # resumed while waiting for approval: already checked, straight to you
assert log == [] and asked == ["saved draft"]

# --- ui: page, background runs + /stream, approval, stop/resume, checkpoints, files
import time
from agentic_os.store import Store
from agentic_os.ui import make_handler

srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(tmp / "co.yaml"))
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}"
H = srv.RequestHandlerClass
page = urllib.request.urlopen(base + "/").read().decode()
assert "agentic-os" in page and '"Engineering"' in page and '"org"' in page and '"manages"' in page
post = lambda path, d: urllib.request.urlopen(urllib.request.Request(base + path, json.dumps(d).encode()))
get_json = lambda path: json.loads(urllib.request.urlopen(base + path).read())

# company switcher: team files beside the starting one; the page and /save follow the chosen one
(tmp / "agency.yaml").write_text("roles:\n  writer:\n    role: Writer\n    goal: write\n")
(tmp / "notes.yaml").write_text("just: data\n")  # no roles: not a team
assert '"teams"' in page and "agency.yaml" in urllib.request.urlopen(base + "/").read().decode()
agency_page = urllib.request.urlopen(base + "/?team=agency.yaml").read().decode()
assert '"file": "agency.yaml"' in agency_page and "notes.yaml" not in agency_page
assert '"file": "co.yaml"' in urllib.request.urlopen(base + "/?team=../etc/passwd").read().decode()
post("/save", {"yaml": "roles:\n  writer:\n    role: Editor\n    goal: edit\n", "file": "agency.yaml"})
# team files live in the database: saved only there (no file on disk), listed from it, and an edit made outside the app comes in
assert "role: Editor" in H.store.team("agency.yaml") and "role: Writer" in (tmp / "agency.yaml").read_text()  # the file on disk isn't written
assert {t["file"] for t in get_json("/teams")} >= {"co.yaml", "agency.yaml"} and "notes.yaml" not in {t["file"] for t in get_json("/teams")}
time.sleep(1.1); (tmp / "agency.yaml").write_text("roles:\n  writer:\n    role: Outside edit\n    goal: edit\n"); _t = time.time() + 5; os.utime(tmp / "agency.yaml", (_t, _t))
get_json("/teams"); assert "Outside edit" in H.store.team("agency.yaml")
os.utime(tmp / "agency.yaml", (time.time() - 60, time.time() - 60))  # an old file: the database's later save wins
post("/save", {"yaml": "roles:\n  writer:\n    role: Editor\n    goal: edit\n", "file": "agency.yaml"}); get_json("/teams")
assert "role: Editor" in H.store.team("agency.yaml") and "Outside edit" in (tmp / "agency.yaml").read_text() and "Editor" not in (tmp / "co.yaml").read_text()  # the file isn't written
(tmp / "agency.yaml").unlink(); (tmp / "notes.yaml").unlink()


def http_error(fn):
    try:
        fn()
    except urllib.error.HTTPError as e:
        return e.code
    raise AssertionError("expected an HTTP error")


def follow(run_id, on_approval):
    """Read /stream to the end like the page does, answering approvals."""
    evs = []
    for line in urllib.request.urlopen(f"{base}/stream?run={run_id}&after=0"):
        ev = json.loads(line)
        if ev["type"] in ("caught_up", "ping"):  # stream control lines, not run events
            continue
        evs.append(ev)
        if ev["type"] == "approval":
            on_approval(ev)
    return evs


assert http_error(lambda: post("/approve", {"run": "nope", "approved": True})) == 409
body = {"yaml": (tmp / "co.yaml").read_text(), "topic": "T", "project": "ui-test",
        "departments": ["HR"], "lite": False, "model_mode": "auto"}
run1 = json.loads(post("/run", body).read())["run"]


def answer(ev):  # play the human: ask for changes once, then approve
    if ev["round"] == 1:
        assert http_error(lambda: post("/approve", {"run": run1, "approved": False, "feedback": "  "})) == 400
        post("/approve", {"run": run1, "approved": False, "feedback": "cheaper please"})
    else:
        post("/approve", {"run": run1, "approved": True})


evs = follow(run1, answer)
types = [e["type"] for e in evs]
assert types.count("approval") == 2 and types[-1] == "final", types
assert [e["agent"] for e in evs if e["type"] == "start"] == ["CEAO", "HR Head", "Recruiter", "Payroll & Benefits Specialist"] * 2
revision = [e for e in evs if e["type"] == "start" and e["agent"] == "CEAO"][1]
assert "cheaper please" in revision["text"] and revision["depth"] == 0
assert [e["approved"] for e in evs if e["type"] == "decision"] == [False, True]
ceo_id = next(e for e in evs if e.get("agent") == "CEAO")["id"]
assert next(e for e in evs if e["type"] == "model" and e["id"] == ceo_id)["model"] == "claude-opus-5-5"  # min_tier
assert all("seq" in e and "ts" in e for e in evs)
_lines = [json.loads(x) for x in urllib.request.urlopen(f"{base}/stream?run={run1}&after=0")]
assert _lines[-1] == {"type": "caught_up"} and sum(x["type"] == "caught_up" for x in _lines) == 1  # history, then the marker
# checkpoints: status, memory per agent, replay after the fact
import base64
from agentic_os import team_builder as _tb
import yaml as _yaml
_dn = _tb.normalize(_yaml.safe_load((tmp / "co.yaml").read_text()) | {"project": "Groomers"}, "an idea")
# the design job: POST starts it in the background, GET reports progress, then the team with its page config
_saved_design = _tb.design
_seen = {}
_tb.design = lambda idea, folder, model_mode=None, status=None, brief="", options=None: (
    status("Designing…"), _seen.update(idea=idea, brief=brief, options=options), (_tb.dump(_dn, idea), _dn))[2]
def _design(body):
    job = json.loads(post("/design", body).read())["job"]
    for _ in range(50):
        st = get_json(f"/design?job={job}")
        if st["status"] != "running": break
        time.sleep(0.1)
    return st
try:
    assert http_error(lambda: post("/design", {"idea": "short"})) == 400
    _job = json.loads(post("/design", {"idea": "A booking app for dog groomers with SMS reminders"}).read())["job"]
    for _ in range(50):
        _st = get_json(f"/design?job={_job}")
        if _st["status"] != "running": break
        time.sleep(0.1)
    assert _st["status"] == "done" and _st["file"].endswith("_team.yaml") and _st["config"]["setup"]["roles"], _st
    assert any(t["file"] == _st["file"] for t in _st["config"]["teams"])  # joins the company switcher
    assert H.store.team(_st["file"]) and not (tmp / _st["file"]).exists()  # kept in the database only
    _page = urllib.request.urlopen(base + "/super").read().decode()
    assert "Design the team" in _page and "__CONFIG__" not in _page  # its own page
    assert all(x in _page for x in ('id="size"', 'id="depts"', 'id="comp"', 'id="mcp"', 'id="wfSel"', 'id="progCard"', "options")) and "<script" in _page  # options, progress, review
    _main = urllib.request.urlopen(base + "/").read().decode()
    assert "orgRing" in _main and "--phase" in _main and "prefers-reduced-motion" in _main  # org chart motion, phase-locked
    assert 'id="orgFx"' in _main and "function fly(" in _main and "fxNode(" in _main  # handoff / done / hire effects
    assert "const fmtDHMS" in _main and 'fmtDHMS(((runActive' in _main  # run time as days, hours, minutes, seconds
    assert 'n >= 1e9 ? (n / 1e9).toFixed(2) + "B"' in _main and ".kpi .v { white-space: nowrap" in _main and "pjCol" in _main  # card numbers fit; total cards and table headers sort
    assert 'data-st="teams"' in _main and "/teams" in _main  # settings: team files kept in the database
    assert "function catPage(" in _main and "function catAdd(" in _main and 'data-st="skills"' in _main  # settings: skills, MCP, agents with Add
    assert '["progress", "waiting", "review", "approval"].includes(r.st)).length;' in _main and "working + (runStarted ? queued : 0)" not in _main  # Tasks badge = the open tasks the Tasks page counts
    assert 'id="cw"' in _main and "function renderCurrentWork(" in _main and "Current change request" in _main  # Overview: current project and change request
    assert "function reopen(" in _main and "\"/reopen\"" in _main and "Approved and delivered" in _main and "cw-cr" in _main  # a change request after approval
    assert "function renderSummary(" in _main and "function renderSt(" in _main and 'id="cmdk"' in _main and "notifOn(" in _main  # executive summary, settings sections, command palette
    assert "function openRun(" in _main and "function compareRuns(" in _main and "function openProjDrawer(" in _main and "function pjInfo(" in _main  # runs and projects centers
    assert 'id="memoryView"' in _main and "function renderIters(" in _main and "function handoverDoc(" in _main and "function renderHandovers(" in _main  # memory, handovers, iterations
    assert 'id="fsKpis"' in _main and "function uploadFiles(" in _main and "function renderFilePanel(" in _main and "xhr.upload.onprogress" in _main and "function openTrash(" in _main  # file system page
    assert "function renderFeed(" in _main and "function renderDeleg(" in _main and "function renderModelUse(" in _main and "function setConn(" in _main and "ev.seq <= lastSeq" in _main  # activity center, reconnect and de-dup
    assert "function renderKanban(" in _main and "function renderTimeline(" in _main and "function openTask(" in _main and 'id="tkNew"' in _main and ".tml {" in _main  # task command center
    assert 'id="financeView"' in _main and "function renderFinance(" in _main and 'class="wf-actions"' in _main and "pedit" in _main  # finance, pinned run actions, editable prompts
    assert "function rerun(" in _main and "const runOpen" in _main  # runs unfold to their prompt; Run again fills the form
    assert "function catNavCounts(" in _main and '"fchip"' in _main and "cgx-h" in _main and "catx-kpis" in _main and "function catDefs(" in _main  # catalog sections: totals in the menu, filters, groups, sort
    assert 'fetch("/providers"' in _main  # Settings shows providers.yaml from the database
    assert 'id="wfPick"' in _main and _main.count('id="workflow"') == 1 and 'data-st="workflowlist"' in _main and "workflow: $(\"wfPick\").value" in _main and "function pickWorkflow(" in _main  # workflows: Settings section and run picker
    assert 'id="wfg"' in _main and "function renderWfMap(" in _main and "function qaVerdict(" in _main and 'id="wdTable"' in _main  # workflow command center
    assert 'id="agTable"' in _main and "function exportTasks(" in _main and 'data-t="memory"' in _main and 'id="cwCollapse"' in _main  # agent operations center, create AI workforce
    assert "function renderOrgHier(" in _main and "function openAgent(" in _main and 'id="atip"' in _main and "[hidden] { display: none !important }" in _main  # platinum org chart, drawer, hover card
    assert 'id="overview"' in _main and "function renderOverview(" in _main and "function celebrate(" in _main and 'id="q"' in _main  # platinum overview, search, celebration
    assert 'class="rail"' in _main and 'id="railToggle"' in _main and "--primary:" in _main  # platinum shell: left menu, tokens
    assert "if (r.ok) return onDecision({ approved })" in _main  # the approval bar closes without waiting on the stream
    assert any(x["file"] == _st["file"] for x in get_json("/supers"))  # listed for review again
    _rev = get_json(f"/team?file={_st['file']}")
    assert _rev["yaml"] and all("instructions" in r for r in _rev["config"]["setup"]["roles"])  # the cards show them
    assert http_error(lambda: urllib.request.urlopen(base + "/team?file=../etc/passwd")) == 404
    (tmp / _st["file"]).unlink(missing_ok=True)
    # a requirements document is enough on its own: the designer reads it, and the idea names it
    _doc = base64.b64encode(b"# Requirements\nOnline booking and SMS reminders for dog groomers.").decode()
    _st = _design({"idea": "A booking app for dog groomers", "options": {"size": "compact", "stack": "FastAPI", "include": ["Operations"], "bogus": 1}})
    assert _seen["options"]["size"] == "compact" and _seen["options"]["stack"] == "FastAPI" and "bogus" not in _seen["options"]  # options reach the designer, checked
    assert all({"updated", "departments"} <= set(t) for t in get_json("/supers"))
    _st = _design({"idea": "", "files": [{"name": "reqs.md", "data": _doc}]})
    assert _st["status"] == "done", _st
    assert "SMS reminders" in _seen["brief"] and "reqs.md" in _seen["idea"]
    assert http_error(lambda: post("/design", {"idea": "", "files": [{"name": "x.exe", "data": _doc}]})) == 400
    (tmp / _st["file"]).unlink(missing_ok=True)
finally:
    _tb.design = _saved_design
assert get_json(f"/setup?run={run1}")["roles"] and http_error(lambda: urllib.request.urlopen(base + "/setup?run=nope")) == 404
runs = get_json("/runs")
assert runs["active"] is None and runs["runs"][0]["id"] == run1 and runs["runs"][0]["status"] == "approved"
assert len(H.store.memory(run1)["CEAO"]) == 4  # two CEAO turns saved
os.environ["AGENTIC_OS_READONLY"] = "1"  # a look-only server refuses anything that runs or saves
assert http_error(lambda: urllib.request.urlopen(urllib.request.Request(base + "/resume", data=json.dumps({"run": run1}).encode(), method="POST"))) == 403
assert http_error(lambda: urllib.request.urlopen(urllib.request.Request(base + "/reopen", data=json.dumps({"run": run1, "feedback": "x"}).encode(), method="POST"))) == 403
del os.environ["AGENTIC_OS_READONLY"]
# Settings: the catalog lists every skill, agent and MCP server, and adds new ones (into temporary folders here)
from agentic_os import talent as _tal, mcp_servers as _mcps
_saved_cat = (_tal.SKILLS, _tal.AGENTS, _mcps.CUSTOM_FILE)
(tmp / "cat-skills").mkdir(); (tmp / "cat-agents").mkdir()
_tal.SKILLS, _tal.AGENTS, _mcps.CUSTOM_FILE = tmp / "cat-skills", tmp / "cat-agents", tmp / "mcp.json"
try:
    _cat = get_json("/catalog"); assert {"skills", "agents", "mcp", "roles"} <= set(_cat) and any(m["name"] == "fetch" and m["builtin"] for m in _cat["mcp"])
    assert _cat["stored"] == "database" and len(H.store.catalog("skill")) == len(_tal.file_entries(_saved_cat[1], _saved_cat[0])) - len(H.store.catalog("agent"))  # seeded from the files
    post("/catalog", {"kind": "skill", "name": "Release Notes", "description": "Write release notes from the changes", "body": "Read the diff, then write notes."})
    assert not (tmp / "cat-skills" / "release-notes").exists() and any(r["name"] == "release-notes" and r["source"] == "you" for r in H.store.catalog("skill"))  # kept in the database
    assert any(x["name"] == "release-notes" for x in get_json("/catalog")["skills"]) and "Read the diff" in _tal.skill_texts("follow the release-notes skill")  # and used from there
    assert http_error(lambda: post("/catalog", {"kind": "skill", "name": "release notes", "description": "d", "body": "b"})) == 400  # duplicate
    post("/catalog", {"kind": "agent", "name": "Release Manager", "role": "Ships releases", "department": "Engineering", "description": "Plans and ships releases", "skills": ["release-notes", "nope"], "instructions": "You own releases."})
    _ag = next(x for x in get_json("/catalog")["agents"] if x["name"] == "Release Manager"); assert _ag["skills"] == ["release-notes"]  # unknown skills dropped
    post("/catalog", {"kind": "mcp", "name": "my-docs", "about": "Our docs", "url": "https://docs.example.com/mcp", "env": ["DOCS_TOKEN", "bad name"]})
    assert _mcps.spec("my-docs", True)["url"] == "https://docs.example.com/mcp" and _mcps.custom()["my-docs"]["env"] == ["DOCS_TOKEN"]  # usable by name, like a built-in
    assert not (tmp / "mcp.json").exists() and any(r["name"] == "my-docs" for r in H.store.catalog("mcp"))  # in the database, not the file
    assert any(r["name"] == "fetch" and r["source"] == "builtin" for r in H.store.catalog("mcp"))  # built-ins are in the table too
    assert http_error(lambda: post("/catalog", {"kind": "mcp", "name": "fetch", "command": "x"})) == 400 and http_error(lambda: post("/catalog", {"kind": "mcp", "name": "http-one", "url": "http://x"})) == 400
    assert "Read the diff" in urllib.request.urlopen(base + "/catalog?kind=skill&file=release-notes").read().decode()
    # providers.yaml is kept in the database: taken in from disk, read from there by the gateway and runs, and an edit
    # to the file on disk is taken in as the newer version
    import agentic_os.settings as _sett
    _pf = tmp / "providers.yaml"; _pf.write_text("pv1:\n  label: From disk\n  simple: a\n  standard: b\n  complex: c\n"); os.utime(_pf, (time.time() - 60, time.time() - 60))
    _pv = get_json("/providers"); assert _pv["stored"] == "database" and "From disk" in _pv["yaml"] and "From disk" in H.store.config("providers.yaml")
    H.store.save_config("providers.yaml", "pv1:\n  label: From the DB\n  simple: a\n  standard: b\n  complex: c\n")
    assert _sett.read_providers(tmp)["pv1"]["label"] == "From the DB"  # the database wins over an older file
    agentic_os.load_providers(tmp); assert agentic_os.LABELS["pv1"] == "From the DB"
    time.sleep(1.2); _pf.write_text("pv1:\n  label: Edited on disk\n  simple: a\n  standard: b\n  complex: c\n"); os.utime(_pf, (time.time() + 5, time.time() + 5))
    assert _sett.read_providers(tmp)["pv1"]["label"] == "Edited on disk"  # an outside edit is taken in
    _pf.unlink(); H.store.save_config("providers.yaml", ""); [d.pop("pv1", None) for d in (agentic_os.TIER_SETS, agentic_os.LABELS)]
    # MCP server keys from Settings: saved with the API keys in the local keys file (never the database), never sent back
    # every built-in server that needs a key links to the maker's page for getting one; key-free servers have no link
    assert all(c.get("key_url", "").startswith("https://") for c in agentic_os.mcp_servers.CATALOG.values() if c.get("env")), "a keyed server lacks key_url"
    assert not any(c.get("key_url") for c in agentic_os.mcp_servers.CATALOG.values() if not c.get("env"))
    # a built-in server stored before key links existed still gets its link; a custom one keeps only an https link of its own
    assert agentic_os.mcp_servers.key_url("neon", {"env": ["NEON_API_KEY"]}, True) == "https://console.neon.tech/app/settings/api-keys"
    assert agentic_os.mcp_servers.key_url("neon", {"key_url": "javascript:alert(1)"}, False) == ""
    assert agentic_os.mcp_servers.key_url("mine", {}, False) == "" and agentic_os.mcp_servers.key_url("mine", {"key_url": "https://x.example/k"}, False) == "https://x.example/k"
    assert get_json("/catalog")["mcp"] and next(m for m in get_json("/catalog")["mcp"] if m["name"] == "huggingface")["key_url"] == "https://huggingface.co/settings/tokens"
    assert 'class="mk-get"' in _main and 'rel="noopener noreferrer"' in _main
    _bk = next(m for m in get_json("/catalog")["mcp"] if m["name"] == "brave-search"); assert _bk["env"] == ["BRAVE_API_KEY"] and _bk["env_set"] == [] or "BRAVE_API_KEY" in os.environ
    _r = json.loads(post("/mcpkey", {"name": "BRAVE_API_KEY", "value": "test-brave-value-123"}).read()); assert _r["set"] and "test-keys.env" in _r["stored"]
    assert "BRAVE_API_KEY" in next(m for m in get_json("/catalog")["mcp"] if m["name"] == "brave-search")["env_set"] and "test-brave-value-123" not in urllib.request.urlopen(base + "/catalog").read().decode()
    assert _keys_mod.read_keys()["BRAVE_API_KEY"] == "test-brave-value-123" and oct(_keys_mod.KEYS_FILE.stat().st_mode & 0o777) == "0o600"
    post("/mcpkey", {"name": "MDB_MCP_CONNECTION_STRING", "value": "mongodb+srv://u:p@host/db?retryWrites=true"})  # connection strings are fine
    assert http_error(lambda: post("/mcpkey", {"name": "PATH", "value": "x"})) == 400 and http_error(lambda: post("/mcpkey", {"name": "BRAVE_API_KEY", "value": "has space"})) == 400
    post("/mcpkey", {"name": "BRAVE_API_KEY", "value": ""}); post("/mcpkey", {"name": "MDB_MCP_CONNECTION_STRING", "value": ""})
    assert "BRAVE_API_KEY" not in _keys_mod.read_keys() and "BRAVE_API_KEY" not in os.environ  # removed
    assert "BRAVE" not in str(H.store._all("SELECT * FROM config")) and "secrets" not in str(H.store._all("SELECT name FROM sqlite_master"))  # keys never in the database
    # workflows: ours are seeded into the database, more can be added, and unknown skills or servers are refused
    assert all(x["area"] for x in get_json("/catalog")["skills"]) and next(x for x in get_json("/catalog")["skills"] if x["name"] == "release-notes")["area"] == "Added by you"
    assert _tal.skill_area("expo-router") == "Mobile" and _tal.skill_area("seo-audit") == "Marketing & sales" and _tal.skill_area("codebase-onboarding") == "Engineering practice"
    _wfs = get_json("/catalog")["workflows"]; assert any(w["name"] == "saas-mvp" and w["source"] == "ours" and w["steps"][0]["skills"] for w in _wfs)
    post("/catalog", {"kind": "workflow", "name": "Release Flow", "about": "Ship a release", "steps": [{"what": "Write notes", "skills": ["release-notes"], "mcp": ["git"]}, {"what": ""}]})
    _wf = next(w for w in get_json("/catalog")["workflows"] if w["name"] == "release-flow"); assert _wf["source"] == "you" and len(_wf["steps"]) == 1
    assert any(r["name"] == "release-flow" for r in H.store.catalog("workflow"))
    assert http_error(lambda: post("/catalog", {"kind": "workflow", "name": "bad", "steps": [{"what": "x", "skills": ["no-such-skill"]}]})) == 400
    assert http_error(lambda: post("/catalog", {"kind": "workflow", "name": "release-flow", "steps": [{"what": "x"}]})) == 400  # duplicate
    from agentic_os import workflows as _wfm
    assert "## Workflow to follow: release-flow" in _wfm.guide("release-flow") and "skills: release-notes; MCP: git" in _wfm.guide("release-flow") and _wfm.guide("nope") == ""
    assert http_error(lambda: post("/run", body | {"workflow": "no-such-flow"})) == 400  # a run names a known workflow or none
finally:
    _tal.SKILLS, _tal.AGENTS, _mcps.CUSTOM_FILE = _saved_cat
_rs = get_json(f"/runstats?run={run1}")  # Runs, Projects and Summary pages: per-run totals, range insights, health
assert _rs["tasks"] >= 1 and _rs["done"] >= 1 and "CEAO" in _rs["agents"] and any(c["type"] == "approval" for c in _rs["checkpoints"])
_in = get_json("/insights?days=3650"); assert any(r["run"] == run1 for r in _in["runs"]) and _in["agents"]
_hl = get_json("/health"); assert {c["name"] for c in _hl["checks"]} >= {"Backend", "Database", "Model gateway"} and "max_hires" in _hl["limits"]
assert http_error(lambda: urllib.request.urlopen(base + "/runstats?run=nope")) == 404
_mem = get_json(f"/memory?run={run1}&agent=CEAO")  # the Agents page's Memory tab: one agent, read-only
assert _mem["total"] == 4 and _mem["messages"][0]["role"] and isinstance(_mem["messages"][0]["text"], str)
_ms = get_json(f"/memories?run={run1}")  # the Memory page: every agent summarised, and a search across them
assert any(m["agent"] == "CEAO" and m["messages"] == 4 for m in _ms) and get_json(f"/memories?run={run1}&q=zzz-nothing") == []
assert get_json(f"/memory?run={run1}&agent=nobody")["total"] == 0 and http_error(lambda: urllib.request.urlopen(base + "/memory?run=nope")) == 404
assert [e["type"] for e in follow(run1, lambda e: None)] == types  # a finished run replays from the db

# --- ideas attached as files: documents give their text, pictures (also inside documents) a cached description
import base64, io, zipfile
from PIL import Image
from agentic_os import attachments


def png(color, size=(200, 120)):
    buf = io.BytesIO(); Image.new("RGB", size, color).save(buf, "PNG"); return buf.getvalue()


def docx(text, pic):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f"<w:document><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p>"
                                        "<w:p><w:r><w:t>Second &amp; last line</w:t></w:r></w:p></w:body></w:document>")
        z.writestr("word/media/image1.png", pic)
        z.writestr("word/media/icon.png", png("black", (16, 16)))  # icon-sized: skipped
    return buf.getvalue()


pdf = io.BytesIO(); Image.new("RGB", (300, 200), "green").save(pdf, "PDF")
described = []
real_describe = attachments.describe
attachments.describe = lambda media_type, data, model: described.append(model) or f"FAKE DESC {len(described)}"
b64 = lambda b: base64.b64encode(b).decode()
assert agentic_os.vision_model("auto") == "claude-sonnet-5-5" and agentic_os.vision_model("claude-haiku-5-5")
upload = [{"name": "spec.docx", "data": b64(docx("Shared to-do list for teams", png("red")))},
          {"name": "../../notes.md", "data": b64(b"Must work offline.")},
          {"name": "mockup.png", "data": b64(png("blue"))},
          {"name": "scan.pdf", "data": b64(pdf.getvalue())}]
assert http_error(lambda: post("/run", body | {"files": [{"name": "x.exe", "data": b64(b"MZ")}]})) == 400
assert http_error(lambda: post("/run", body | {"files": [{"name": "a.txt", "data": "%%%"}]})) == 400
run_a = json.loads(post("/run", body | {"project": "att-test", "files": upload}).read())["run"]
evs_a = follow(run_a, lambda ev: post("/approve", {"run": run_a, "approved": True}))
first = next(e for e in evs_a if e["type"] == "start" and e["agent"] == "CEAO")["text"]
assert "Shared to-do list for teams" in first and "Second & last line" in first and "Must work offline." in first
assert first.count("FAKE DESC") == 3 and "#### Picture: spec.docx › image1.png" in first, first  # icon skipped
assert described == ["claude-sonnet-5-5"] * 3 and evs_a[-1]["type"] == "final"
assert any(e["type"] == "status" and "Reading picture" in e["text"] for e in evs_a)
brief_files = {f["path"] for f in get_json("/files?project=att-test")}
assert {"brief/spec.docx", "brief/notes.md", "brief/mockup.png", "brief/scan.pdf", "brief/brief.md"} <= brief_files
assert get_json("/runs")["runs"][0]["options"]["attachments"][1].endswith("brief/notes.md")  # name made safe
# a resumed run reads the cached descriptions: no picture is described twice
folder = Path(get_json("/runs")["runs"][0]["options"]["attachments"][0]).parent
again = attachments.build_brief(sorted(folder.glob("*.p*")), folder, "claude-sonnet-5-5")
assert len(described) == 3 and again.count("FAKE DESC") == 2
assert "listed only" not in attachments.build_brief([folder / "mockup.png"], folder, None)  # cached still wins
(folder / "other.png").write_bytes(png("yellow"))
assert "no model that can see" in attachments.build_brief([folder / "other.png"], folder, None)
attachments.describe = real_describe

# files: list, read, edit, download, zip, and nothing outside the project
files = get_json("/files?project=ui-test")
assert {"recruiter.md", "hr-head.md", "ceao.md"} <= {f["path"] for f in files}
assert urllib.request.urlopen(base + "/file?project=ui-test&path=recruiter.md").read() == b"x"
post("/file", {"project": "ui-test", "path": "recruiter.md", "content": "edited"})
dl = urllib.request.urlopen(base + "/download?project=ui-test&path=recruiter.md")
assert dl.read() == b"edited" and "attachment" in dl.headers["Content-Disposition"]
import io, zipfile
z = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(base + "/zip?project=ui-test").read()))
assert "ui-test/recruiter.md" in z.namelist() and z.read("ui-test/recruiter.md") == b"edited"
assert http_error(lambda: urllib.request.urlopen(base + "/file?project=ui-test&path=../../co.yaml")) == 404
assert http_error(lambda: post("/file", {"project": "ui-test", "path": "../../co.yaml", "content": "x"})) == 404
assert "roles" in (tmp / "co.yaml").read_text()
assert http_error(lambda: post("/file", {"project": "ui-test", "path": "new.md", "content": "x"})) == 404
# the Files page: modified times, uploads with duplicate checks, folders, rename/move/copy, trash and restore, previews
assert all("mtime" in f for f in get_json("/files?project=ui-test"))
b64 = lambda b: base64.b64encode(b).decode()
up = json.loads(post("/upload", {"project": "ui-test", "folder": "notes", "name": "plan.md", "data": b64(b"# plan")}).read())
assert up["path"] == "notes/plan.md" and (tmp / "output" / "ui-test" / "notes" / "plan.md").read_bytes() == b"# plan" or up["path"] == "notes/plan.md"
assert http_error(lambda: post("/upload", {"project": "ui-test", "folder": "notes", "name": "plan.md", "data": b64(b"again")})) == 409  # a duplicate asks first
post("/upload", {"project": "ui-test", "folder": "notes", "name": "plan.md", "data": b64(b"again"), "overwrite": True})
assert urllib.request.urlopen(base + "/file?project=ui-test&path=notes/plan.md").read() == b"again"
assert http_error(lambda: post("/upload", {"project": "ui-test", "name": "run.exe", "data": b64(b"MZ")})) == 415
assert http_error(lambda: post("/upload", {"project": "ui-test", "folder": "../..", "name": "x.md", "data": b64(b"x")})) == 400
fs = lambda **k: post("/fs", {"project": "ui-test", **k})
fs(op="mkdir", to="drafts"); fs(op="copy", path="notes/plan.md", to="drafts/plan-copy.md"); fs(op="rename", path="drafts/plan-copy.md", to="drafts/plan-2.md")
fs(op="move", path="drafts/plan-2.md", to="notes/plan-2.md")
assert {"notes/plan.md", "notes/plan-2.md"} <= {f["path"] for f in get_json("/files?project=ui-test")}
assert http_error(lambda: fs(op="move", path="notes/plan.md", to="../../escape.md")) == 400 and http_error(lambda: fs(op="copy", path="notes/plan.md", to="notes/plan-2.md")) == 409
assert http_error(lambda: fs(op="move", path="notes", to="notes/inner")) == 400  # not into itself
tid = json.loads(fs(op="trash", path="notes/plan-2.md").read())["id"]
assert "notes/plan-2.md" not in {f["path"] for f in get_json("/files?project=ui-test")}  # the trash isn't listed or zipped
assert any(t["path"] == "notes/plan-2.md" for t in get_json("/trash?project=ui-test"))
fs(op="restore", id=tid, path="notes/plan-2.md")
assert "notes/plan-2.md" in {f["path"] for f in get_json("/files?project=ui-test")}
z2 = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(base + "/zip?project=ui-test&paths=notes/plan.md").read()))
assert z2.namelist() == ["ui-test/notes/plan.md"]  # a chosen few
post("/upload", {"project": "ui-test", "name": "pic.png", "data": b64(b"\x89PNG fake")})
raw = urllib.request.urlopen(base + "/raw?project=ui-test&path=pic.png")
assert raw.headers["Content-Type"] == "image/png" and "sandbox" in raw.headers["Content-Security-Policy"]
assert http_error(lambda: urllib.request.urlopen(base + "/raw?project=ui-test&path=notes/plan.md")) == 415  # text isn't served raw

# stop mid-run, then resume from the checkpoint
gate.update(agent="Recruiter")
gate["hit"].clear(); gate["open"].clear()
body2 = body | {"departments": ["Legal", "HR"], "project": "stop-test"}
run2 = json.loads(post("/run", body2).read())["run"]
assert gate["hit"].wait(10), "run never reached the Recruiter"
assert http_error(lambda: post("/run", body2)) == 409  # one active run at a time
post("/stop", {"run": run2})
gate["open"].set()
evs2 = follow(run2, lambda e: None)
assert evs2[-1]["type"] == "stopped" and H.store.get(run2)["status"] == "stopped", [e["type"] for e in evs2]
mem = H.store.memory(run2)
assert {"General Counsel", "Contracts Counsel", "Compliance Officer"} <= set(mem) and "Recruiter" not in mem
gate.update(agent=None)
calls.clear()
assert json.loads(post("/resume", {"run": run2}).read())["run"] == run2
evs3 = follow(run2, lambda e: post("/approve", {"run": run2, "approved": True}))
assert evs3[-1]["type"] == "final" and H.store.get(run2)["status"] == "approved", evs3[-3:]
assert any(e["type"] == "resumed" for e in evs3)
ceo_resumed = next(c for c in calls if c["system"].startswith("You are CEAO"))
assert agentic_os.RESUME_HEADER in ceo_resumed["messages"][-1]["content"]
assert "General Counsel finished" in ceo_resumed["messages"][-1]["content"]
gc_call = next(c for c in calls if c["system"].startswith("You are General Counsel"))
assert len(gc_call["messages"]) == 3  # its saved memory (2 turns) came back
ids = [e["id"] for e in evs3 if e["type"] == "start"]
assert len(ids) == len(set(ids)), "event ids must stay unique across a resume"
assert http_error(lambda: post("/resume", {"run": run2})) == 409  # approved: nothing to resume

# a change request after you approved: the run carries on from its delivered result as a new round, nothing redone
assert http_error(lambda: post("/reopen", {"run": "nope", "feedback": "x"})) == 404
assert http_error(lambda: post("/reopen", {"run": run2, "feedback": "  "})) == 400
_r0 = sum(1 for _, e in H.store.events(run2) if e["type"] == "approval")
_n0 = len(H.store.events(run2))
calls.clear()
assert json.loads(post("/reopen", {"run": run2, "feedback": "add an FAQ page"}).read())["run"] == run2
assert http_error(lambda: post("/reopen", {"run": run2, "feedback": "again"})) == 409  # it's running now
evs6 = follow(run2, lambda e: e["round"] > _r0 and post("/approve", {"run": run2, "approved": True}))[_n0:]
assert evs6[0]["type"] == "decision" and evs6[0]["after_approval"] and evs6[0]["feedback"] == "add an FAQ page", evs6[:2]
assert any(e["type"] == "resumed" and "change request" in e["text"] for e in evs6), [e.get("text") for e in evs6]
_ceo = [e for e in evs6 if e["type"] == "start" and e["agent"] == "CEAO"]
assert len(_ceo) == 1 and "add an FAQ page" in _ceo[0]["text"], _ceo  # the change request only, not the whole run again
assert [e["round"] for e in evs6 if e["type"] == "approval"] == [_r0 + 1]
assert evs6[-1]["type"] == "final" and H.store.get(run2)["status"] == "approved"
_stopped = H.store.new_run(H.store.get(run2)["yaml"], {"project": "reopen-stopped"}); H.store.set(_stopped, status="stopped")
assert http_error(lambda: post("/reopen", {"run": _stopped, "feedback": "x"})) == 409  # not approved: Resume is the way

# a run waiting for your approval isn't working: a new run can start, the waiting one steps aside (parked) and keeps waiting
def _wait_status(rid, st, secs=20):
    for _ in range(int(secs / 0.05)):
        if H.store.get(rid)["status"] == st:
            return True
        time.sleep(0.05)
    return False


_pa = json.loads(post("/run", body | {"project": "park-a"}).read())["run"]
assert _wait_status(_pa, "awaiting_approval")
time.sleep(0.3)
assert get_json("/runs")["busy"] is None and get_json("/runs")["active"] == _pa  # waiting isn't working
_pb = json.loads(post("/run", body | {"project": "park-b"}).read())["run"]  # was 409 before: the waiting run held the workers
assert H.store.get(_pa)["status"] == "awaiting_approval" and H.store.get(_pa)["pending_result"]
assert not any(e["type"] == "stopped" for _, e in H.store.events(_pa))  # parked, not stopped
assert _wait_status(_pb, "awaiting_approval")
_pc = json.loads(post("/run", body | {"project": "park-c"}).read())["run"]  # parks b too
assert _wait_status(_pc, "awaiting_approval")
# approve a parked run: its saved result is delivered at once
_res_a = H.store.get(_pa)["pending_result"]
post("/approve", {"run": _pa, "approved": True})
assert H.store.get(_pa)["status"] == "approved" and H.store.get(_pa)["final"] == _res_a
assert [e["type"] for _, e in H.store.events(_pa)][-2:] == ["decision", "final"]
# a change request for a parked run: it starts again from its checkpoint (parking the one waiting now), on that request only
_n0 = len(H.store.events(_pb))
calls.clear()
post("/approve", {"run": _pb, "approved": False, "feedback": "shorter please"})
assert H.store.get(_pc)["status"] == "awaiting_approval"  # c stepped aside for b
_evb = follow(_pb, lambda e: e["round"] > 1 and post("/approve", {"run": _pb, "approved": True}))[_n0:]
assert [e["agent"] for e in _evb if e["type"] == "start" and e["agent"] == "CEAO"] == ["CEAO"], _evb
assert any(e["type"] == "resumed" and "change request" in e["text"] for e in _evb)
assert H.store.get(_pb)["status"] == "approved"
# stop a parked run; a server restart keeps a waiting run (result saved) waiting instead of marking it interrupted
post("/stop", {"run": _pc})
assert H.store.get(_pc)["status"] == "stopped"
H.store.set(_pc, status="awaiting_approval")
Store(tmp / "agentic-os.db").mark_interrupted()
assert H.store.get(_pc)["status"] == "awaiting_approval"
post("/approve", {"run": _pc, "approved": True})
assert H.store.get(_pc)["status"] == "approved"

# interrupted while a change request was being worked on: the resume redoes the change request, not the whole run
_row = H.store.get(run1)
run4 = H.store.new_run(_row["yaml"], json.loads(_row["options"]) | {"project": "revise-test"})
H.store.add_event(run4, {"type": "approval", "text": "v1", "round": 1})
H.store.add_event(run4, {"type": "decision", "approved": False, "feedback": "add dark mode"})
H.store.set(run4, status="interrupted")
calls.clear()
post("/resume", {"run": run4})
evs5 = follow(run4, lambda e: e["text"] != "v1" and post("/approve", {"run": run4, "approved": True}))
assert any(e["type"] == "resumed" and "change request" in e["text"] for e in evs5), [e.get("text") for e in evs5]
ceo_starts = [e for e in evs5 if e["type"] == "start" and e["agent"] == "CEAO"]
assert len(ceo_starts) == 1 and "add dark mode" in ceo_starts[0]["text"] and evs5[-1]["type"] == "final", ceo_starts

# files with a change request (approval bar, and after approval): saved in brief/changes-<time>/, read into the request
import base64 as _b64, io as _io2, zipfile as _zf2
_enc = lambda b: _b64.b64encode(b).decode()
_zbuf = _io2.BytesIO()
with _zf2.ZipFile(_zbuf, "w") as z:
    z.writestr("notes/extra.md", "Also add a dark theme.")
_proj2 = json.loads(H.store.get(run2)["options"])["project"]
assert http_error(lambda: post("/reopen", {"run": run2, "files": [{"name": "x.exe", "data": _enc(b"MZ")}]})) == 400
_n0 = len(H.store.events(run2)); _r0 = sum(1 for _, e in H.store.events(run2) if e["type"] == "approval")
post("/reopen", {"run": run2, "files": [{"name": "faq.md", "data": _enc(b"FAQ needs a refunds section.")},
                                         {"name": "more.zip", "data": _enc(_zbuf.getvalue())}]})  # files only: no text needed
_evf = follow(run2, lambda e: e["round"] > _r0 and post("/approve", {"run": run2, "approved": True}))[_n0:]
assert _evf[0]["type"] == "decision" and len(_evf[0]["files"]) == 2 and "/brief/changes-" in _evf[0]["files"][0]
_ceo = [e["text"] for e in _evf if e["type"] == "start" and e["agent"] == "CEAO"]
assert len(_ceo) == 1 and "attached files describe" in _ceo[0] and "FAQ needs a refunds section." in _ceo[0], _ceo
assert "Files attached to this change request" in _ceo[0] and "more.zip › notes/extra.md" in _ceo[0] and "Also add a dark theme." in _ceo[0]
assert any(e["type"] == "status" and "attached to your change request" in e["text"] for e in _evf)
assert any(f["path"].startswith("brief/changes-") and f["path"].endswith("/faq.md") for f in get_json(f"/files?project={_proj2}"))
# live, from the approval bar: text and a file together; an approval ignores files
_live = json.loads(post("/run", body | {"project": "cr-files"}).read())["run"]


def _answer_live(ev):
    if ev["round"] == 1:
        assert http_error(lambda: post("/approve", {"run": _live, "approved": False, "feedback": "x",
                                                    "files": [{"name": "a.exe", "data": _enc(b"MZ")}]})) == 400
        post("/approve", {"run": _live, "approved": False, "feedback": "use the sheet",
                          "files": [{"name": "prices.csv", "data": _enc(b"plan,price\nteam,9")}]})
    else:
        post("/approve", {"run": _live, "approved": True, "files": [{"name": "ignored.md", "data": _enc(b"no")}]})


_evl = follow(_live, _answer_live)
_dec = [e for e in _evl if e["type"] == "decision"]
assert _dec[0]["feedback"] == "use the sheet" and _dec[0]["files"][0].endswith("/prices.csv") and "files" not in _dec[1]
_ceo = [e["text"] for e in _evl if e["type"] == "start" and e["agent"] == "CEAO"]
assert "use the sheet" in _ceo[-1] and "plan,price\nteam,9" in _ceo[-1] and _evl[-1]["type"] == "final", _ceo[-1][-400:]
assert not any(f["path"].endswith("ignored.md") for f in get_json("/files?project=cr-files"))

# server restart while a run was active -> marked interrupted and resumable
st = Store(tmp / "agentic-os.db")
ghost = st.new_run((tmp / "co.yaml").read_text(), {"topic": "T", "project": "ghost"})
make_handler(tmp / "co.yaml")  # a new server start on the same db
assert st.get(ghost)["status"] == "interrupted"
assert st.events(ghost)[-1][1]["type"] == "interrupted"
# projects: one card per project with its latest run, task counts and files; runs filter by project
projs = {p["name"]: p for p in get_json("/projects")["projects"]}
assert projs["ui-test"]["latest"]["status"] == "approved" and projs["ui-test"]["files"] >= 3
st2 = projs["stop-test"]["latest"]
assert st2["id"] == run2 and st2["failed"] == 0 and st2["stopped"] >= 1 and st2["done"] == st2["total"], st2
c = projs["ui-test"]["latest"]
assert c["total"] == c["done"] == 8 and c["working"] == 0
assert http_error(lambda: post("/projects", {"name": "  "})) == 400
post("/projects", {"name": "fresh-idea", "topic": "A thing"})
fresh = next(p for p in get_json("/projects")["projects"] if p["name"] == "fresh-idea")
assert fresh["latest"] is None and fresh["runs"] == 0 and fresh["topic"] == "A thing"
assert [r["id"] for r in get_json("/runs?project=ui-test")["runs"]] == [run1]
# an output folder chosen when a project starts: checked, kept with the project, used by its runs and its files
from agentic_os import outdir
_oroot = Path(tempfile.mkdtemp()).resolve(); os.environ["AGENTIC_OS_OUTPUT_ROOTS"] = str(_oroot)
assert outdir.check(str(_oroot / "a" / "b")) == _oroot / "a" / "b"
for bad in ("relative/path", "/etc/out", str(_oroot), str(_oroot / ".config" / "x"), str(_oroot / "a" / ".." / ".ssh")):
    try:
        outdir.check(bad); raise AssertionError(bad)
    except ValueError:
        pass
(_oroot / "app" / "agentic_os").mkdir(parents=True); (_oroot / "app" / "keys.env").write_text("x")
for bad in (str(_oroot / "app"), str(_oroot / "app" / "agentic_os" / "out")):
    try:
        outdir.check(bad, [_oroot / "app" / "agentic_os", _oroot / "app" / "keys.env"]); raise AssertionError(bad)
    except ValueError:
        pass
(_oroot / "link").symlink_to("/etc")
try:
    outdir.check(str(_oroot / "link" / "x")); raise AssertionError("link")
except ValueError:
    pass
assert http_error(lambda: post("/run", body | {"project": "out-test", "folder": "/etc/nope"})) == 400
assert http_error(lambda: post("/run", body | {"project": "out-test", "folder": str(tmp)})) == 400  # outside the root
_out = _oroot / "work" / "out-test"
run_o = json.loads(post("/run", body | {"project": "out-test", "folder": str(_out)}).read())["run"]
follow(run_o, lambda ev: post("/approve", {"run": run_o, "approved": True}))
assert H.store.project_folder("out-test") == str(_out) and get_json("/runs")["runs"][0]["options"]["folder"] == str(_out)
_ofiles = get_json("/files?project=out-test")
assert _ofiles and all((_out / f["path"]).is_file() for f in _ofiles)  # the run's files are in the chosen folder
assert not (tmp / "projects" / "out-test").exists()  # and nothing went to the default one
assert next(p for p in get_json("/projects")["projects"] if p["name"] == "out-test")["folder"] == str(_out)
assert http_error(lambda: post("/run", body | {"project": "out-test", "folder": str(_oroot / "elsewhere")})) == 400  # one folder per project
assert http_error(lambda: post("/run", body | {"project": "other-test", "folder": str(_out)})) == 400  # one project per folder
assert http_error(lambda: post("/run", body | {"project": "ui-test", "folder": str(_oroot / "ui-test")})) == 400  # has runs in the default folder
post("/projects", {"name": "new-out", "folder": str(_oroot / "new-out")}); assert H.store.project_folder("new-out") == str(_oroot / "new-out")
del os.environ["AGENTIC_OS_OUTPUT_ROOTS"]
_main = urllib.request.urlopen(base + "/").read().decode()
assert 'id="outFolder"' in _main and 'id="pFolder"' in _main and "function syncOutFolder(" in _main and '"output_roots"' in _main
# a project made before the projects table existed is picked up from its runs
legacy = Store(tmp / "legacy.db")
legacy.db.execute("DROP TABLE projects")
legacy.db.execute("INSERT INTO runs (id, created, updated, status, options) VALUES ('r1', 1, 2, 'stopped', '{\"project\": \"old\"}')")
legacy.db.commit()
assert [p["name"] for p in Store(tmp / "legacy.db").projects()] == ["old"]

srv.shutdown()
shutil.rmtree(tmp)

# --- two model families: Claude goes to Anthropic, other models to the gateway; each has its own tiers
gw_calls, gw_asked = [], []
def gw_runner(**kw):
    gw_calls.append(kw)
    return FakeRunner(NS(stop_reason="end_turn", stop_details=None, content=[NS(type="text", text="nv-out")]))
agentic_os._gateway = NS(beta=NS(messages=NS(tool_runner=gw_runner)), messages=NS(
    create=lambda **kw: gw_asked.append(kw) or NS(content=[NS(type="text", text="TIER: **complex**\nREASON: hard")])))
agentic_os.GATEWAY_URL = "http://gateway.test"
try:
    calls.clear()
    nv = from_yaml(Path("examples/software_company.yaml"), topic="T", verbose=False, project="gw-test",
                   only_departments=["Business"], model_mode="auto:nvidia")  # providers.yaml beside it
    assert {a.model for a in nv.agents} == {"auto:nvidia"}
    analyst = next(a for a in nv.agents if any(isinstance(t, dict) for t in a.tools))  # has web_search
    analyst.start("look into it")
    assert gw_asked[0]["model"] == "nvidia/nemotron-3.5-lightning-30b-a3b"  # plain-text router, its simple tier
    k = gw_calls[0]
    assert k["model"] == "nvidia/nemotron-3-ultra-550b-a55b" and k["thread"] is False and "fallbacks" not in k and "output_config" not in k
    assert not any(isinstance(t, dict) for t in k["tools"]) and not calls  # no Claude-only tools; nothing to Anthropic
    claude_team = from_yaml(Path("examples/software_company.yaml"), topic="T", verbose=False, project="gw-test",
                            only_departments=["Business"], model_mode="auto")
    claude_team.agents[-1].start("do it")
    assert calls and calls[0]["model"].startswith("claude") and len(gw_calls) == 1  # Claude still goes to Anthropic
    mixed = from_yaml(Path("examples/software_company.yaml"), topic="T", verbose=False, project="gw-test",
                      only_departments=["Business"], model_mode="mixed:openai")
    assert {a.model for a in mixed.agents} == {"openai/gpt-5", "openai/gpt-5-mini"}
    assert {a.model for a in from_yaml(Path("examples/software_company.yaml"), topic="T", verbose=False,
            project="gw-test", only_departments=["Business"], model_mode="mixed").agents} == \
        {"claude-opus-5-5", "claude-sonnet-5-5"}
finally:
    agentic_os.GATEWAY_URL, agentic_os._gateway = None, None
    shutil.rmtree(Path("examples/output/gw-test"), ignore_errors=True)
# --- managers get the delegation rule; specialists don't
co = from_yaml(Path("examples/software_company.yaml"), topic="T", verbose=False, project="note-test")
roles = {a.name: a for a in co.agents}
assert agentic_os.MANAGER_NOTE in roles["CTAO"].instructions and agentic_os.MANAGER_NOTE in roles["CEAO"].instructions
assert agentic_os.MANAGER_NOTE not in roles["Backend Dev"].instructions
# --- the per-provider cap: never more than n requests in flight, however many threads ask
import time as _t
class SlowInner(httpx.BaseTransport):
    live = peak = 0
    lock = threading.Lock()
    def handle_request(self, request):
        with self.lock:
            SlowInner.live += 1; SlowInner.peak = max(SlowInner.peak, SlowInner.live)
        _t.sleep(0.05)
        with self.lock:
            SlowInner.live -= 1
        return httpx.Response(200, json={})
cap = agentic_os._Limited(3, SlowInner())
agentic_os.parallel([lambda: [cap.handle_request(httpx.Request("POST", "http://x")) for _ in range(3)]] * 8)
assert SlowInner.peak == 3, SlowInner.peak
# --- the real clients build (cap + retries wired into the SDK's HTTP client)
saved = agentic_os._client, agentic_os._gateway, agentic_os.GATEWAY_URL
agentic_os._client = agentic_os._gateway = None
agentic_os.GATEWAY_URL = "http://127.0.0.1:9"
import os
os.environ.setdefault("ANTHROPIC_API_KEY", "test-not-used")
real_gw, real_claude = agentic_os.client("nvidia/x"), agentic_os.client("claude-opus-5-5")
assert real_gw is not real_claude and real_gw.max_retries == agentic_os.GATEWAY_RETRIES and str(real_gw.base_url).startswith("http://127.0.0.1:9")
agentic_os._client, agentic_os._gateway, agentic_os.GATEWAY_URL = saved
# --- history saved under the old file name moves to agentic-os.db on the next start
old_dir = Path(tempfile.mkdtemp())
(old_dir / "t.yaml").write_text("roles: {}\n")
old_run = Store(old_dir / "agentdas.db").new_run("roles: {}", {})
make_handler(old_dir / "t.yaml")
assert not (old_dir / "agentdas.db").exists() and Store(old_dir / "agentic-os.db").get(old_run)
shutil.rmtree(old_dir)
# --- default provider: plain auto / mixed follow it (NVIDIA unless changed)
agentic_os.DEFAULT_PROVIDER = "nvidia"
co = from_yaml(Path("examples/software_company.yaml"), topic="T", verbose=False, project="note-test",
               only_departments=["Business"], model_mode="mixed")
assert {a.model for a in co.agents} == {"nvidia/nemotron-3-ultra-550b-a55b", "nvidia/nemotron-3.5-super-vl-120b-a12b"}
assert agentic_os.tier_set("auto") == "nvidia" and agentic_os.tier_set("auto:claude") == "claude"
agentic_os.DEFAULT_PROVIDER = "claude"

# --- settings: keys are saved privately, never echoed, and only from this machine's pages
from agentic_os import settings
cfgs = settings.gateway_config(settings.read_providers("examples"), keys={})
names = {m["model_name"]: m["litellm_params"] for m in cfgs["model_list"]}
assert names["nvidia/nemotron-3-ultra-550b-a55b"]["model"] == "nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b"
assert names["openai/gpt-5"] == {"model": "openai/gpt-5", "api_key": "os.environ/OPENAI_API_KEY", "order": 1}
# several keys for one provider: one deployment each. Shared (default): equal, weighted by rpm, so every key is used
_k3 = {"NVIDIA_API_KEY": "a" * 10, "NVIDIA_API_KEY_3": "c" * 10, "NVIDIA_API_KEY_2": "b" * 10}
cfgm = settings.gateway_config(settings.read_providers("examples"), keys=_k3)
ultra = [m["litellm_params"] for m in cfgm["model_list"] if m["model_name"] == "nvidia/nemotron-3-ultra-550b-a55b"]
assert [(p["api_key"], p.get("order"), p.get("rpm"), p["max_retries"]) for p in ultra] == [
    ("os.environ/NVIDIA_API_KEY", None, 40, 0), ("os.environ/NVIDIA_API_KEY_2", None, 40, 0), ("os.environ/NVIDIA_API_KEY_3", None, 40, 0)]
# in order (spread off): tried in slot order, moving on at once when a key is limited
cfgo = settings.gateway_config(settings.read_providers("examples"), keys={**_k3, settings.SPREAD: "off"})
ultra = [m["litellm_params"] for m in cfgo["model_list"] if m["model_name"] == "nvidia/nemotron-3-ultra-550b-a55b"]
assert [(p["api_key"], p["order"], p["max_retries"]) for p in ultra] == [
    ("os.environ/NVIDIA_API_KEY", 1, 0), ("os.environ/NVIDIA_API_KEY_2", 2, 0), ("os.environ/NVIDIA_API_KEY_3", 3, 0)]
assert 'id="keySpread"' in open("agentic_os/ui.html").read()
# pacing: the default provider's rpm x keys in use, less 10%; calls at once to match; moving on off = one key
_gp = settings.Gateway("examples", Path(tempfile.mkdtemp()) / "keys.env")
_saved = (agentic_os.DEFAULT_PROVIDER, dict(agentic_os.MAX_CALLS), agentic_os.GATEWAY_RPM)
agentic_os.DEFAULT_PROVIDER = "nvidia"
_had = os.environ.pop("AGENTIC_OS_MAX_CALLS", None)
_gp.pace({"NVIDIA_API_KEY": "a" * 10, "NVIDIA_API_KEY_2": "b" * 10})
assert agentic_os.GATEWAY_RPM == 72 and agentic_os.MAX_CALLS["gateway"] == 16 and _gp.calls["spread"] is True and _gp.calls["keys"] == 2
_gp.pace({"NVIDIA_API_KEY": "a" * 10, "NVIDIA_API_KEY_2": "b" * 10, settings.SWITCH: "off"})
assert agentic_os.GATEWAY_RPM == 36 and agentic_os.MAX_CALLS["gateway"] == 8 and _gp.calls["spread"] is False
agentic_os.DEFAULT_PROVIDER, agentic_os.MAX_CALLS, agentic_os.GATEWAY_RPM = _saved[0], _saved[1], _saved[2]
if _had is not None:
    os.environ["AGENTIC_OS_MAX_CALLS"] = _had
# the pacer holds a call until the last minute has room
class _Fake(httpx.BaseTransport):
    def handle_request(self, request):
        return httpx.Response(200, request=request)
_lim = agentic_os._Limited(4, _Fake(), rpm=2)
_rq = httpx.Request("GET", "http://x/")
_lim.handle_request(_rq); _lim.handle_request(_rq)
_lim._sent = [time.monotonic() - 59.7] * 2
_t0 = time.monotonic(); _lim.handle_request(_rq)
assert 0.2 <= time.monotonic() - _t0 < 3 and len(_lim._sent) == 1
assert cfgm["router_settings"]["allowed_fails"] == 0 and cfgm["router_settings"]["cooldown_time"] == settings.COOLDOWN_S
assert settings.slot_names("ANTHROPIC_API_KEY", "claude")[:2] == ["ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY_2"]
assert len(settings.slot_names("NVIDIA_API_KEY", "nvidia")) == settings.MAX_KEYS
kdir = Path(tempfile.mkdtemp())
settings.KEYS_FILE, settings.OLD_KEYS_FILE = kdir / "keys.env", kdir / "old.env"
settings.OLD_KEYS_FILE.write_text("NVIDIA_API_KEY='nvapi-OLDOLDOLD123'\nANTHROPIC_AUTH_TOKEN='sk-gatewayold'\n")
gw = settings.Gateway(Path("examples"), settings.KEYS_FILE)
gw.start = lambda **kw: None  # don't launch LiteLLM in the check
gw.load()  # first start imports the old manual setup and makes a gateway token
k = settings.read_keys(settings.KEYS_FILE)
assert k["NVIDIA_API_KEY"] == "nvapi-OLDOLDOLD123" and k[settings.TOKEN].startswith("sk-") and "ANTHROPIC_AUTH_TOKEN" not in k
assert oct(settings.KEYS_FILE.stat().st_mode & 0o777) == "0o600"
(kdir / "co.yaml").write_text("roles: {}\n")
srv3 = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(kdir / "co.yaml", gateway=gw))
threading.Thread(target=srv3.serve_forever, daemon=True).start()
b3 = f"http://127.0.0.1:{srv3.server_port}"
def post3(path, d, headers=None):
    return urllib.request.urlopen(urllib.request.Request(b3 + path, json.dumps(d).encode(), headers or {}))
st = json.loads(post3("/settings", {"keys": {"OPENAI_API_KEY": "sk-proj-SECRETVALUE123"}, "provider": "openai"}).read())
assert st["keys"]["OPENAI_API_KEY"] and st["provider"] == "openai" and agentic_os.DEFAULT_PROVIDER == "openai"
page3 = urllib.request.urlopen(b3 + "/settings").read().decode()
assert "SECRETVALUE" not in page3 and "OLDOLDOLD" not in page3  # write-only
assert os.environ["OPENAI_API_KEY"] == "sk-proj-SECRETVALUE123"
post3("/settings", {"keys": {"OPENAI_API_KEY": None}})  # Remove
assert "OPENAI_API_KEY" not in settings.read_keys(settings.KEYS_FILE) and "OPENAI_API_KEY" not in os.environ
# a team's keys: named, tried in order, reordered with their names, never echoed
post3("/settings", {"keys": {"NVIDIA_API_KEY_2": "nvapi-BENBENBEN222", "NVIDIA_API_KEY_3": "nvapi-CHENCHEN333"},
                    "labels": {"NVIDIA_API_KEY": "Asha", "NVIDIA_API_KEY_2": "Ben", "NVIDIA_API_KEY_3": "Chen"}})
saved = lambda: [(s["slot"], s["label"]) for s in json.loads(urllib.request.urlopen(b3 + "/settings").read())["providers"]["nvidia"]["saved"]]
assert saved() == [("NVIDIA_API_KEY", "Asha"), ("NVIDIA_API_KEY_2", "Ben"), ("NVIDIA_API_KEY_3", "Chen")]
post3("/settings", {"order": {"nvidia": ["NVIDIA_API_KEY_3", "NVIDIA_API_KEY", "NVIDIA_API_KEY_2"]}})
assert saved() == [("NVIDIA_API_KEY", "Chen"), ("NVIDIA_API_KEY_2", "Asha"), ("NVIDIA_API_KEY_3", "Ben")]
k = settings.read_keys(settings.KEYS_FILE)
assert (k["NVIDIA_API_KEY"], k["NVIDIA_API_KEY_2"], k["NVIDIA_API_KEY_3"]) == ("nvapi-CHENCHEN333", "nvapi-OLDOLDOLD123", "nvapi-BENBENBEN222")
assert "BENBEN" not in urllib.request.urlopen(b3 + "/settings").read().decode()
post3("/settings", {"keys": {"NVIDIA_API_KEY_2": None}})
assert saved() == [("NVIDIA_API_KEY", "Chen"), ("NVIDIA_API_KEY_3", "Ben")] and "NVIDIA_API_KEY_2" not in os.environ
for bad in ({"keys": {"OPENAI_API_KEY": "has space 'quote"}}, {"keys": {"PATH": "x" * 20}}, {"provider": "nope"},
            {"labels": {"NVIDIA_API_KEY": "<script>"}}, {"keys": {"NVIDIA_API_KEY_11": "nvapi-x1234567"}},
            {"order": {"nvidia": ["OPENAI_API_KEY"]}}, {"keys": {"ANTHROPIC_API_KEY_11": "sk-ant-x1234567"}}):
    assert http_error(lambda: post3("/settings", bad)) == 400
assert http_error(lambda: post3("/settings", {"keys": {}}, {"Origin": "https://evil.example"})) == 403
assert http_error(lambda: urllib.request.urlopen(urllib.request.Request(b3 + "/settings", headers={"Host": "evil.example"}))) == 403
# usage per key: counted by the key that served each reply (not its slot): last minute, today, all time
agentic_os.on_key_use("NVIDIA_API_KEY", 1000, 200)  # Chen's key is in slot 1
agentic_os.on_key_use("NVIDIA_API_KEY", 300, 0)
st_now = lambda: json.loads(urllib.request.urlopen(b3 + "/settings").read())["providers"]["nvidia"]
use = lambda: {s["label"]: s["usage"] for s in st_now()["saved"]}
assert st_now()["rpm"] == 40 and st["cooldown_s"] == 60
assert use()["Chen"] == {"minute": 2, "today": 1500, "today_calls": 2, "total": 1500, "calls": 2}
assert use()["Ben"]["total"] == 0 and use()["Ben"]["minute"] == 0
assert "nvapi-" not in (kdir / "key_usage.json").read_text()  # fingerprints only
post3("/settings", {"order": {"nvidia": ["NVIDIA_API_KEY_3", "NVIDIA_API_KEY"]}})  # Ben first, Chen second
assert use()["Chen"]["total"] == 1500 and use()["Ben"]["total"] == 0  # usage follows the key, not the slot
chen = settings.KeyUsage.fingerprint("nvapi-CHENCHEN333")
later = time.time() + 61
assert gw.usage.get(chen, now=later)["minute"] == 0 and gw.usage.get(chen, now=later)["total"] == 1500
gw.usage.data["keys"][chen]["day"] = "2000-01-01"
assert use()["Chen"]["today"] == 0 and use()["Chen"]["total"] == 1500  # a new day starts at zero
assert settings.KeyUsage(kdir / "key_usage.json").get(chen)["total"] == 1500  # kept across restarts
agentic_os.on_key_use = None
srv3.shutdown()
agentic_os.DEFAULT_PROVIDER = "claude"

# --- the gateway client counts each reply's tokens for the key the gateway says served it
got = []
agentic_os.on_key_use = lambda slot, i, o: got.append((slot, i, o))
reply = lambda request: httpx.Response(200, headers={"x-litellm-model-id": "m@NVIDIA_API_KEY_2"},
                                       json={"usage": {"input_tokens": 7, "output_tokens": 3, "cache_read_input_tokens": 1}})
r = agentic_os._Limited(2, httpx.MockTransport(reply), count_keys=True).handle_request(httpx.Request("POST", "http://gw/v1/messages"))
assert got == [("NVIDIA_API_KEY_2", 8, 3)] and r.json()["usage"]["output_tokens"] == 3  # body still readable
agentic_os._Limited(2, httpx.MockTransport(reply)).handle_request(httpx.Request("POST", "http://gw/v1/messages"))
assert len(got) == 1  # the Claude client doesn't count
agentic_os.on_key_use = None

# --- a long task stays inside the context window: past the budget, older tool output is shortened
import anthropic
wsd = Path(tempfile.mkdtemp())
(wsd / "big.md").write_text("x" * 30_000)
sent = []


def gw_reply(request):
    body = json.loads(request.content)
    sent.append(body)
    k = len(sent) - 1
    content = ([{"type": "tool_use", "id": f"t{k}", "name": "read_file", "input": {"path": "big.md"}}] if k < 4
               else [{"type": "text", "text": "done"}])
    return httpx.Response(200, json={"id": f"m{k}", "type": "message", "role": "assistant", "model": body["model"],
                                     "stop_reason": "tool_use" if k < 4 else "end_turn", "stop_sequence": None,
                                     "content": content,
                                     "usage": {"input_tokens": 300_000 if k == 3 else 1000, "output_tokens": 10}})


saved_gw = (agentic_os.GATEWAY_URL, agentic_os._gateway, agentic_os.KEEP_RECENT)
agentic_os.GATEWAY_URL, agentic_os.KEEP_RECENT = "http://gw", 2
agentic_os._gateway = anthropic.Anthropic(base_url="http://gw", auth_token="t", max_retries=0,
                                          http_client=anthropic.DefaultHttpxClient(transport=httpx.MockTransport(gw_reply)))
seen = []
agentic_os.on_event = seen.append
try:
    a = Agent(name="Reader", role="r", tools=agentic_os.workspace_tools(wsd), model="nvidia/test-model", verbose=False)
    assert a.start("read big.md four times") == "done"
finally:
    agentic_os.GATEWAY_URL, agentic_os._gateway, agentic_os.KEEP_RECENT = saved_gw
    agentic_os.on_event = None
results = lambda body: [b["content"] for m in body["messages"] if isinstance(m["content"], list)
                        for b in m["content"] if b.get("type") == "tool_result"]
assert agentic_os.TRIMMED not in json.dumps(sent[3])  # under the budget: nothing shortened
last = results(sent[4])
assert len(last) == 4 and last[:2] == [agentic_os.TRIMMED] * 2 and agentic_os.TRIMMED not in json.dumps(last[2:])
assert sent[4]["messages"][0]["content"] == "read big.md four times"  # the task itself stays whole
assert [e["tokens"] for e in seen if e["type"] == "trimmed"] == [300_000]
# read_file gives long files in parts, and says so for files that aren't text
rf = {t.to_dict()["name"]: t for t in agentic_os.workspace_tools(wsd)}["read_file"]
(wsd / "huge.md").write_text("a" * 50_000 + "b" * 10)
part1 = rf.call({"path": "huge.md"})
assert "characters 0-40,000 of 50,010" in part1 and "offset=40000" in part1 and part1.count("a") >= 40_000
assert rf.call({"path": "huge.md", "offset": 40000}).endswith("a" * 9990 + "b" * 10)
(wsd / "brief").mkdir(); (wsd / "brief" / "x.pdf").write_bytes(b"%PDF\xff\xfe\x00")
assert "brief/brief.md" in rf.call({"path": "brief/x.pdf"})
assert rf.call({"path": "big.md"}) == "x" * 30_000
# list_files leaves out installed dependencies, lists one folder on request and stays short
lf = {t.to_dict()["name"]: t for t in agentic_os.workspace_tools(wsd)}["list_files"]
for n in range(3000):
    (wsd / "web" / "node_modules" / f"p{n // 100}").mkdir(parents=True, exist_ok=True)
    (wsd / "web" / "node_modules" / f"p{n // 100}" / f"f{n}.js").write_text("")
(wsd / "web" / "src").mkdir(); (wsd / "web" / "src" / "app.tsx").write_text("")
listing = lf.call({})
assert "web/src/app.tsx" in listing and "f1.js" not in listing and "web/node_modules" in listing
assert lf.call({"folder": "web/src"}) == "web/src/app.tsx"
assert "f42.js" in lf.call({"folder": "web/node_modules/p0"})  # still reachable when asked for by name
assert lf.call({"folder": "../x"}).startswith("error")
(wsd / "many").mkdir()
for n in range(3000):
    (wsd / "many" / f"file-with-a-long-name-{n:05}.py").write_text("")
listing = lf.call({})
assert len(listing) < agentic_os.LIST_CHARS + 500 and "more files not shown" in listing
# a huge recent tool result is cut when the context is trimmed
cut = agentic_os.trim_tool_output([{"role": "user", "content": [
    {"type": "tool_result", "tool_use_id": "a", "content": "z" * 500_000}]}])
assert len(cut[0]["content"][0]["content"]) < agentic_os.RECENT_CAP + 200 and cut[0]["content"][0]["tool_use_id"] == "a"
shutil.rmtree(wsd)
for env in ("NVIDIA_API_KEY", "NVIDIA_API_KEY_2", "NVIDIA_API_KEY_3", settings.TOKEN, settings.PROVIDER):
    os.environ.pop(env, None)
shutil.rmtree(kdir)
# --- a reply given next to a tool call is kept when the model then ends with an empty turn
class TwoSteps(FakeRunner):
    def __iter__(self):
        yield NS(stop_reason="tool_use", stop_details=None, content=[NS(type="text", text="the report"), NS(type="tool_use")],
                 usage=NS(input_tokens=100, output_tokens=20, cache_read_input_tokens=50))
        yield NS(stop_reason="end_turn", stop_details=None, content=[], usage=NS(input_tokens=200, output_tokens=5))
saved, seen = agentic_os._client, []
agentic_os._client = NS(beta=NS(messages=NS(tool_runner=lambda **kw: TwoSteps(None))))
agentic_os.on_event = seen.append
try:
    assert Agent(name="R", role="r", goal="g", model="claude-opus-5-5", verbose=False).start("x") == "the report"
finally:
    agentic_os._client, agentic_os.on_event = saved, None
# agents are paid in tokens: one event per model call, summed over its steps, charged to the running agent
start = next(e for e in seen if e["type"] == "start")
assert [(e["id"], e["input"], e["output"]) for e in seen if e["type"] == "tokens"] == [(start["id"], 350, 25)]

# --- every company model in examples/ loads, full and lite, and only manages roles that exist
import yaml
for f in Path("examples").glob("*.yaml"):
    cfg = yaml.safe_load(f.read_text()) or {}
    if not cfg.get("roles"):
        continue
    assert all(m in cfg["roles"] for r in cfg["roles"].values() for m in r.get("manages", [])), f
    assert from_yaml(f, verbose=False).agents and from_yaml(f, verbose=False, lite=True).agents, f

# --- several Claude keys: tried in order, moving on when one is limited; the switch can turn moving on off
g = settings.Gateway(tempfile.mkdtemp(), Path(tempfile.mkdtemp()) / "keys.env")
g.restart = lambda: None
g.save({"ANTHROPIC_API_KEY": "key-one-11", "ANTHROPIC_API_KEY_2": "key-two-22"})
g.save({"ANTHROPIC_API_KEY_3": "key-three3"})
assert agentic_os.CLAUDE_KEYS == ["key-one-11", "key-two-22", "key-three3"] and g.state()["switch"] is True
g.save({"ANTHROPIC_API_KEY_2": None})
assert agentic_os.CLAUDE_KEYS == ["key-one-11", "key-three3"]
g.save({}, switch=False)
assert agentic_os.CLAUDE_KEYS == ["key-one-11"] and g.state()["switch"] is False
off = settings.gateway_config(settings.read_providers("examples"),
                              keys={"NVIDIA_API_KEY": "a" * 10, "NVIDIA_API_KEY_2": "b" * 10, settings.SWITCH: "off"})
assert [m["litellm_params"]["api_key"] for m in off["model_list"] if m["model_name"].endswith("ultra-550b-a55b")] == \
    ["os.environ/NVIDIA_API_KEY"]  # switch off: the gateway gets the first key only
g.save({"ANTHROPIC_API_KEY": None, "ANTHROPIC_API_KEY_3": None}, switch=True)
assert agentic_os.CLAUDE_KEYS == [] and "ANTHROPIC_API_KEY" not in os.environ
used = []
def upstream(req):
    used.append(req.headers["x-api-key"])
    return httpx.Response(429 if used[-1] == "a" else 200)
rot = agentic_os._Rotate(["a", "b"], httpx.MockTransport(upstream))
for _ in range(2):
    assert rot.handle_request(httpx.Request("POST", "http://x", content=b"{}")).status_code == 200
assert used == ["a", "b", "b"]

# --- heads lead, teams do the work, and HR recruits new members when the team can't
hdir = Path(tempfile.mkdtemp())
(hdir / "co.yaml").write_text("""
manager: ceo
process: hierarchical
workspace: out/{project}
roles:
  ceo: {name: CEAO, role: chief, manages: [cto, hr_head]}
  cto: {name: CTAO, role: tech lead, department: Engineering, manages: [backend]}
  backend: {name: Backend Dev, role: developer, department: Engineering}
  hr_head: {name: HR Head, role: people lead, department: HR, manages: [recruiter]}
  recruiter: {name: Recruiter, role: recruiter, department: HR}
""")
co = from_yaml(hdir / "co.yaml", topic="T", project="p", verbose=False, model_mode="claude-sonnet-5-5")
by = {a.name: a for a in co.agents}
tool = lambda agent, name: next(t for t in agent.tools if hasattr(t, "to_dict") and t.to_dict()["name"] == name)
assert "LEAD" not in tool(by["CTAO"], "write_file").call({"path": "notes/plan.md", "content": "plan"})
assert "you lead a team" in tool(by["CTAO"], "write_file").call({"path": "app/main.py", "content": "x"})
assert tool(by["Backend Dev"], "write_file").call({"path": "app/main.py", "content": "x"}).startswith("saved")
assert {"find_talent", "read_talent"} <= {t.to_dict()["name"] for t in by["Recruiter"].tools if hasattr(t, "to_dict")}
assert not any(hasattr(t, "to_dict") and t.to_dict()["name"] == "request_hire" for t in by["Backend Dev"].tools)
# a failing specialist reports back to the manager instead of the manager taking over
by["Backend Dev"].start = lambda task: (_ for _ in ()).throw(RuntimeError("context window exceeded"))
out = tool(by["CTAO"], "ask_backend_dev").call({"task": "build it"})
assert "could not finish" in out and "request_hire" in out and "Don't do it yourself" in out
# HR's recruiter designs the hire; the new member joins the CTAO's team and can be handed work
asked, seen = [], []
by["Recruiter"].start = lambda brief: asked.append(brief) or (
    "NAME: UI Designer\nROLE: Designs the interface\nINSTRUCTIONS:\n" + "Use the ui-ux checklist. " * 10)
agentic_os.on_event = seen.append
msg = tool(by["CTAO"], "request_hire").call({"role": "UI designer", "skills": "design systems", "reason": "new UI"})
agentic_os.on_event = None
assert "Hired UI Designer" in msg and "find_talent" in asked[0] and "read_talent" in asked[0] and "CTAO" in asked[0]
hire = next(a for a in co.agents if a.name == "UI Designer")
assert hire.department == "Engineering" and "ui-ux checklist" in hire.instructions and hire.model == "claude-sonnet-5-5"
assert tool(hire, "write_file").call({"path": "web/ui.css", "content": "x"}).startswith("saved")  # does the work
hired_ev = next(e for e in seen if e["type"] == "hired")
assert (hired_ev["name"], hired_ev["manager"], hired_ev["hired_by"]) == ("UI Designer", "CTAO", "Recruiter")
hire.start = lambda task: f"done: {task}"
assert "done: style it" in tool(by["CTAO"], "delegate_parallel").call({"assignments": [{"member": "UI Designer", "task": "style it"}]})
# names stay unique, and the hiring budget holds
tool(by["CTAO"], "request_hire").call({"role": "UI designer", "skills": "s", "reason": "r"})
assert "UI Designer 2" in {a.name for a in co.agents}
co.recruitment.limit = 2
assert "budget" in tool(by["CEAO"], "request_hire").call({"role": "x", "skills": "s", "reason": "r"})
# no recruiter in the run: the hire is made from the request itself
solo = from_yaml(hdir / "co.yaml", topic="T", project="p", verbose=False, only_departments=["Engineering"])
assert solo.recruitment.recruiter is None
assert "Hired Data Engineer" in tool(next(a for a in solo.agents if a.name == "CTAO"), "request_hire").call(
    {"role": "Data engineer", "skills": "SQL", "reason": "migrations"})
assert agentic_os._matching_profile("Data engineer")["name"] == "Data Engineer" and agentic_os._matching_profile("Data analyst")["name"] == "Data Analyst"  # the closest profile wins
# a resumed run gets its hires back, with their memory
again = from_yaml(hdir / "co.yaml", topic="T", project="p", verbose=False)
agentic_os.restore(again, [hired_ev], {"UI Designer": [{"role": "user", "content": "hi"}]}, {})
back = next(a for a in again.agents if a.name == "UI Designer")
assert back.history == [{"role": "user", "content": "hi"}] and back in again.recruitment.teams["CTAO"]
assert "UI Designer" in tool(next(a for a in again.agents if a.name == "CTAO"), "delegate_parallel").call(
    {"assignments": [{"member": "nobody", "task": "x"}]})  # listed as part of the team
# revisions go down the org, not to the head alone; hiring can be switched off in the YAML
assert "Don't make the changes yourself" in agentic_os.REVISION and "delegate_parallel" in agentic_os.REVISION
(hdir / "off.yaml").write_text((hdir / "co.yaml").read_text().replace("process: hierarchical", "process: hierarchical\nhiring: false"))
off = from_yaml(hdir / "off.yaml", topic="T", project="p", verbose=False)
assert off.recruitment is None and not any(hasattr(t, "to_dict") and t.to_dict()["name"] == "request_hire"
                                           for a in off.agents for t in a.tools)
shutil.rmtree(hdir)

# --- the talent catalog: our agent profiles and skills first (bundled), community lists cached for ideas
from agentic_os import talent
loc = talent.local_entries()
assert {"UI Designer", "Product Analyst", "Workflow Engineer"} <= {e["name"] for e in loc if e["kind"] == "agent"}
ui = next(e for e in loc if e["name"] == "UI Designer")
assert ui["source"] == "ours" and ui["skills"][:2] == ["ui-ux-design", "design-md"] and "DESIGN.md" in ui["instructions"]
rea = next(e for e in loc if e["name"] == "reverse-engineer-anything")
assert rea["source"] == "ours" and rea["link"] == "skills/reverse-engineer-anything/SKILL.md"
assert all(e["source"] == "ours" for e in loc)  # every skill and agent lives in this repo, as ours
agents_md = "intro\n## [CodeBot](https://github.com/x/codebot)\nWrites code for you\n<details>\n### Category\nCoding\n### Description\n- Fixes bugs\n### Links\n- x\n</details>\n"
skills_md = "## Contents\n- [Skills](#skills)\n## Skills\n### Design\n- [ui-kit](https://github.com/a/b/tree/main/skills/ui-kit) - Builds accessible UI. *By [@a](https://github.com/a)*\n## Getting Started\n- [nope](https://x) - not a skill\n"
pages = {talent.SOURCES["agent"]: agents_md, talent.SOURCES["skill"]: skills_md}
cdir = Path(tempfile.mkdtemp())
com = talent.community(cdir / "c.json", fetch=lambda url: pages[url])
assert [(e["kind"], e["name"], e["source"]) for e in com] == [("agent", "CodeBot", "community"), ("skill", "ui-kit", "community")]
assert com[0]["category"] == "Coding" and "Fixes bugs" in com[0]["about"] and com[1]["about"] == "Builds accessible UI."
assert talent.community(cdir / "c.json", fetch=lambda url: 1 / 0) == com  # fresh cache: no download
assert talent.community(cdir / "none.json", fetch=lambda url: 1 / 0) == []  # offline, no cache: just ours
cat = loc + com
assert [e["name"] for e in talent.search("ui design", cat, 2)] == ["UI Designer", "ui-ux-design"]  # ours first
assert talent.search("reverse engineer an app", cat, 1)[0]["name"] == "reverse-engineer-anything"
assert talent.guide_urls("https://github.com/a/b/tree/main/skills/ui-kit") == [
    "https://raw.githubusercontent.com/a/b/main/skills/ui-kit/SKILL.md", "https://raw.githubusercontent.com/a/b/main/skills/ui-kit/README.md"]
assert talent.guide_urls("https://github.com/a/b")[0] == "https://raw.githubusercontent.com/a/b/HEAD/SKILL.md"
guide = talent.read_guide("reverse-engineer-anything", cat)
assert guide.startswith("[skills/reverse-engineer-anything/") and "references/runtime-observation.md" in guide[:2000]  # notes listed first
assert "# " in talent.read_guide("skills/reverse-engineer-anything/references/environments.md")
assert talent.read_guide("skills/../../README.md").startswith("No bundled file")  # nothing outside the package
assert "workflow-automation" in talent.read_guide("Workflow Engineer", cat)
assert "SKILL body" in talent.read_guide("ui-kit", cat, fetch=lambda url: "SKILL body" if url.endswith("SKILL.md") else 1 / 0)
assert "Nothing called" in talent.read_guide("missing", cat)
assert agentic_os._matching_profile("UI designer")["name"] == "UI Designer"
assert agentic_os._matching_profile("QA engineer")["name"] == "QA Engineer" and agentic_os._matching_profile("Blockchain engineer") is None
shutil.rmtree(cdir)
# no HR in the run: a role we have a profile for is hired from it
hdir = Path(tempfile.mkdtemp())
(hdir / "co.yaml").write_text("manager: cto\nprocess: hierarchical\nroles:\n  cto: {name: CTAO, role: lead, manages: [dev]}\n  dev: {name: Dev, role: developer}\n")
solo = from_yaml(hdir / "co.yaml", topic="T", verbose=False)
cto = next(a for a in solo.agents if a.name == "CTAO")
assert "Hired UI Designer" in tool(cto, "request_hire").call({"role": "UI designer", "skills": "css", "reason": "restyle"})
assert "DESIGN.md" in next(a for a in solo.agents if a.name == "UI Designer").instructions
_ui_hire = next(a for a in solo.agents if a.name == "UI Designer")
assert "- ui-ux-design:" in _ui_hire.instructions and "## Skill:" not in _ui_hire.instructions  # listed, opened when needed
assert any(hasattr(x, "to_dict") and x.to_dict()["name"] == "read_talent" for x in _ui_hire.tools)  # so its use is recorded
_on = {"context7": True, "fetch": True, "playwright": True, "chrome-devtools": True}
assert agentic_os.hire_mcp("QA Engineer Test Runner", _on) == ["playwright", "chrome-devtools"]
assert agentic_os.hire_mcp("Senior Backend Engineer", _on) == ["context7", "fetch"]
assert agentic_os.hire_mcp("Frontend Developer", {"context7": True}) == ["context7"]  # only servers the team turned on
assert agentic_os.hire_mcp("Payroll Specialist", _on) == []
assert agentic_os.hire_mcp("Market Research Analyst", {"fetch": True, "obscura": True}) == ["fetch", "obscura"]
assert agentic_os.hire_mcp("Market Research Analyst", {"fetch": True}) == ["fetch"]
assert agentic_os.hire_mcp("Senior Backend Engineer", {**_on, "codegraph": True}) == ["context7", "codegraph", "fetch"]
_cg = agentic_os.mcp_servers.CATALOG["codegraph"]["command"]
assert "--no-telemetry" in _cg and "CODEGRAPH_TELEMETRY=0" in _cg and "--local-only" in _cg and "{workspace}" in _cg
assert "codegraph" in yaml.safe_load(open("examples/software_company.yaml"))["roles"]["backend_dev"]["mcp"]
_sc = yaml.safe_load(open("examples/software_company.yaml"))
assert _sc["mcp"].get("obscura") and "obscura" in _sc["roles"]["business_analyst"]["mcp"]
assert "verification-before-completion" in agentic_os.hire_skills("Senior Backend Engineer") and agentic_os.hire_skills("Payroll Specialist") == []
assert talent.skill_texts("nothing named here") == "" and "## Skill: data-pipelines" in talent.skill_texts("the data-pipelines skill")
assert len(talent.local_entries()) > 90  # profiles from every company model, plus ours
shutil.rmtree(hdir)

# --- heads split work into small pieces; extra pieces for one member go to copies of them, in parallel
dev = Agent(name="Frontend Dev", role="developer", instructions="build screens", tools=[], verbose=False,
            model="claude-sonnet-5-5")
qa = Agent(name="QA", role="tester", verbose=False)
together, ran = threading.Barrier(3, timeout=5), []
def piece(self, task):
    ran.append((self.name, task))
    if task.startswith("screen"):
        together.wait()  # all three screens must be in progress at once
    return f"{self.name} did {task}"
saved_start = Agent.start
Agent.start = piece
try:
    dp = agentic_os.team_tool([dev, qa])
    out = dp.call({"assignments": [{"member": "Frontend Dev", "task": f"screen {i}"} for i in (1, 2, 3)] +
                                  [{"member": "QA", "task": "test login"}]})
    assert sorted(n for n, _ in ran) == ["Frontend Dev", "Frontend Dev #2", "Frontend Dev #3", "QA"]
    assert "Frontend Dev #3 did screen 3" in out and "QA did test login" in out
    w2 = dev._workers[2]
    assert (w2.instructions, w2.role, w2.model, w2.department) == ("build screens" + agentic_os.HELPER_NOTE.format(name="Frontend Dev"), "developer", "claude-sonnet-5-5", None)
    assert "change only the files it names" in w2.instructions and "acceptance criteria" in w2.instructions
    ran.clear(); together = threading.Barrier(2, timeout=5)
    dp.call({"assignments": [{"member": "Frontend Dev", "task": "screen 4"}, {"member": "Frontend Dev", "task": "screen 5"}]})
    assert dev._workers[2] is w2 and ("Frontend Dev #2", "screen 5") in ran  # the same copy, with its memory
    assert "too many" in dp.call({"assignments": [{"member": "QA", "task": "t"}] * (agentic_os.MAX_PIECES + 1)})
    # more than 8 pieces in one call: all accepted, 12 helper copies at work at the same moment
    assert agentic_os.MAX_PIECES >= 32 and agentic_os.MAX_PARALLEL >= 16
    ran.clear(); together = threading.Barrier(12, timeout=10)
    out = dp.call({"assignments": [{"member": "Frontend Dev", "task": f"screen {i}"} for i in range(1, 13)]})
    assert "error" not in out and len(ran) == 12 and "Frontend Dev #12 did screen 12" in out
    assert "send every piece that is ready in one delegate_parallel call" in agentic_os.MANAGER_NOTE
finally:
    Agent.start = saved_start
# commands share MAX_COMMANDS slots across the run
assert agentic_os.MAX_COMMANDS >= 2 and isinstance(agentic_os._commands, threading.BoundedSemaphore)
# run_command: real output from a sandbox that can write only the project folder and sees no keys
if shutil.which("bwrap"):
    import tempfile
    box = Path(tempfile.mkdtemp())
    run = agentic_os.command_tool(box, network=False)
    os.environ["NVIDIA_API_KEY_SANDBOX_TEST"] = "secret"
    out = run.call({"command": "echo hi > a.txt; cat a.txt; echo x > /etc/agentic-test; env | grep -c SANDBOX_TEST; ls -A ~"})
    assert out.startswith("exit code: 0") and "hi" in out and "Read-only file system" in out and "\n0\n" in out
    assert (box / "a.txt").read_text() == "hi\n" and not Path("/etc/agentic-test").exists()
    assert "timeout" in run.call({"command": "sleep 3", "timeout": 1})
    assert "characters cut" in run.call({"command": "yes | head -c 100000"})
    assert "exit code: 3" in run.call({"command": "exit 3"})
    assert "no network" in run.to_dict()["description"]
    os.environ.pop("NVIDIA_API_KEY_SANDBOX_TEST")
    shutil.rmtree(box)
assert "small, self-contained pieces" in agentic_os.MANAGER_NOTE and "small, self-contained pieces" in agentic_os.REVISION

# --- a gateway 429 that names its cooldown only in the message gets a retry-after the SDK waits out
cool = lambda req: httpx.Response(429, json={"error": {"message": "No deployments available for selected model, "
                                                           "Try again in 60 seconds. All deployments ... cooldown"}})
r = agentic_os._Limited(2, httpx.MockTransport(cool), count_keys=True).handle_request(httpx.Request("POST", "http://gw/v1/messages"))
assert 61 <= float(r.headers["retry-after"]) <= 70 and "Try again" in r.text  # body still readable by the SDK
r = agentic_os._Limited(2, httpx.MockTransport(lambda req: httpx.Response(429, text="slow down")), count_keys=True) \
    .handle_request(httpx.Request("POST", "http://gw/v1/messages"))
assert float(r.headers["retry-after"]) >= agentic_os.RATE_WAIT_S
r = agentic_os._Limited(2, httpx.MockTransport(lambda req: httpx.Response(429, headers={"retry-after": "3"})),
                        count_keys=True).handle_request(httpx.Request("POST", "http://gw/v1/messages"))
assert r.headers["retry-after"] == "3"  # the server's own header is kept
assert agentic_os.GATEWAY_RETRIES * 60 >= 600  # enough tries to outlast several cooldowns

# --- router replies: a task that asks for its own format (an HR hire) used to be done instead of rated
assert agentic_os.parse_route([NS(type="text", text="TIER: **standard**\nREASON: normal work")]) == ("standard", "normal work")
assert agentic_os.parse_route([NS(type="thinking", thinking="... TIER: simple\nREASON: tiny"),
                               NS(type="text", text="")]) == ("simple", "tiny")
try:
    agentic_os.parse_route([NS(type="text", text="NAME: Senior Backend Engineer\nROLE: builds things")])
    raise AssertionError("no tier should raise")
except ValueError:
    pass

# --- read_file takes a line limit and list_files a path=, as agents used to other file tools call them
_ws = Path(tempfile.mkdtemp())
(_ws / "sub").mkdir(); (_ws / "sub" / "a.txt").write_text("1\n2\n3\n4\n")
_w, _r, _l = workspace_tools(_ws) if "workspace_tools" in globals() else agentic_os.workspace_tools(_ws)
assert _r.call({"path": "sub/a.txt", "limit": "2"}).endswith("1\n2\n") and "characters 0-4 of 8" in _r.call({"path": "sub/a.txt", "limit": 2})
assert _r.call({"path": "sub/a.txt"}) == "1\n2\n3\n4\n"
assert _l.call({"path": "sub"}) == "sub/a.txt" == _l.call({"folder": "sub"})
shutil.rmtree(_ws)

# --- a reply that only announces a step ("Let me read the file:") gets pushed to act; memory keeps the last tasks
_t = lambda text, sr="end_turn", tool=False: NS(stop_reason=sr, content=[NS(type="text", text=text)] +
                                                ([NS(type="tool_use")] if tool else []))
assert agentic_os.stalled(_t("Let me first read the current files to understand their structure:"))
assert agentic_os.stalled(_t("Now I have a clear picture. Let me update the security.py file with the function."))
assert not agentic_os.stalled(_t("Let me read it:", tool=True)) and not agentic_os.stalled(_t("Let me read it:", "tool_use"))
assert not agentic_os.stalled(_t("Fixed the import in app/main.py and saved it. Tests: 12 passed."))
assert not agentic_os.stalled(_t(""))
_steps = []
class _NudgeRunner(FakeRunner):
    def __init__(self, msg, messages):
        super().__init__(msg); self._params = {"messages": messages + [{"role": "assistant", "content": msg.content}]}
def _nudge_runner(**kw):
    _steps.append(kw["messages"])
    text = "Let me read the files:" if len(_steps) == 1 else "Done: saved x.py"
    return _NudgeRunner(NS(stop_reason="end_turn", stop_details=None, content=[NS(type="text", text=text)]), kw["messages"])
_saved_client = agentic_os._client
agentic_os._client = NS(beta=NS(messages=NS(tool_runner=_nudge_runner)))
try:
    _dev = Agent("Dev", model="claude-sonnet-5-5", verbose=False)
    _dev.history = [{"role": "user", "content": f"t{i}"} if i % 2 == 0 else {"role": "assistant", "content": "a"}
                    for i in range(60)]
    assert _dev.start("fix it") == "Done: saved x.py" and len(_steps) == 2
    assert _steps[1][-1]["content"] == agentic_os.NUDGE and _steps[1][-2]["role"] == "assistant"
    assert len(_steps[0]) == 2 * agentic_os.MEMORY_TURNS + 1  # only the last tasks are sent
    assert len(_dev.history) == 2 * agentic_os.MEMORY_TURNS and _dev.history[-1]["content"] == "Done: saved x.py"
finally:
    agentic_os._client = _saved_client

# --- a model the provider refuses (NVIDIA 400 "DEGRADED") is skipped: the task goes to the nearest other tier
import anthropic, httpx as _hx
agentic_os.load_providers(Path("examples"))
_prov = next(k for k in agentic_os.TIER_SETS if k != "claude")
_top, _mid = agentic_os.TIER_SETS[_prov]["complex"][0], agentic_os.TIER_SETS[_prov]["standard"][0]
def _refuse(code):
    return anthropic.BadRequestError("Error code: 400", response=_hx.Response(code, request=_hx.Request("POST", "http://g")), body=None)
_used, _saved_route = [], agentic_os.route
agentic_os.route = lambda agent, prompt, tiers="claude": ("complex", "hard")
try:
    _ceo = Agent("Boss", model=f"auto:{_prov}", verbose=False)
    def _fake_call(model, effort, prompt):
        _used.append(model)
        if model == _top: raise _refuse(400)
        return NS(stop_reason="end_turn", stop_details=None, content=[NS(type="text", text="planned")])
    _ceo._call = _fake_call
    agentic_os._down.clear()
    assert _ceo.start("plan it") == "planned" and _used == [_top, _mid]
    _used.clear(); assert _ceo.start("again") == "planned" and _used == [_mid]  # known down: not tried again
    agentic_os._down.clear(); _used.clear()
    _ceo._call = lambda model, effort, prompt: (_used.append(model), (_ for _ in ()).throw(_refuse(400)))[1]
    try:
        _ceo.start("bad request"); raise AssertionError("should fail")
    except anthropic.BadRequestError:
        assert len(_used) == 3  # every tier refused it: the request is the problem, and the run says so
    # complex refused, standard's reply cut off: return what there is, not escalate back to the refused model forever
    agentic_os._down.clear(); _used.clear()
    def _cut(model, effort, prompt):
        _used.append(model)
        if model == _top: raise _refuse(400)
        return NS(stop_reason="max_tokens", stop_details=None, content=[NS(type="text", text="partial")])
    _ceo._call = _cut
    assert _ceo.start("long plan") == "partial" and _used == [_top, _mid]
finally:
    agentic_os.route = _saved_route; agentic_os._down.clear()

# --- skills on team roles: a short list plus read_talent; templates open whole; the bundled design and animation skills
from agentic_os import talent as _tal
_sw = from_yaml("examples/software_company.yaml", verbose=False)
_fe = next(a for a in _sw.agents if a.name == "Frontend Dev")
assert "- design-md:" in _fe.instructions and "- javascript-animation:" in _fe.instructions
assert "## Skill:" not in _fe.instructions  # guides open on demand, not pasted into every prompt
assert any(hasattr(t, "to_dict") and t.to_dict()["name"] == "read_talent" for t in _fe.tools)
assert agentic_os.skills_note(["no-such-skill"]) == (None, None)
_lite = from_yaml("examples/software_company.yaml", verbose=False, lite=True)
assert "- design-md:" in next(a for a in _lite.agents if a.name == "CPAO").instructions  # the UX Designer's skills
_starter = _tal.read_guide("skills/javascript-animation/templates/starter.html")
assert len(_starter) > _tal.SKILL_CHARS and _starter.rstrip().endswith("</html>")
assert "templates/starter.html" in _tal.read_guide("javascript-animation")
assert _tal.read_guide("skills/../../etc/passwd.md").startswith("No bundled file")
from agentic_os import workflows as _wfb, mcp_servers as _mcb
_skills_on_disk = {d.name for d in Path("agentic_os/skills").iterdir() if (d / "SKILL.md").exists()}
for _n, _w in _wfb.BUILTIN.items():  # every built-in workflow names skills and MCP servers that exist
    for _what, _sk, _mc in _w["steps"]:
        assert set(_sk) <= _skills_on_disk and set(_mc) <= set(_mcb.CATALOG), (_n, _what)
assert {"markitdown", "repomix", "git", "sequential-thinking", "tavily", "exa", "firecrawl"} <= set(_mcb.CATALOG)
assert all(c.get("url", "https://").startswith("https://") and all(k.isupper() for k in c.get("env", [])) for c in _mcb.CATALOG.values())
_cat = _tal.read_guide("skills/design-md/references/catalog.md")
assert "awesome-design-md/blob/" in _cat and "`stripe`" in Path("agentic_os/skills/design-md/references/catalog.md").read_text()

# --- skills and agents stay reconciled: every profile parses, every skill named anywhere exists, none is orphaned
import glob as _glob
_E = _tal.local_entries(); _S = {e["name"] for e in _E if e["kind"] == "skill"}
assert all(e["name"] and e["about"] for e in _E if e["kind"] == "agent"), "an agent profile header doesn't parse"
assert all(e["about"] for e in _E if e["kind"] == "skill"), [e["name"] for e in _E if e["kind"] == "skill" and not e["about"]]
_named = {s for e in _E if e["kind"] == "agent" for s in e["skills"]}
for _f in _glob.glob("examples/*.yaml"):
    _named |= {s for r in ((yaml.safe_load(open(_f)) or {}).get("roles") or {}).values() for s in r.get("skills") or []}
assert _named <= _S, _named - _S
assert _S <= _named, _S - _named  # every skill is used by some role or profile

# --- skills' own scripts and data run in place: the skills folder is visible, read-only, in the sandbox
if shutil.which("bwrap"):
    _box = Path(tempfile.mkdtemp())
    _out = agentic_os.command_tool(_box, network=False).call(
        {"command": 'test -r "$SKILLS_DIR/docx/SKILL.md" && echo readable; touch "$SKILLS_DIR/x" 2>/dev/null || echo read-only'})
    assert "readable" in _out and "read-only" in _out, _out

# --- MCP servers: specs from the catalog or the YAML, tools wrapped for every provider, failures reported not fatal
from agentic_os import mcp_servers as _mcp
assert _mcp.spec("context7", True)["command"].startswith("npx")
assert _mcp.spec("mine", {"command": "my-server --stdio"})["command"] == "my-server --stdio"
for _bad in [("nothing", True), ("context7", "yes")]:
    try:
        _mcp.spec(*_bad); raise AssertionError("should refuse")
    except ValueError:
        pass
class _FakeServer:
    error, session, name = None, True, "context7"
    tools = [NS(name="query-docs", description="Docs", input_schema={"type": "object", "properties": {"q": {"type": "string"}}}),
             NS(name="read_file", description="clashes with ours", input_schema={"type": "object"})]
    def call(self, tool, args): return f"{tool}:{args}"
_saved_server = _mcp.server
try:
    _mcp.server = lambda name, cfg, ws: _FakeServer()
    _t = _mcp.tools_for(["context7"], {"context7": True}, Path(tempfile.mkdtemp()), taken={"read_file"})
    assert [x.to_dict()["name"] for x in _t] == ["query-docs", "context7_read_file"]  # a clash gets the server's name
    _evs = []; agentic_os.on_event = _evs.append
    assert _t[0].call({"q": "fastapi"}) == "query-docs:{'q': 'fastapi'}"
    agentic_os.on_event = None
    assert [(e["phase"], e["server"], e["tool"]) for e in _evs] == [("start", "context7", "query-docs"), ("done", "context7", "query-docs")]
    assert _evs[1]["ok"] and _evs[0]["call"] == _evs[1]["call"]  # the Workflow tab pairs them: in use now, then used
    _down = _FakeServer(); _down.error, _down.session = "no network", None
    _mcp.server = lambda name, cfg, ws: _down
    _said = []
    assert _mcp.tools_for(["fetch"], {"fetch": True}, Path(tempfile.mkdtemp()), report=_said.append) == []
    assert "isn't available" in _said[0]  # the run carries on without it
    try:
        _mcp.tools_for(["github"], {"fetch": True}, Path(tempfile.mkdtemp())); raise AssertionError("should refuse")
    except ValueError:
        pass
finally:
    _mcp.server = _saved_server
_sw = yaml.safe_load(open("examples/software_company.yaml"))
assert all(set(r.get("mcp") or []) <= set(_sw["mcp"]) for r in _sw["roles"].values())
assert "--unshare-net" not in agentic_os.sandbox_argv(Path(tempfile.mkdtemp()), "true", network=True)
_rel = agentic_os.sandbox_argv("examples/output/x", "true")  # team workspaces are relative; bwrap needs absolute
assert all(not a.startswith("examples/") for a in _rel) and str(Path("examples/output/x").resolve()) in _rel

# --- the Workflow tab: opening a skill is recorded; the page gets each role's skills and MCP servers
_evs = []; agentic_os.on_event = _evs.append
_tal.read_talent_tool().call({"name_or_link": "systematic-debugging"})
_tal.read_talent_tool().call({"name_or_link": "skills/docx/scripts/office/soffice.py"})
_tal.read_talent_tool().call({"name_or_link": "no-such-thing"})
agentic_os.on_event = None
assert [e["skill"] for e in _evs if e["type"] == "skill"] == ["systematic-debugging", "docx"]
from agentic_os import ui as _ui
_setup = _ui.config(Path("examples/software_company.yaml").resolve(), Path("examples/software_company.yaml").read_text())["setup"]
_be = next(r for r in _setup["roles"] if r["key"] == "backend_dev")
assert _be["boss"] == "CTAO" and "context7" in _be["mcp"] and "test-driven-development" in _be["skills"]
assert _setup["qa"] == "QA Engineer" and _setup["top"] == "CEAO" and set(_setup["mcp"]) >= {"context7", "playwright"}
assert all(_setup["skills"][s] != "(not in the catalog)" for s in _setup["skills"])

# --- super team: a designed team YAML is checked, normalized and saved beside the other teams
# a value with a colon in it (common when the idea comes from a requirements document) is quoted, not refused
from agentic_os.team_builder import repair_yaml as _repair
_bad = "title: Groom: Flow\nroles:\n  ceo:\n    goal: Ship v1: booking \"fast\"\n    instructions: |\n      Phase 1: plan.\n"
_ok = yaml.safe_load(_repair(_bad))
assert _ok["title"] == "Groom: Flow" and _ok["roles"]["ceo"]["goal"] == 'Ship v1: booking "fast"'
assert _ok["roles"]["ceo"]["instructions"] == "Phase 1: plan.\n"
# designed in steps (structure, then each department's briefs), so no reply has to hold the whole team
_depts = {"Engineering": ("cto", ["backend_dev", "qa_engineer", "tech_writer"]), "Product": ("cpo", ["ux_designer", "pm"]),
          "HR": ("hr_head", ["recruiter", "onboarder"]), "Legal": ("legal_head", ["counsel", "privacy"]),
          "Growth": ("cmo", ["writer", "seo"]), "Security": ("ciso", ["appsec", "auditor"])}
_outline = ("Let me plan: title: draft\n```yaml\ntitle: Draft\n```\nNow the final one:\n```yaml\ntitle: Acme: Agents\n"
            "topic: An agent platform\nproject: acme\nqa: qa_engineer\nceo_goal: Ship it\nceo_instructions: |\n  Phase 1: plan.\n"
            "departments:\n" + "".join(f"  - department: {d}\n    head: {{key: {h}, name: Head of {d}, role: lead}}\n    team:\n" +
            "".join(f"      - {{key: {k}, name: {k.title()}, role: does {k}}}\n" for k in team) for d, (h, team) in _depts.items()) + "```")
_asked = []
class _FakeDesigner:
    def __init__(self, *a, **k): pass
    def start(self, prompt):
        _asked.append(prompt)
        if "Design the structure" in prompt: return _outline
        keys = prompt.split("each of these role keys: ")[1].split(".\n")[0].split(", ")
        if "Engineering" in prompt and not any("Your last reply" in x and "Engineering" in x for x in _asked):
            keys = keys[:-1]  # forgets one the first time: asked again, told which
        return "```yaml\n" + "".join(f"{k}:\n  skills: [ui-ux-design, nope]\n  instructions: |\n    Do {k}: save {k}/x.md\n" for k in keys) + "```"
_saved_agent = agentic_os.Agent
agentic_os.Agent = _FakeDesigner
try:
    _txt, _cfg = _tb.design("an agent platform", "examples", brief="## Attached material\nNeeds SSO: yes")
finally:
    agentic_os.Agent = _saved_agent
assert _cfg["title"] == "Acme: Agents" and _cfg["qa"] == "qa_engineer" and len(_cfg["roles"]) == 1 + 6 + 13
assert _cfg["roles"]["ceo"]["manages"] == [h for h, _ in _depts.values()] and "Phase 1" in _cfg["roles"]["ceo"]["instructions"]
assert _cfg["roles"]["tech_writer"]["instructions"].startswith("Do tech_writer") and _cfg["roles"]["appsec"]["department"] == "Security"
assert _cfg["roles"]["pm"]["skills"] == ["ui-ux-design"]  # unknown skills dropped
assert yaml.safe_load(_txt)["roles"]["cto"]["manages"] == ["backend_dev", "qa_engineer", "tech_writer"]
assert len(_asked) == 1 + 6 + 1 and all("Needs SSO" in x for x in _asked)  # the requirements reach every step
# the Super team page's options: checked, turned into rules for every step, and written into the team file
_o = _tb.clean_options({"size": "huge", "include": ["Data", "Ops"], "skip": ["Sales", "Data"], "stack": "Go  +  Postgres", "compliance": ["HIPAA"],
                        "qa": False, "hiring": False, "max_hires": "99", "mcp": ["fetch"], "workflow": "saas-mvp", "notes": "x" * 999, "evil": 1})
assert _o["size"] == "balanced" and _o["skip"] == ["Sales"] and _o["stack"] == "Go + Postgres" and _o["max_hires"] == 20 and len(_o["notes"]) == 300 and "evil" not in _o
_rules = _tb.options_brief(_o)
assert "Include these departments" in _rules and "Leave out these departments" in _rules and "HIPAA" in _rules and "No QA step" in _rules and "Workflow to follow: saas-mvp" in _rules
_asked.clear(); agentic_os.Agent = _FakeDesigner
try:
    _txt2, _cfg2 = _tb.design("an agent platform", "examples", options={"stack": "Go + Postgres", "mcp": ["fetch"], "qa": False, "hiring": False, "size": "large"})
finally:
    agentic_os.Agent = _saved_agent
assert all("Go + Postgres" in x for x in _asked) and "7 to 10 departments" in _asked[0] and "Always include HR" not in _asked[0]  # rules and size reach the designer
_offered = _asked[1].split("MCP servers you may assign:")[1]
assert "- playwright:" not in _offered and "- fetch:" in _offered  # only the allowed MCP servers are offered
assert _cfg2["qa"] is False and _cfg2["hiring"] is False and "# Options: size: large" in _txt2 and "stack: Go + Postgres" in _txt2
assert _tb.check_outline(_tb._load(_tb.extract_yaml(_outline))[0], "compact") == []  # 6 departments fit compact (3 to 6)
assert "use 5 to 10" in " ".join(_tb.check_outline({"departments": [], "ceo_instructions": "x"}, "large"))
import base64
from agentic_os import team_builder as _tb
_good = yaml.safe_load(Path("examples/software_company.yaml").read_text())
assert _tb.check(_good) == []
_bad = {"manager": "ceo", "roles": {"ceo": {"name": "CEAO", "role": "x", "instructions": "y", "manages": ["ghost", "a"]},
        "a": {"name": "A", "role": "r", "instructions": "i", "department": "D", "manages": ["ceo"]},
        "lost": {"name": "A", "role": "r", "instructions": "i"}}}
_errs = " | ".join(_tb.check(_bad))
for _want in ("ghost, which is not defined", "top role ceo must not have a manager", "no department", "not reachable", "unique"):
    assert _want in _errs, (_want, _errs)
assert _tb.extract_yaml("Here you go:\n```yaml\ntitle: X\nroles: {}\n```\nthanks").startswith("title: X")
assert _tb.extract_yaml("Sure.\ntitle: X\nroles: {}").startswith("title: X")
_norm = _tb.normalize(yaml.safe_load(Path("examples/software_company.yaml").read_text()) | {"project": "My Idea!"}, "an idea")
_norm["roles"]["backend_dev"]["skills"].append("not-a-skill"); _norm["roles"]["backend_dev"]["mcp"].append("not-a-server")
_norm = _tb.normalize(_norm, "an idea")
assert "not-a-skill" not in _norm["roles"]["backend_dev"]["skills"] and "not-a-server" not in _norm["roles"]["backend_dev"]["mcp"]
assert _norm["workspace"] == "output/{project}" and _norm["project"] == "my-idea" and set(_norm["mcp"]) <= set(agentic_os.mcp_servers.CATALOG)
_sdir = Path(tempfile.mkdtemp())
_p1 = _tb.save(_tb.dump(_norm, "an idea"), _norm, _sdir); _p2 = _tb.save(_tb.dump(_norm, "an idea"), _norm, _sdir)
assert _p1.name == "my-idea_team.yaml" and _p2.name == "my-idea_team_2.yaml"  # never over an existing team
assert _tb.save("x", _norm, _sdir, write=False).name == "my-idea_team_3.yaml" and not (_sdir / "my-idea_team_3.yaml").exists()  # the server names it, the database keeps it
import agentic_os.cli as _cli
_argv = sys.argv; sys.argv = ["agentic-os", str(_sdir / "gone_team.yaml")]
try:
    _cli.main(); raise AssertionError("expected an exit")
except SystemExit as e:
    assert "No such team" in str(e)  # not on disk and not in a database beside it
finally:
    sys.argv = _argv
assert from_yaml(_p1, verbose=False).agents  # the saved team runs

# --- encryption at rest: the catalog, team YAMLs and providers.yaml are sealed with the key file's secret
import sqlite3 as _sq
from agentic_os import vault as _vault
from agentic_os.store import Store as _VS
_vd = Path(tempfile.mkdtemp()); _vdb = _vd / "agentic-os.db"
_plain = _VS(_vdb)  # an older, plain database with rows in it
_plain.save_team("co.yaml", "roles:\n  ceo:\n    role: Secret plan\n"); _plain.add_catalog("skill", "s1", {"about": "Secret skill"}, "Secret body"); _plain.save_config("providers.yaml", "p: {label: Secret}")
_kf = _vd / "db.key"; _kf.write_text("a long test secret, not a real one\n"); os.chmod(_kf, 0o600)
os.environ["AGENTIC_OS_DB_KEY_FILE"] = str(_kf)
try:
    _sec = _vault.load_secret(); _enc = _VS(_vdb, _sec)  # opening with the key seals what was plain
    assert _enc.encrypted() and _enc.team("co.yaml").endswith("Secret plan\n") and _enc.catalog("skill")[0]["data"]["about"] == "Secret skill"
    assert _enc.catalog("skill")[0]["body"] == "Secret body" and _enc.config("providers.yaml") == "p: {label: Secret}"
    _enc.add_catalog("workflow", "w1", {"about": "Secret flow", "steps": []}); _enc.sync_teams([("new.yaml", "roles: {x: {role: Secret new}}", time.time())])
    _raw = _sq.connect(_vdb); _dump = "\n".join(str(r) for t in ("catalog", "teams", "config") for r in _raw.execute(f"SELECT * FROM {t}"))
    assert "Secret" not in _dump and _dump.count(_vault.PREFIX) >= 6  # nothing readable in the file
    assert _raw.execute("SELECT name FROM catalog WHERE kind = 'workflow'").fetchone()[0] == "w1"  # names stay plain, for lookups
    assert "roles: {x: {role: Secret new}}" == _enc.team("new.yaml")
    try:
        _VS(_vdb); raise AssertionError("opened without its key")
    except ValueError as e:
        assert "encrypted" in str(e)
    try:
        _VS(_vdb, b"a different secret entirely"); raise AssertionError("opened with a wrong key")
    except ValueError as e:
        assert "doesn't match" in str(e)
    os.chmod(_kf, 0o644)
    try:
        _vault.load_secret(); raise AssertionError("a key file others can read was accepted")
    except ValueError as e:
        assert "chmod 600" in str(e)
    os.chmod(_kf, 0o600); _kf.write_text("short")
    try:
        _vault.load_secret(); raise AssertionError("a short key was accepted")
    except ValueError as e:
        assert "too short" in str(e)
finally:
    del os.environ["AGENTIC_OS_DB_KEY_FILE"]
assert _vault.key_file() is None or _vault.key_file() == Path("~/.config/agentic-os/db.key").expanduser()

# The installer: the latest release from GitHub, checked against its digest, never a stealth build (no network here)
import hashlib as _hl, io as _io, tarfile as _tf
from agentic_os import tools as _tools
_bin = Path(tempfile.mkdtemp())
def _fake_release(version, body=None, digest=None):
    buf = _io.BytesIO()
    with _tf.open(fileobj=buf, mode="w:gz") as t:
        for n, data in (("obscura", f"#!/bin/sh\necho obscura {version}\n"), ("obscura-worker", "#!/bin/sh\n"),
                        ("../evil", "x")):
            info = _tf.TarInfo(n); raw = data.encode(); info.size = len(raw); info.mode = 0o755
            t.addfile(info, _io.BytesIO(raw))
    data = body if body is not None else buf.getvalue()
    name = _tools.obscura_asset()
    url = "https://example.invalid/" + name
    _tools._get = lambda u, timeout=30: _io.BytesIO(data) if u == url else (_ for _ in ()).throw(AssertionError(u))
    assets = [{"name": name, "browser_download_url": url, "digest": digest or "sha256:" + _hl.sha256(buf.getvalue()).hexdigest()},
              {"name": name.replace(".tar.gz", "-stealth.tar.gz"), "browser_download_url": "x", "digest": "sha256:0"}]
    return {"tag_name": "v" + version, "assets": assets}
if _tools.obscura_asset():
    _log = []
    assert _tools.install_obscura(_fake_release("0.2.9"), dest=_bin, log=_log.append) == "0.2.9"
    assert (_bin / "obscura").is_file() and (_bin / "obscura-worker").is_file() and not (_bin.parent / "evil").exists()
    assert not (_bin / "obscura").is_symlink() and (_bin / "obscura").stat().st_mode & 0o111
    _tools._get = lambda *a, **k: (_ for _ in ()).throw(AssertionError("downloaded while up to date"))
    assert _tools.install_obscura({"tag_name": "v0.2.9", "assets": []}, dest=_bin, log=_log.append) == "0.2.9"
    assert _tools.install_obscura(_fake_release("0.3.0"), dest=_bin, log=_log.append) == "0.3.0"  # newer: updated
    try:
        _tools.install_obscura(_fake_release("0.4.0", body=b"tampered"), dest=_bin, log=_log.append); raise AssertionError
    except RuntimeError as e:
        assert "checksum" in str(e)
    assert _tools.installed_version(_bin / "obscura") == "0.3.0"  # a bad download leaves the old one in place
os.environ["AGENTIC_OS_NO_INSTALL"] = "1"
_tools.latest_release = lambda *a: (_ for _ in ()).throw(AssertionError("installed despite AGENTIC_OS_NO_INSTALL"))
_tools.ensure_tools(log=lambda s: None)
assert agentic_os.mcp_servers.CATALOG["obscura"]["command"] == "obscura mcp --slim" and "stealth" not in agentic_os.mcp_servers.CATALOG["obscura"]["command"]
# Skills from awesome-llm-apps: in the catalog with their descriptions, licence and notice, scripts run from $SKILLS_DIR
from agentic_os.talent import local_entries as _le
_new = {e["name"]: e for e in _le() if e["kind"] == "skill" and e["name"] in ("scope-creep-detector", "dependency-doctor", "commit-archaeologist", "shift-brief")}
assert len(_new) == 4 and all(len(e["about"]) > 60 for e in _new.values()), {k: e["about"][:40] for k, e in _new.items()}
for _n in _new:
    _d = Path(agentic_os.__file__).parent / "skills" / _n
    assert (_d / "LICENSE").is_file() and (_d / "NOTICE").is_file() and "$SKILLS_DIR/" + _n + "/scripts/" in (_d / "SKILL.md").read_text()
# AGENTIC_OS_SANDBOX=gvisor: the same layout as bwrap, as a rootless gVisor container (no runsc needed to check the spec)
import json as _json
_gw = Path(tempfile.mkdtemp())
_bw = agentic_os.sandbox_argv(_gw, "echo hi", network=False)
assert _bw[0] == "bwrap"
_ga = agentic_os.gvisor_argv(_bw)
_cid = _ga[-1]
assert _ga[0] == "runsc" and "--rootless" in _ga and "--network=none" in _ga and _ga[-4:-1] == ["run", "--bundle", str(Path.home() / ".cache/agentic-os/gvisor" / _cid)]
_spec = _json.loads((Path(_ga[-2]) / "config.json").read_text())
_mt = {m["destination"]: m for m in _spec["mounts"]}
assert _spec["root"] == {"path": "/", "readonly": True} and _spec["process"]["args"] == ["bash", "-c", "echo hi"]
assert _mt[str(Path.home())]["type"] == "tmpfs" and _mt["/tmp"]["type"] == "tmpfs" and _mt["/run"]["type"] == "tmpfs"  # home and /run hidden
assert _mt[str(_gw.resolve())]["options"] == ["rbind", "rw"] and _spec["process"]["cwd"] == str(_gw.resolve())
assert "ro" in _mt[str(Path(agentic_os.__file__).parent / "skills")]["options"]
assert any(e.startswith("HOME=") for e in _spec["process"]["env"]) and {"type": "network"} in _spec["linux"]["namespaces"]
_on = agentic_os.gvisor_argv(agentic_os.sandbox_argv(_gw, "true", network=True))
assert "--network=host" in _on and {"type": "network"} not in _json.loads((Path(_on[-2]) / "config.json").read_text())["linux"]["namespaces"]
agentic_os.gvisor_forget(_ga); agentic_os.gvisor_forget(_on)
assert not Path(_ga[-2]).exists()
_was = agentic_os.SANDBOX
try:
    agentic_os.SANDBOX = "gvisor"
    assert agentic_os.sandbox_argv(_gw, "true")[0] == "runsc"
    agentic_os.gvisor_forget(agentic_os.sandbox_argv(_gw, "true"))
    _old_which = shutil.which
    shutil.which = lambda n: None
    assert "runsc" in agentic_os.sandbox_missing() and agentic_os.command_tool(_gw) is None
    shutil.which = _old_which
    agentic_os.SANDBOX = "docker"
    assert "isn't a sandbox" in agentic_os.sandbox_missing()
finally:
    agentic_os.SANDBOX = _was

# --- Excel workbooks and zips as attachments: sheets as rows, zips read in memory with limits
import io as _io, zipfile as _zf
from agentic_os import attachments as _att


def _xlsx_bytes():
    buf = _io.BytesIO()
    with _zf.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook><sheets><sheet name="Features &amp; dates" sheetId="1" r:id="rId1"/>'
                                      '<sheet name="Empty" sheetId="2" r:id="rId2"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="rId1" Type="x" Target="worksheets/sheet1.xml"/>'
                                                 '<Relationship Id="rId2" Type="x" Target="/xl/worksheets/sheet2.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", '<sst><si><t>Feature</t></si><si><r><t>Off</t></r><r><t>line</t></r></si></sst>')
        z.writestr("xl/worksheets/sheet1.xml",
                   '<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="inlineStr"><is><t>Due</t></is></c></row>'
                   '<row r="2"><c r="A2" t="s"><v>1</v></c><c r="B2" t="b"><v>1</v></c><c r="C2"><f>A1</f><v>46022</v></c></row>'
                   '<row r="3"><c r="A3" s="1"/></row></sheetData></worksheet>')
        z.writestr("xl/worksheets/sheet2.xml", "<worksheet><sheetData/></worksheet>")
    return buf.getvalue()


assert {".xlsx", ".xlsm", ".zip"} <= set(_att.ACCEPT) and _att.kind("a.XLSX") == "doc" and _att.kind("b.zip") == "archive"
assert _att.kind("old.xls") is None
_text, _media = _att.extract("plan.xlsx", _xlsx_bytes())
assert _text == "[Sheet: Features & dates]\nFeature\t\tDue\nOffline\tTRUE\t46022\n\n[Sheet: Empty]\n(empty)" and not _media, _text
try:
    _att.extract("old.xls", b"\xd0\xcf")
    raise AssertionError("xls accepted")
except ValueError as e:
    assert "save it as .xlsx" in str(e)

import tempfile as _tf
_zdir = Path(_tf.mkdtemp())
with _zf.ZipFile(_zdir / "brief.zip", "w") as z:
    z.writestr("docs/spec.md", "Must sync across phones.")
    z.writestr("docs/plan.xlsx", _xlsx_bytes())
    z.writestr("mock.png", png("purple"))
    z.writestr("../../escape.md", "never read")       # climbs out: skipped, nothing is written anyway
    z.writestr("tool.exe", b"MZ")                     # not readable: listed as left out
    z.writestr("inner.zip", b"PK")                    # no zips inside zips
    z.writestr("__MACOSX/._spec.md", "junk")          # Mac clutter: silently skipped
    z.writestr("docs/", "")
(_zdir / "broken.zip").write_bytes(b"not a zip")
with _zf.ZipFile(_zdir / "empty.zip", "w") as z:
    z.writestr("a.exe", b"MZ")
_items, _note = _att.unpack(_zdir / "brief.zip")
assert [n for _, n, _ in _items] == ["docs/spec.md", "docs/plan.xlsx", "mock.png"], _items
assert "tool.exe: not a file type" in _note and "inner.zip: not a file type" in _note and "escape" not in _note
assert "MACOSX" not in _note and not (_zdir.parent / "escape.md").exists()
described, real_describe = [], _att.describe
_att.describe = lambda media_type, data, model: described.append(model) or "PURPLE SQUARE"
try:
    _brief = _att.build_brief([_zdir / "brief.zip", _zdir / "broken.zip", _zdir / "empty.zip"], _zdir / "out", "m")
finally:
    _att.describe = real_describe
assert "### brief.zip › docs/spec.md\n\nMust sync across phones." in _brief
assert "### brief.zip › docs/plan.xlsx\n\n[Sheet: Features & dates]" in _brief
assert "#### Picture: brief.zip › mock.png\nPURPLE SQUARE" in _brief and described == ["m"]
assert "### broken.zip\n\n(could not be opened" in _brief and "### empty.zip\n\nNot read from this zip:\n- a.exe" in _brief
assert list((_zdir / "out").glob("brief.zip-mock.*.description.md"))  # cached for a resumed run
# limits: member count, and a member bigger than it claims is never read past the cap
_was = (_att.MAX_MEMBERS, _att.MAX_FILE)
_att.MAX_MEMBERS, _att.MAX_FILE = 2, 1000
try:
    with _zf.ZipFile(_zdir / "many.zip", "w", _zf.ZIP_DEFLATED) as z:
        for i in range(4):
            z.writestr(f"n{i}.txt", "x" * (5000 if i == 1 else 10))
    _items, _note = _att.unpack(_zdir / "many.zip")
    assert [n for _, n, _ in _items] == ["n0.txt", "n2.txt"] and "n1.txt: larger than" in _note and "n3.txt: more than 2" in _note
finally:
    _att.MAX_MEMBERS, _att.MAX_FILE = _was
assert 'accept=".pdf,.docx,.pptx,.xlsx,.xlsm,.zip,' in (Path(agentic_os.__file__).parent / "ui.html").read_text()
assert 'accept=".pdf,.docx,.pptx,.xlsx,.xlsm,.zip,' in (Path(agentic_os.__file__).parent / "super.html").read_text()
print("ok")
