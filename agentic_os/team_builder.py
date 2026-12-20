"""Super team: design a team YAML for one idea, then run the project with it.

A designer agent (on the provider's strongest model) writes a company like examples/software_company.yaml, tailored
to the idea: the departments it needs, a head for each, their specialists, concrete instructions with the files each
one saves, skills from the catalog and MCP servers where they help. The result is checked (valid YAML, one top role,
every team member exists, no loops, everyone reachable, a department and instructions for each role); problems go
back to the designer to fix, a few times at most. Skills and MCP servers that don't exist are dropped, not trusted."""
import re
from pathlib import Path

import yaml

ATTEMPTS = 3
EXAMPLE_ROLES = ("ceo", "cpo", "ux_designer", "cto", "backend_dev", "qa_engineer", "hr_head", "recruiter")

SCHEMA = """Write ONE YAML document for a company of AI agents that will build or deliver the client's idea. Use exactly
this shape (keys in this order), and nothing outside the YAML:

title: <a short company name for this idea>
topic: <the idea, one sentence>
process: hierarchical
manager: ceo
project: <short-slug-for-the-folder>
model: auto
workspace: output/{project}
qa: qa_engineer            # only if the company builds software; then a qa_engineer role must exist
mcp:                       # only the servers some role below uses, from the MCP list
  context7: true
roles:
  ceo:
    name: CEAO
    role: Chief Executive Agentic Officer of <company>
    goal: <one sentence>
    min_tier: complex
    manages: [<every head key>]
    instructions: |
      <the phases of the work, in order, and which head does what in each>
  <head_key>:                # one head per department, 5 to 9 departments chosen for THIS idea
    name: <title, e.g. CTAO, Head of Clinical Safety>
    department: <Department name>
    role: <role>
    goal: <one sentence>
    min_tier: complex
    manages: [<2 to 5 specialist keys>]
    skills: [<skill names from the list>]
    instructions: |
      <what the head plans and reviews, in what order it hands work to its team, and what it saves (plans only)>
  <specialist_key>:
    name: <Name>
    department: <same department as the head>
    role: <role>
    skills: [<3 to 8 skill names from the list that fit this job>]
    mcp: [<MCP servers from the list, only if they help this job>]
    instructions: |
      <exactly what to read first, what to build or write, and the file paths to save, e.g. backend/app.py,
      legal/privacy-policy.md; how to check the work (tests to run) before reporting>

Rules:
- Keys are lowercase snake_case and unique. Every key in a `manages` list is a role defined in `roles`, each role has
  exactly one manager (the ceo has none), and every role is reachable from ceo.
- 20 to 40 roles in all. Always include HR (hr_head with a recruiter) so heads can hire specialists mid-run.
- If the idea involves software, include Engineering with a cto, developers for each part of the stack, devops,
  qa_engineer (who runs every check with run_command and keeps qa/checks.md) and a tech_writer; a product
  department with a ux_designer who writes DESIGN.md; and security and legal reviews.
- Choose departments for what THIS idea needs (regulation, operations, content, data, hardware, sales...), not a
  generic list.
- Heads plan, delegate and review; specialists do the work and save files under folders named after their area.
- Use only skill names and MCP server names from the lists below; leave them out rather than invent one.
- Instructions are concrete: inputs, outputs with file paths, and how to check them. No placeholders.
- A one-line value that contains ": " (title, topic, goal, role, name) must be in double quotes; anything longer
  goes in a `|` block like the instructions."""


def _catalog_text():
    from agentic_os.mcp_servers import CATALOG
    from agentic_os.talent import local_entries
    skills = "\n".join(f"- {e['name']}: {e['about'][:90]}" for e in local_entries() if e["kind"] == "skill")
    servers = "\n".join(f"- {n}: {c['about']}" for n, c in CATALOG.items() if n not in ("github", "serena"))
    return skills, servers


def _example(folder):
    """A few roles of the software company, as a worked example of the format."""
    path = Path(folder) / "software_company.yaml"
    if not path.exists():
        return ""
    cfg = yaml.safe_load(path.read_text()) or {}
    roles = {k: v for k, v in (cfg.get("roles") or {}).items() if k in EXAMPLE_ROLES}
    for r in roles.values():  # an excerpt: managers list only the example roles
        if "manages" in r:
            r["manages"] = [m for m in r["manages"] if m in roles]
    keep = {k: cfg[k] for k in ("title", "topic", "process", "manager", "project", "model", "workspace", "mcp") if k in cfg}
    return yaml.safe_dump({**keep, "roles": roles}, sort_keys=False, allow_unicode=True, width=110)


