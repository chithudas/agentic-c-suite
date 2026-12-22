"""Super team: design a team YAML for one idea, then run the project with it.

A designer agent (on the provider's strongest model) writes a company like examples/software_company.yaml, tailored
to the idea, in steps (the structure, then each department's briefs) so every reply fits in one answer: the departments it needs, a head for each, their specialists, concrete instructions with the files each
one saves, skills from the catalog and MCP servers where they help. The result is checked (valid YAML, one top role,
every team member exists, no loops, everyone reachable, a department and instructions for each role); problems go
back to the designer to fix, a few times at most. Skills and MCP servers that don't exist are dropped, not trusted."""
import re
from pathlib import Path

import yaml

ATTEMPTS = 3
EXAMPLE_ROLES = ("ceo", "cpo", "ux_designer", "cto", "backend_dev", "qa_engineer", "hr_head", "recruiter")

OUTLINE = """Design the structure of a company of AI agents that will build or deliver the client's idea. Reply with
ONE YAML document inside a ```yaml fence. Think it through before you write, but keep the reply to the YAML. Structure
only: no skills and no instructions except the CEAO's phases. Use exactly this shape:

```yaml
title: "<a short company name>"
topic: "<the idea, one sentence>"
project: <short-slug-for-the-folder>
qa: qa_engineer          # only if the company builds software; that key must be in a team below
ceo_goal: "<one sentence>"
ceo_instructions: |
  <the phases of the work, in order, and which head (by name) does what in each>
departments:
  - department: "<Department name>"
    head: {key: <snake_key>, name: "<title, e.g. CTAO, Head of Clinical Safety>", role: "<role>", goal: "<one sentence>"}
    team:
      - {key: <snake_key>, name: "<Name>", role: "<role>"}
```

Rules:
- 5 to 9 departments chosen for what THIS idea needs (regulation, operations, content, data, hardware, sales...), not a
  generic list; 2 to 5 specialists in each; 20 to 40 roles in all.
- Keys are lowercase snake_case and unique; `ceo` is taken by the CEAO.
- Always include HR (head key hr_head, with a recruiter) so heads can hire specialists mid-run.
- If the idea involves software: Engineering with a cto head, developers for each part of the stack, devops,
  qa_engineer and a tech_writer; Product with a ux_designer; security and legal reviews.
- Put every one-line value that contains ": " in double quotes."""

DETAIL = """Write the working brief for every role in the {dept} department of {title}. Reply with ONE YAML document
inside a ```yaml fence. Think it through before you write, but keep the reply to the YAML. Shape:

```yaml
<role key>:
  skills: [<3 to 8 skill names from the list that fit this job>]
  mcp: [<MCP servers from the list, only if they help this job; otherwise leave this line out>]
  instructions: |
    <the brief>
```

Write an entry for each of these role keys: {keys}.
- {head} is the head: it plans, hands work to its team in order and reviews. Its brief says in what order it hands
  what to whom, what it checks, and what it saves (plans only).
- Specialists do the work: exactly what to read first, what to build or write, the file paths to save under a folder
  named after their area (e.g. backend/app.py, legal/privacy-policy.md), and how to check it (tests to run) before
  reporting.{extra}
- Use only skill and MCP server names from the lists below; leave one out rather than invent it.
- Briefs are concrete, 4 to 10 lines each, and fit the client's requirements. No placeholders."""

SIZE_RULE = """- 5 to 9 departments chosen for what THIS idea needs (regulation, operations, content, data, hardware, sales...), not a
  generic list; 2 to 5 specialists in each; 20 to 40 roles in all."""
# team size -> (the outline rule, allowed department counts)
SIZES = {"compact": ("- 3 to 5 departments chosen for what THIS idea needs, not a generic list; 1 to 3 specialists in each; 10 to 20 "
                     "roles in all.", (3, 6)),
         "balanced": (SIZE_RULE, (3, 10)),
         "large": ("- 7 to 10 departments chosen for what THIS idea needs, not a generic list; 3 to 6 specialists in each; 35 to 55 "
                   "roles in all.", (5, 10))}