def extract_yaml(text):
    """The YAML in a model's reply: inside a ```yaml fence if there is one, else from the first top-level key."""
    m = re.search(r"```(?:ya?ml)?\s*\n(.*?)```", text or "", re.S)
    if m:
        return m.group(1)
    m = re.search(r"^(title|process|manager|roles):", text or "", re.M)
    return text[m.start():] if m else (text or "")


_PLAIN = re.compile(r"^(\s*(?:- )?[A-Za-z_][\w-]*:)[ \t]+(.+?)\s*$")


def repair_yaml(text):
    """Quote one-line values that contain ": " (e.g. `goal: Ship v1: booking`), the mistake models make most; YAML
    reads the second colon as a new key and refuses the document. Lines inside `|` / `>` blocks are left alone."""
    out, block = [], None  # block: indent of the key that opened a block scalar
    for line in text.splitlines():
        indent = len(line) - len(line.lstrip())
        if block is not None:
            if not line.strip() or indent > block:
                out.append(line)
                continue
            block = None
        m = _PLAIN.match(line)
        if m:
            key, val = m.groups()
            if re.match(r"[|>][-+0-9]*$", val):
                block = indent
            elif ": " in val and val[0] not in "\"'[{&*!|>":
                line = f'{key} "' + val.replace("\\", "\\\\").replace('"', '\\"') + '"'
        out.append(line)
    return "\n".join(out) + "\n"


def parse_error(e, text):
    """A YAML error as the model can act on it: the message, the line number and the line."""
    msg, mark = str(e).splitlines()[0], getattr(e, "problem_mark", None)
    if mark is None:
        return f"the YAML doesn't parse: {msg}"
    lines = text.splitlines()
    bad = lines[mark.line].strip() if mark.line < len(lines) else ""
    return (f"the YAML doesn't parse: {msg} at line {mark.line + 1}: `{bad[:160]}` (put a value that contains "
            f"': ' in double quotes, or in a `|` block)")


def check(cfg):
    """Problems that stop the team from running, in plain words (empty when it's sound)."""
    if not isinstance(cfg, dict) or not isinstance(cfg.get("roles"), dict) or not cfg["roles"]:
        return ["there is no `roles:` mapping"]
    roles, errs = cfg["roles"], []
    top = cfg.get("manager")
    if top not in roles:
        errs.append(f"`manager: {top}` is not one of the roles")
    if not 8 <= len(roles) <= 60:
        errs.append(f"{len(roles)} roles; use 20 to 40")
    boss = {}
    for k, r in roles.items():
        if not isinstance(r, dict):
            errs.append(f"role {k} is not a mapping")
            continue
        if not re.fullmatch(r"[a-z][a-z0-9_]*", str(k)):
            errs.append(f"role key {k!r} must be lowercase snake_case")
        for field in ("name", "role", "instructions"):
            if not str(r.get(field) or "").strip():
                errs.append(f"role {k} has no {field}")
        if k != top and not r.get("department"):
            errs.append(f"role {k} has no department")
        for m in r.get("manages") or []:
            if m not in roles:
                errs.append(f"{k} manages {m}, which is not defined")
            elif m in boss:
                errs.append(f"{m} has two managers ({boss[m]} and {k})")
            else:
                boss[m] = k
    if top in boss:
        errs.append(f"the top role {top} must not have a manager")
    if top in roles:  # everyone reachable from the top, and no loops
        seen, stack = set(), [top]
        while stack:
            k = stack.pop()
            if k in seen:
                errs.append(f"the reporting lines loop through {k}")
                break
            seen.add(k)
            stack += [m for m in (roles.get(k) or {}).get("manages") or [] if m in roles]
        unreachable = [k for k in roles if k not in seen]
        if unreachable:
            errs.append("not reachable from the top role: " + ", ".join(unreachable[:12]))
    names = [str((r or {}).get("name", "")) for r in roles.values() if isinstance(r, dict)]
    dupes = sorted({n for n in names if n and names.count(n) > 1})
    if dupes:
        errs.append("role names must be unique: " + ", ".join(dupes))
    qa = cfg.get("qa")
    if qa and qa not in roles:
        errs.append(f"`qa: {qa}` is not one of the roles")
    return errs


def normalize(cfg, idea):
    """Fill in what the app relies on and drop what doesn't exist (unknown skills and MCP servers)."""
    from agentic_os import slug
    from agentic_os.mcp_servers import CATALOG
    from agentic_os.talent import local_entries
    skills = {e["name"] for e in local_entries() if e["kind"] == "skill"}
    cfg["title"] = str(cfg.get("title") or "Super team").strip()
    cfg["topic"] = str(cfg.get("topic") or idea).strip()
    cfg["process"], cfg["manager"] = "hierarchical", cfg.get("manager") or "ceo"
    cfg["project"] = slug(cfg.get("project") or cfg["title"])[:40]
    cfg["model"] = cfg.get("model") or "auto"
    cfg["workspace"] = "output/{project}"
    used = set()
    for r in cfg["roles"].values():
        if r.get("skills"):
            r["skills"] = [s for s in dict.fromkeys(r["skills"]) if s in skills] or None
        if r.get("mcp"):
            r["mcp"] = [m for m in dict.fromkeys(r["mcp"]) if m in CATALOG and m not in ("github", "serena")] or None
            used |= set(r["mcp"] or [])
        for k in [k for k, v in r.items() if v is None]:
            del r[k]
    cfg["mcp"] = {m: True for m in CATALOG if m in used} or None
    if not cfg["mcp"]:
        del cfg["mcp"]
    if cfg.get("qa") and cfg["qa"] not in cfg["roles"]:
        del cfg["qa"]
    order = ["title", "topic", "process", "manager", "project", "model", "workspace", "qa", "mcp", "roles"]
    return {k: cfg[k] for k in order if k in cfg} | {k: v for k, v in cfg.items() if k not in order}


def dump(cfg, idea):
    head = "# Super team designed by Agentic C-Suite for this idea:\n# " + " ".join(idea.split())[:200] + "\n"
    return head + yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True, width=110)


BRIEF_CHARS = 40_000  # of the attached requirements shown to the designer; the run's team gets the files whole


def design(idea, folder, model_mode=None, status=None, brief=""):
    """Design a team for the idea; returns (yaml_text, cfg). status(text) hears progress.
    brief: the text of requirement documents attached to the idea (attachments.build_brief), if any."""
    import agentic_os
    say = status or (lambda t: None)
    agentic_os.load_providers(Path(folder))
    skills, servers = _catalog_text()
    designer = agentic_os.Agent(
        "Team Designer", role="organisational designer for AI agent companies", verbose=False, min_tier="complex",
        model=model_mode or "auto",
        instructions="You design companies of AI agents as YAML team files. You reply with the YAML only.", memory=False)
    prompt = (f"{SCHEMA}\n\nWorked example (an excerpt of a software company):\n```yaml\n{_example(folder)}```\n\n"
              f"Skills you may assign (name: what it's for):\n{skills}\n\nMCP servers you may assign:\n{servers}\n\n"
              f"The client's idea:\n{idea}\n\n" +
              (f"The client's requirement documents (design the team for everything they ask for):\n"
               f"{brief[:BRIEF_CHARS]}{' […cut]' if len(brief) > BRIEF_CHARS else ''}\n\n" if brief else "") +
              "Write the YAML now.")
    errs, text = [], ""
    for attempt in range(1, ATTEMPTS + 1):
        say("Designing the team for your idea…" if attempt == 1 else
            f"Fixing {len(errs)} problem{'s' if len(errs) != 1 else ''} in the design (try {attempt} of {ATTEMPTS})…")
        if attempt > 1:
            prompt = (f"The team YAML you wrote has these problems:\n- " + "\n- ".join(errs) +
                      f"\n\nHere it is:\n```yaml\n{text}```\n\nReturn the whole corrected YAML, nothing else.")
        text = extract_yaml(designer.start(prompt))
        try:
            cfg = yaml.safe_load(text)
        except yaml.YAMLError as e:
            try:  # most often a value with a colon in it: quote those and try again before asking the model
                fixed = repair_yaml(text)
                cfg = yaml.safe_load(fixed)
                text = fixed
            except yaml.YAMLError:
                errs = [parse_error(e, text)]
                continue
        errs = check(cfg)
        if not errs:
            say("Checking the design…")
            cfg = normalize(cfg, idea)
            errs = check(cfg)
            if not errs:
                return dump(cfg, idea), cfg
    raise ValueError("The designer couldn't produce a sound team after "
                     f"{ATTEMPTS} tries: " + "; ".join(errs[:5]))


def save(text, cfg, folder):
    """Write the team beside the other team files as <project>_team.yaml (never over an existing file)."""
    base = cfg.get("project") or "super"
    path = Path(folder) / f"{base}_team.yaml"
    n = 2
    while path.exists():
        path = Path(folder) / f"{base}_team_{n}.yaml"
        n += 1
    path.write_text(text)
    return path