OPTION_LIST = 12   # items in one list option
OPTION_TEXT = 300  # characters in one text option


def clean_options(raw):
    """The Super team page's options, checked: unknown keys dropped, lists and texts cut to size, numbers in range."""
    raw = raw if isinstance(raw, dict) else {}
    words = lambda v: [str(x).strip()[:40] for x in (v if isinstance(v, list) else []) if str(x).strip()][:OPTION_LIST]
    text = lambda v: " ".join(str(v or "").split())[:OPTION_TEXT]
    num = lambda v, lo, hi, default: max(lo, min(hi, int(v))) if str(v).lstrip("-").isdigit() else default
    o = {"size": raw.get("size") if raw.get("size") in SIZES else "balanced",
         "include": words(raw.get("include")), "skip": words(raw.get("skip")), "deliverables": words(raw.get("deliverables")),
         "compliance": words(raw.get("compliance")), "stack": text(raw.get("stack")), "notes": text(raw.get("notes")),
         "qa": raw.get("qa") is not False, "qa_fix_rounds": num(raw.get("qa_fix_rounds"), 1, 5, 2),
         "hiring": raw.get("hiring") is not False, "max_hires": num(raw.get("max_hires"), 0, 20, 5),
         "workflow": str(raw.get("workflow") or "")[:60]}
    o["skip"] = [x for x in o["skip"] if x.lower() not in {i.lower() for i in o["include"]}]
    if isinstance(raw.get("mcp"), list):  # the servers the designer may give out; absent = all of them
        o["mcp"] = [str(x) for x in raw["mcp"]][:60]
    return o


def options_brief(o):
    """The options as rules for the designer (added to the outline and the briefs)."""
    from agentic_os import workflows
    lines = []
    if o.get("include"):
        lines.append("- Include these departments (name them like this): " + ", ".join(o["include"]) + ".")
    if o.get("skip"):
        lines.append("- Leave out these departments; give their work to others only if the idea really needs it: " + ", ".join(o["skip"]) + ".")
    if o.get("deliverables"):
        lines.append("- The client expects these deliverables, so someone owns each: " + ", ".join(o["deliverables"]) + ".")
    if o.get("stack"):
        lines.append(f"- Tech stack the client wants (use it, and staff for it): {o['stack']}.")
    if o.get("compliance"):
        lines.append("- Compliance the team must cover, with a role that owns it and a checklist saved for each: " + ", ".join(o["compliance"]) + ".")
    if o.get("qa") is False:
        lines.append("- No QA step: leave out `qa:` and the qa_engineer role.")
    if o.get("hiring") is False:
        lines.append("- No hiring during the run: HR is optional.")
    if o.get("notes"):
        lines.append(f"- More from the client: {o['notes']}")
    guide = workflows.guide(o["workflow"]) if o.get("workflow") else ""
    if guide:
        lines.append("- Plan the CEAO's phases along this workflow, and give its skills and MCP servers to the roles that do each step:\n" + guide)
    return "\n".join(lines)


def _catalog_text(mcp=None):
    from agentic_os.mcp_servers import CATALOG
    from agentic_os.talent import local_entries
    skills = "\n".join(f"- {e['name']}: {e['about'][:90]}" for e in local_entries() if e["kind"] == "skill")
    servers = "\n".join(f"- {n}: {c['about']}" for n, c in CATALOG.items() if n not in ("github", "serena") and (mcp is None or n in mcp))
    return skills, servers or "(none: leave mcp out)"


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
    """The YAML in a model's reply: the last ```yaml fence (models sometimes draft before the final one; a fence cut off
    at the end counts), else from the first top-level key, else the whole reply."""
    text = text or ""
    fences = re.findall(r"```(?:ya?ml)?[ \t]*\n(.*?)(?:```|\Z)", text, re.S)
    fences = [f for f in fences if f.strip()]
    if fences:
        return fences[-1]
    m = re.search(r"^(title|process|manager|roles|departments):", text, re.M)
    return text[m.start():] if m else text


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


def normalize(cfg, idea, options=None):
    """Fill in what the app relies on and drop what doesn't exist (unknown skills and MCP servers, and servers the
    options don't allow); the options' QA and hiring settings go in as the team file's own."""
    o = options or {}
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
            r["mcp"] = [m for m in dict.fromkeys(r["mcp"]) if m in CATALOG and m not in ("github", "serena")
                        and ("mcp" not in o or m in o["mcp"])] or None
            used |= set(r["mcp"] or [])
        for k in [k for k, v in r.items() if v is None]:
            del r[k]
    cfg["mcp"] = {m: True for m in CATALOG if m in used} or None
    if not cfg["mcp"]:
        del cfg["mcp"]
    if cfg.get("qa") and cfg["qa"] not in cfg["roles"]:
        del cfg["qa"]
    if o.get("qa") is False:
        cfg["qa"] = False
    elif cfg.get("qa") and o.get("qa_fix_rounds"):
        cfg["qa_fix_rounds"] = o["qa_fix_rounds"]
    if o.get("hiring") is False:
        cfg["hiring"] = False
    elif o.get("max_hires") is not None and options:
        cfg["max_hires"] = o["max_hires"]
    order = ["title", "topic", "process", "manager", "project", "model", "workspace", "qa", "qa_fix_rounds", "hiring", "max_hires", "mcp", "roles"]
    return {k: cfg[k] for k in order if k in cfg} | {k: v for k, v in cfg.items() if k not in order}


def dump(cfg, idea, options=None):
    head = "# Super team designed by Agentic C-Suite for this idea:\n# " + " ".join(idea.split())[:200] + "\n"
    o = options or {}
    picked = [f"{k}: {', '.join(v) if isinstance(v, list) else v}" for k, v in o.items()
              if k in ("size", "include", "skip", "deliverables", "stack", "compliance", "workflow") and v]
    if picked:
        head += "# Options: " + " · ".join(picked)[:400] + "\n"
    return head + yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True, width=110)


BRIEF_CHARS = 20_000  # of the attached requirements shown to the designer; the run's team gets the files whole
WORKERS = 3  # departments briefed at once (the gateway runs 3 calls at a time)
KEY = re.compile(r"^[a-z][a-z0-9_]*$")


def _load(text):
    """(data, None) or (None, problem): parse, repairing the usual colon mistake first if it doesn't."""
    try:
        return yaml.safe_load(text), None
    except yaml.YAMLError as e:
        try:
            return yaml.safe_load(repair_yaml(text)), None
        except yaml.YAMLError:
            return None, parse_error(e, text)


def _ask(new_agent, prompt, check_fn, say, label):
    """One designer step: ask, parse the YAML in the reply and check it; asked again (told what was wrong) up to
    ATTEMPTS times. Each step's reply is small, so it fits in one answer."""
    errs = []
    for attempt in range(1, ATTEMPTS + 1):
        ask = prompt
        if errs:
            say(f"{label}: fixing {len(errs)} problem{'s' if len(errs) != 1 else ''} (try {attempt} of {ATTEMPTS})…")
            ask += ("\n\nYour last reply had these problems:\n- " + "\n- ".join(errs) +
                    "\nWrite the whole YAML again, inside a ```yaml fence.")
        data, err = _load(extract_yaml(new_agent().start(ask)))
        errs = [err] if err else check_fn(data)
        if not errs:
            return data
    raise ValueError(f"{label}: the designer couldn't get it right after {ATTEMPTS} tries: " + "; ".join(errs[:5]))


def _person(x):
    return isinstance(x, dict) and all(str(x.get(k) or "").strip() for k in ("key", "name", "role"))


def check_outline(o, size="balanced"):
    """Problems in the outline step's answer (empty when it can be briefed)."""
    if not isinstance(o, dict) or not isinstance(o.get("departments"), list):
        return ["there is no `departments:` list"]
    errs, seen = [], {"ceo"}
    for i, d in enumerate(o["departments"], 1):
        if not isinstance(d, dict) or not str(d.get("department") or "").strip():
            errs.append(f"department {i} has no `department:` name")
            continue
        team = d.get("team")
        if not _person(d.get("head")):
            errs.append(f"{d['department']}: `head` needs key, name and role")
        if not isinstance(team, list) or not team or not all(map(_person, team)):
            errs.append(f"{d['department']}: `team` must list specialists, each with key, name and role")
            continue
        for x in [d.get("head")] + team:
            k = str((x or {}).get("key") or "")
            if k and not KEY.match(k):
                errs.append(f"`{k}` is not a lowercase snake_case key")
            elif k in seen:
                errs.append(f"the key `{k}` is used twice")
            seen.add(k)
    lo, hi = SIZES.get(size, SIZES["balanced"])[1]
    if not lo <= len(o["departments"]) <= hi:
        errs.append(f"{len(o['departments'])} departments; use {lo} to {hi}")
    if not str(o.get("ceo_instructions") or "").strip():
        errs.append("`ceo_instructions` (the phases of the work) is missing")
    return errs


def check_detail(d, keys):
    """Problems in one department's briefs: every role needs its instructions."""
    if not isinstance(d, dict):
        return ["the reply isn't a mapping of role keys"]
    missing = [k for k in keys if not isinstance(d.get(k), dict) or not str(d[k].get("instructions") or "").strip()]
    return [f"no instructions for: {', '.join(missing)}"] if missing else []


def assemble(o, details):
    """The team file from the outline and each department's briefs."""
    title = str(o.get("title") or "Super team").strip()
    heads = [d["head"] for d in o["departments"]]
    roles = {"ceo": {"name": "CEAO", "role": f"Chief Executive Agentic Officer of {title}",
                     "goal": str(o.get("ceo_goal") or o.get("topic") or "").strip(), "min_tier": "complex",
                     "manages": [h["key"] for h in heads], "instructions": str(o["ceo_instructions"]).strip() + "\n"}}
    for d in o["departments"]:
        h, dept = d["head"], str(d["department"]).strip()
        roles[h["key"]] = {"name": h["name"], "department": dept, "role": h["role"], "goal": h.get("goal"),
                           "min_tier": "complex", "manages": [t["key"] for t in d["team"]]}
        for t in d["team"]:
            roles[t["key"]] = {"name": t["name"], "department": dept, "role": t["role"]}
    for brief in details:
        for k, v in brief.items():
            if k in roles and k != "ceo" and isinstance(v, dict):
                for f in ("skills", "mcp"):
                    if isinstance(v.get(f), list) and v[f]:
                        roles[k][f] = [str(x) for x in v[f]]
                roles[k]["instructions"] = str(v.get("instructions") or "").strip() + "\n"
    for r in roles.values():
        for k in [k for k, v in r.items() if v in (None, "")]:
            del r[k]
    cfg = {"title": title, "topic": o.get("topic"), "process": "hierarchical", "manager": "ceo",
           "project": o.get("project") or title, "model": "auto", "workspace": "output/{project}"}
    if o.get("qa") in roles:
        cfg["qa"] = o["qa"]
    return cfg | {"roles": roles}


def design(idea, folder, model_mode=None, status=None, brief="", options=None):
    """Design a team for the idea; returns (yaml_text, cfg). status(text) hears progress.
    brief: the text of requirement documents attached to the idea (attachments.build_brief), if any.
    options: the Super team page's choices (clean_options): team size, departments to include or leave out,
    deliverables, tech stack, compliance, QA, hiring, the MCP servers allowed, a workflow and notes.

    In steps, so every reply is short enough to come back whole: the outline (departments, heads, specialists and the
    CEAO's phases), then one call per department for its roles' skills, MCP servers and instructions."""
    import agentic_os
    from concurrent.futures import ThreadPoolExecutor
    say = status or (lambda t: None)
    agentic_os.load_providers(Path(folder))
    o = clean_options(options)
    skills, servers = _catalog_text(o.get("mcp"))
    rules = options_brief(o)

    def new_agent():
        return agentic_os.Agent(
            "Team Designer", role="organisational designer for AI agent companies", verbose=False, min_tier="complex",
            model=model_mode or "auto", memory=False,
            instructions="You design companies of AI agents as YAML. You reply with one ```yaml fence.")

    material = f"The client's idea:\n{idea}\n\n"
    if brief:
        material += (f"The client's requirement documents (design for everything they ask for):\n"
                     f"{brief[:BRIEF_CHARS]}{' […cut]' if len(brief) > BRIEF_CHARS else ''}\n\n")
    if rules:
        material += f"The client's choices for the team (follow them):\n{rules}\n\n"
    outline = OUTLINE.replace(SIZE_RULE, SIZES[o["size"]][0])
    if o.get("hiring") is False:
        outline = outline.replace("- Always include HR (head key hr_head, with a recruiter) so heads can hire specialists mid-run.\n", "")
    if o.get("qa") is False:
        outline = outline.replace("qa: qa_engineer          # only if the company builds software; that key must be in a team below\n", "")
    opts = o
    say("Designing the company structure…")
    o = _ask(new_agent, f"{outline}\n\n{material}Write the YAML now.", lambda x: check_outline(x, opts["size"]), say, "Structure")
    title = str(o.get("title") or "Super team").strip()
    plan = "\n".join(f"- {d['department']}: {d['head']['name']} ({d['head']['key']}) leads " +
                     ", ".join(f"{t['name']} ({t['key']}, {t['role']})" for t in d["team"]) for d in o["departments"])
    example = _example(folder)
    total, done = len(o["departments"]), []

    def brief_for(d):
        keys = [d["head"]["key"]] + [t["key"] for t in d["team"]]
        extra = ""
        if o.get("qa") in keys:
            extra += (f"\n- {o['qa']} runs every check with run_command once at the end of each round, before "
                      "approval, and keeps qa/checks.md (checks are only ever added, so regressions show).")
        if "ux_designer" in keys:
            extra += "\n- ux_designer writes DESIGN.md (the design system) before anyone builds UI."
        if "recruiter" in keys:
            extra += "\n- The recruiter writes the brief for any specialist a head asks HR to hire."
        prompt = (DETAIL.format(dept=d["department"], title=title, keys=", ".join(keys), head=d["head"]["key"],
                                extra=extra) +
                  f"\n\nThe whole company (for who hands what to whom):\n{plan}\n\n{material}" +
                  (f"Example briefs from a software company (the style to follow):\n```yaml\n{example}```\n\n"
                   if example else "") +
                  f"Skills you may assign (name: what it's for):\n{skills}\n\nMCP servers you may assign:\n{servers}"
                  "\n\nWrite the YAML now.")
        r = _ask(new_agent, prompt, lambda x: check_detail(x, keys), say, d["department"])
        done.append(d["department"])
        say(f"Writing the briefs: {len(done)} of {total} departments done…")
        return r

    say(f"Writing the briefs for {total} departments…")
    with ThreadPoolExecutor(WORKERS) as pool:
        details = list(pool.map(brief_for, o["departments"]))
    say("Checking the design…")
    cfg = assemble(o, details)
    if opts.get("qa") is False:
        cfg.pop("qa", None)
    errs = check(cfg)
    if not errs:
        cfg = normalize(cfg, idea, opts)
        errs = check(cfg)
    if errs:
        raise ValueError("The designed team isn't sound: " + "; ".join(errs[:5]))
    return dump(cfg, idea, opts), cfg


def save(text, cfg, folder, taken=(), write=True):
    """Name the team <project>_team.yaml beside the other team files (never over an existing file, nor a name in
    `taken`: team files kept in the database) and write it there; write=False only picks the name (the app's server
    keeps the team in its database)."""
    base = cfg.get("project") or "super"
    path = Path(folder) / f"{base}_team.yaml"
    n = 2
    while path.exists() or path.name in taken:
        path = Path(folder) / f"{base}_team_{n}.yaml"
        n += 1
    if write:
        path.write_text(text)
    return path
