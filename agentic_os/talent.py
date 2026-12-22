"""The talent catalog HR draws on when it recruits a new team member.

Ours, shipped with Agentic C-Suite: agent profiles in agentic_os/agents/ (ready to hire) and skills in
agentic_os/skills/ (how-to guides), plus third-party skills bundled under their own licence (see
THIRD_PARTY_NOTICES.md). These come first in every search.

Community lists are added for ideas: downloaded on first use into a local cache (refreshed weekly) and never
shipped, because their text belongs to their authors. Offline with no cache, the catalog is just ours."""
import json
import os
import re
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
AGENTS, SKILLS = HERE / "agents", HERE / "skills"
SOURCES = {  # community lists, cached locally, credited by link
    "agent": "https://raw.githubusercontent.com/e2b-dev/awesome-ai-agents/main/README.md",
    "skill": "https://raw.githubusercontent.com/ComposioHQ/awesome-claude-skills/master/README.md",
}
REFRESH_S = 7 * 24 * 3600
SKILL_CHARS = 12_000  # read_talent returns at most this much of a guide
CACHE = Path(os.environ.get("XDG_CACHE_HOME", "~/.cache")).expanduser() / "agentic-os" / "talent-catalog.json"
_LINK = re.compile(r"^\s*[-*]\s+\[([^\]]+)\]\(([^)\s]+)\)\s*[-–—:]\s*(.+)$")


# Skill areas for Settings (grouping and filtering), from the skill's name: first rule that matches wins.
AREA_OVERRIDES = {"codebase-onboarding": "Engineering practice", "api-and-interface-design": "Engineering practice",
                  "better-writing": "Writing & comms", "content-strategy": "Marketing & sales", "writing-plans": "Engineering practice",
                  "react-email": "Writing & comms", "sentry": "Quality & security", "codebase-design": "Engineering practice"}
AREA_RULES = [
    ("Industry", r"healthcare|hipaa|inventory|production-scheduling|logistics|investor|customer-billing|clinical-|pydicom"),
    ("Documents", r"^(docx|xlsx|pptx|pdf)$|documentation-and-adrs|interface-copywriting"),
    ("Media", r"film|soundtrack|imagegen|slack-gif|algorithmic-art|canvas-design"),
    ("Mobile", r"expo|react-native|swift|ios-|mobile|^eas-"),
    ("AI & agents", r"agent|prompt|claude-api|openai|mcp-builder|skill-creator|context-engineering|hugging|ai-code-review|langchain|llamaindex|chroma|"
                    r"faiss|pinecone|qdrant|sentence-transformers|dspy|instructor|outlines|guidance|langsmith|phoenix|evaluating-|crewai|guard|"
                    r"constitutional|vllm|llama-cpp|sglang|modal-serverless|skypilot"),
    ("Research & writing", r"scientific|literature|citation|peer-review|research-grants|hypothesis|market-research-reports|analytical-method|"
                           r"iso-standards|mermaid"),
    ("Data & ML", r"statist|scikit|seaborn|dask|statsmodels|shap|networkx|geopandas|forecast|pymc|umap|vaex|simpy|pymoo|stable-baselines|"
                  r"exploratory|experimental-design|uncertainty|optimize-for-gpu|transformers|pytorch|deepspeed|accelerate|ray-data|ml-training|mlflow|"
                  r"weights-and-biases|tensorboard|tokenizers|distillation|model-merging|long-context|speculative|quantiz|gguf|awq|fine-tuning|peft|"
                  r"unsloth|llama-factory|axolotl|whisper|^clip$|segment-anything|stable-diffusion|data-science|jupyter"),
    ("Marketing & sales", r"seo|market|sales|^cro$|copywriting|copy-editing|^ads$|ad-creative|pricing|^launch$|growth|referral|lead|prospect|churn|"
                          r"paywall|popup|signup|onboarding|^offers$|competitor|customer-research|analytics|attribution|conversion|influencer|^social$|"
                          r"^sms$|public-relations|link-building|directory|free-tools|^aso$|revops|ab-testing|^events$|^schema$|site-architecture|"
                          r"product-teardown|cold-email|^emails$"),
    ("Platforms & data", r"azure|cloudflare|vercel|netlify|render-deploy|supabase|neon|clickhouse|sanity|dotnet|csharp|docker|deploy|ci-cd|cloud|"
                         r"database|postgres|data-pipelines|data-science|jupyter|workflow-automation"),
    ("Quality & security", r"security|test|e2e|playwright|performance|observability|reliability|accessibility-audit|find-bugs|debugging|verification|error-handling"),
    ("Stacks", r"fastapi|python|react|typescript|rust|vite|nextjs|state-machine"),
    ("Design & interface", r"anim|motion|choreograph|gesture|better-|interface|ui|ux|layout-shift|viewport|emil|apple-design|frontend|taste|stitch|"
                           r"shadcn|theme|design|diagram|brand|prototype|site-md|web-artifacts|extract-static"),
    ("Writing & comms", r"writing|humanizer|internal-comms|resend|email|notion|linear"),
]


def skill_area(name):
    """The area a skill belongs to, for grouping it in Settings (Engineering practice when no rule matches)."""
    if name in AREA_OVERRIDES:
        return AREA_OVERRIDES[name]
    return next((a for a, r in AREA_RULES if re.search(r, name)), "Engineering practice")


def _clean(text, limit=400):
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)          # images
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)       # links -> their text
    text = re.sub(r"<[^>]+>|[*_`#>]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def frontmatter(md):
    """(fields, body) of a Markdown file with YAML front matter."""
    import yaml
    m = re.match(r"---\s*\n(.*?)\n---\s*\n?(.*)", md, re.S)
    if not m:
        return {}, md
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        meta = {}
    return (meta if isinstance(meta, dict) else {}), m.group(2)


_store = None  # the server's database: when set, the catalog is read from it and new entries go into it


def use_store(store):
    """Keep the catalog in this database: copy in the bundled files' entries it hasn't got (and servers added before in
    mcp.json), then read everything from it. Bundled skills keep their folders on disk for their templates and scripts."""
    global _store
    from agentic_os import mcp_servers
    entries = [{"kind": e["kind"], "name": e["name"], "source": e["source"], "body": e.pop("body", ""), "data": {k: v for k, v in e.items() if k not in ("kind", "name", "source")}}
               for e in file_entries()]
    servers = [{"kind": "mcp", "name": n, "source": "builtin", "data": c} for n, c in mcp_servers.CATALOG.items()]
    servers += [{"kind": "mcp", "name": n, "source": "you", "data": c} for n, c in mcp_servers.json_custom().items()]
    from agentic_os import workflows
    store.seed_catalog(entries + servers + workflows.seed_entries())
    _store = store


def local_entries(agents_dir=None, skills_dir=None):
    """Our agent profiles and skills, and the third-party skills bundled with them: from the database when the server
    keeps the catalog there, otherwise from the bundled files."""
    if _store is not None and agents_dir is None and skills_dir is None:
        return [{"kind": r["kind"], "name": r["name"], "source": r["source"], "body": r["body"], **r["data"]}
                for r in _store.catalog() if r["kind"] in ("agent", "skill")]
    return file_entries(agents_dir, skills_dir)


def file_entries(agents_dir=None, skills_dir=None):
    """The catalog as the bundled files have it (agents/*.md and skills/**/SKILL.md), each with its text as body."""
    agents_dir, skills_dir = Path(agents_dir or AGENTS), Path(skills_dir or SKILLS)
    out = []
    for f in sorted(agents_dir.glob("*.md")):
        meta, body = frontmatter(f.read_text())
        out.append({"kind": "agent", "source": "ours", "name": meta.get("name") or f.stem,
                    "category": meta.get("department") or "", "about": _clean(meta.get("description", "")),
                    "role": meta.get("role") or "", "skills": meta.get("skills") or [],
                    "instructions": body.strip(), "path": str(f), "link": f"agents/{f.name}", "body": body.strip()})
    for f in sorted(skills_dir.rglob("SKILL.md")):
        meta, sbody = frontmatter(f.read_text())
        rel = f.relative_to(skills_dir)
        bundled = len(rel.parts) > 2  # skills/<vendor>/<skill>/SKILL.md
        out.append({"kind": "skill", "source": rel.parts[0] if bundled else "ours",
                    "name": meta.get("name") or f.parent.name,
                    "category": rel.parts[0].upper() if bundled else "Agentic C-Suite",
                    "about": _clean(meta.get("description", "")), "path": str(f), "link": f"skills/{rel.as_posix()}", "body": sbody.strip()})
    return out


def slug_name(name):
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:60]


def add_skill(name, description, body):
    """A new skill of ours: skills/<name>/SKILL.md, found by every team from then on."""
    slug = slug_name(name)
    if len(slug) < 2 or not (description or "").strip() or not (body or "").strip():
        raise ValueError("A skill needs a name, a one-line description and its instructions.")
    if _store is not None:
        if any(e["kind"] == "skill" and e["name"] == slug for e in local_entries()):
            raise ValueError(f"A skill called {slug} exists already.")
        _store.add_catalog("skill", slug, {"category": "Added by you", "about": _clean(description), "link": f"skill:{slug}"}, body.strip())
        return {"name": slug, "stored": "database"}
    f = SKILLS / slug / "SKILL.md"
    if f.exists() or any(e["kind"] == "skill" and e["name"] == slug for e in local_entries()):
        raise ValueError(f"A skill called {slug} exists already.")
    f.parent.mkdir(parents=True)
    f.write_text(f"---\nname: {slug}\ndescription: {_yaml_line(description)}\nauthor: you\n---\n{body.strip()}\n")
    return {"name": slug, "path": str(f)}


def add_agent(name, role, department, description, skills, instructions):
    """A new agent profile of ours: agents/<name>.md, which HR can hire from then on."""
    slug = slug_name(name)
    if len(slug) < 2 or not (role or "").strip() or not (description or "").strip() or not (instructions or "").strip():
        raise ValueError("An agent needs a name, a role, a one-line description and instructions.")
    f = AGENTS / f"{slug}.md"
    if f.exists():
        raise ValueError(f"An agent called {name} exists already.")
    known = {e["name"] for e in local_entries() if e["kind"] == "skill"}
    skills = [s for s in (skills or []) if s in known]
    if _store is not None:
        if any(e["kind"] == "agent" and e["name"].lower() == name.strip().lower() for e in local_entries()):
            raise ValueError(f"An agent called {name} exists already.")
        _store.add_catalog("agent", name.strip(), {"category": department or "General", "about": _clean(description), "role": role.strip(),
                                                   "skills": skills, "instructions": instructions.strip(), "link": f"agent:{slug}"}, instructions.strip())
        return {"name": name.strip(), "stored": "database", "skills": skills}
    f.write_text(f"---\nname: {_yaml_line(name.strip())}\nrole: {_yaml_line(role)}\ndepartment: {_yaml_line(department or 'General')}\n"
                 f"description: {_yaml_line(description)}\nskills: [{', '.join(skills)}]\nauthor: you\n---\n{instructions.strip()}\n")
    return {"name": name.strip(), "path": str(f), "skills": skills}


def _yaml_line(text):
    import json as _json
    return _json.dumps(" ".join(str(text).split()))  # a quoted one-liner is valid YAML whatever it contains


def names_skill(name, text):
    """Does the text name this skill? Hyphenated names count as whole words; plain-word names (schema, launch,
    pricing...) only as a skill reference, `schema` or "schema skill", so ordinary prose doesn't pull them in."""
    n = re.escape(name)
    if "-" in name:
        return bool(re.search(rf"(?<![\w-]){n}(?![\w-])", text or ""))
    return bool(re.search(rf"`{n}`|(?<![\w-]){n}\s+skill\b", text or "", re.I))


def skills_named(instructions):
    """The bundled skills the instructions name, in catalog order."""
    return [e["name"] for e in local_entries() if e["kind"] == "skill" and names_skill(e["name"], instructions)]


def skill_texts(instructions, limit=SKILL_CHARS):
    """The full method of every bundled skill the instructions name, to append to them: hired agents have no
    catalog tools, so the skills they are told to follow come with them."""
    out, used = [], 0
    for e in local_entries():
        if e["kind"] == "skill" and names_skill(e["name"], instructions):
            body = (e.get("body") or (frontmatter(Path(e["path"]).read_text())[1] if e.get("path") else "")).strip()
            if used + len(body) > limit:
                body = body[:max(0, limit - used)] + "\n[… cut]"
            out.append(f"\n\n## Skill: {e['name']}\n{body}")
            used += len(body)
            if used >= limit:
                break
    return "".join(out)


def parse_skills(md):
    """A community list of skills: '### Category' headings under '## Skills', then '- [name](link) - description'."""
    out, category, inside = [], "", False
    for line in md.splitlines():
        if line.startswith("## "):
            inside = line.strip() == "## Skills"
        elif inside and line.startswith("### "):
            category = line[4:].strip()
        elif inside and (m := _LINK.match(line)):
            out.append({"kind": "skill", "source": "community", "name": m.group(1).strip(), "link": m.group(2),
                        "category": category, "about": _clean(re.sub(r"\*By .*$", "", m.group(3)))})
    return out


def parse_agents(md):
    """A community list of agents: one '## [Name](link)' section each, a one-line summary, '### Category' and
    '### Description'."""
    out = []
    for block in re.split(r"\n(?=## \[)", md)[1:]:
        head = re.match(r"## \[([^\]]+)\]\(([^)\s]+)\)", block)
        if not head:
            continue
        lines = block.splitlines()[1:]
        summary = next((l for l in lines if l.strip() and not l.lstrip().startswith(("<", "!", "#"))), "")
        cat = re.search(r"### Category\s*\n+(.+)", block)
        desc = re.search(r"### Description\s*\n(.*?)(?:\n### |\Z)", block, re.S)
        about = summary + (" " + desc.group(1) if desc else "")
        out.append({"kind": "agent", "source": "community", "name": head.group(1).strip(), "link": head.group(2),
                    "category": cat.group(1).strip() if cat else "", "about": _clean(about)})
    return out


def community(cache=None, fetch=None):
    """The community lists, from the cache when it is fresh, else downloaded again (the old cache if that fails)."""
    cache = Path(cache or CACHE)
    try:
        data = json.loads(cache.read_text())
        if time.time() - data.get("fetched", 0) < REFRESH_S and data.get("entries"):
            return data["entries"]
    except (OSError, ValueError):
        data = {}
    fetch = fetch or (lambda url: urllib.request.urlopen(url, timeout=20).read().decode("utf-8", "replace"))
    entries = []
    for part in (lambda: parse_agents(fetch(SOURCES["agent"])), lambda: parse_skills(fetch(SOURCES["skill"]))):
        try:
            entries += part()
        except Exception:  # one list down: the other still counts
            pass
    if not entries:
        return data.get("entries") or []
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"fetched": time.time(), "entries": entries}))
    return entries


def catalog(cache=None, fetch=None):
    """Ours first, then the community lists."""
    return local_entries() + community(cache, fetch)


STOPWORDS = {"a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "with", "by", "at", "is", "be", "we",
             "our", "new", "who", "can", "that", "this", "need", "needs"}


def _words(text):
    return re.findall(r"[a-z0-9][a-z0-9+#]*", text.lower())


def search(query, entries=None, k=8, kind=None):
    """The k entries that match the query best: words in the name count most, then category, then description.
    Ours and bundled entries win ties. kind: only "agent" or only "skill"."""
    entries = catalog() if entries is None else entries
    words = set(_words(query)) - STOPWORDS
    scored = []
    for e in entries:
        if kind and e["kind"] != kind:
            continue
        name, cat = _words(e["name"]), _words(e["category"])
        about = _words(e["about"] + " " + e.get("role", "") + " " + " ".join(e.get("skills", [])))
        hit = lambda w, toks: any(t == w or (len(w) > 3 and t.startswith(w)) for t in toks)  # design -> designer
        score = sum(3 * hit(w, name) + 2 * hit(w, cat) + hit(w, about) for w in words)
        if score:
            scored.append((score + (e.get("source") != "community"), e))
    scored.sort(key=lambda x: -x[0])
    return [e for _, e in scored[:k]]


def guide_urls(link):
    """Where a skill's guide (SKILL.md, else README) may be, for a GitHub link to a repo or a folder in one."""
    m = re.match(r"https://github\.com/([^/]+)/([^/#?]+)(?:/(?:tree|blob)/([^/]+)/?(.*?))?/?(?:[#?].*)?$", link or "")
    if not m:
        return []
    owner, repo, branch, path = m.group(1), m.group(2), m.group(3) or "HEAD", (m.group(4) or "").rstrip("/")
    if path.endswith(".md"):
        return [f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}"]
    base = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/" + (path + "/" if path else "")
    return [base + "SKILL.md", base + "README.md"]


def _cut(text, where):
    if len(text) > SKILL_CHARS:
        text = text[:SKILL_CHARS] + f"\n\n[… cut at {SKILL_CHARS:,} characters]"
    return f"[{where}]\n{text}"


def read_guide(name_or_link, entries=None, fetch=None):
    """The guide behind a catalog entry (by name), a bundled file (skills/... or agents/...) or a GitHub link."""
    fetch = fetch or (lambda url: urllib.request.urlopen(url, timeout=20).read().decode("utf-8", "replace"))
    want = name_or_link.strip()
    if re.match(r"(skills|agents)/[\w./-]+\.(md|html|js|mjs|cjs|ts|tsx|css|json|py|sh|csv|txt|xml|xsd|yaml|yml|svg)$", want):
        f = (HERE / want).resolve()
        if f.is_relative_to(HERE) and f.is_file():  # templates and scripts come whole: a cut one wouldn't run
            return _cut(f.read_text(), want) if f.suffix == ".md" else f"[{want}]\n{f.read_text()}"
        return f"No bundled file {want!r}."
    entry = None
    if not want.startswith("http"):
        entries = catalog() if entries is None else entries
        entry = next((e for e in entries if e["name"].lower() == want.lower()), None) or \
            next((e for e in entries if want.lower() in e["name"].lower()), None)
        if entry is None:
            return f"Nothing called {want!r} in the catalog; use find_talent to look it up."
        if entry.get("body") and not entry.get("path"):  # added in Settings: only its text, from the database
            return _cut(entry["body"], entry.get("link") or entry["name"])
        if entry.get("path"):
            text = entry.get("body") or Path(entry["path"]).read_text()
            home = Path(entry["path"]).parent
            files = sorted(f for f in home.rglob("*") if f.is_file() and f.name not in ("SKILL.md", "LICENSE", "NOTICE"))
            refs = [f for f in files if f.suffix == ".md"]
            kit = [f for f in files if f.suffix != ".md"]
            def listing(group, cap=60):
                names = [r.relative_to(HERE).as_posix() for r in group]
                return ", ".join(names[:cap]) + (f" (and {len(names) - cap} more)" if len(names) > cap else "")
            if refs or kit:  # listed first, so a long guide's cut doesn't hide them
                text = "".join(f"{label} (open with read_talent): {listing(group)}\n" for label, group in
                               (("Reference notes", refs), ("Templates, scripts and data, to save into the project", kit))
                               if group) + "\n" + text
            return _cut(text, entry["link"])
    for url in guide_urls(entry["link"] if entry else want):
        try:
            return _cut(fetch(url), url)
        except Exception:
            continue
    return f"Couldn't open a guide for {want!r}; use its description from find_talent."


def describe(e):
    who = {"ours": "ours", "community": "community"}.get(e.get("source"), f"bundled from {e.get('source')}")
    return f"- [{e['kind']}, {who}] {e['name']} ({e['category']}): {e['about']} <{e['link']}>"


def find_talent_tool(entries=None):
    """A tool for HR: look up agents and skills to model a new team member on."""
    from anthropic import beta_tool

    def find_talent(query: str) -> str:
        """Search the talent catalog: our own ready-to-hire agent profiles and skills first, then proven agents
        and skills from the community. Use what you find to write the new member's instructions: their methods,
        checklists and standards. Search two or three ways (e.g. "ui design", "accessibility", "react frontend").

        Args:
            query: The skills or work you are looking for.
        """
        found = search(query, entries)
        if not found:
            return "Nothing in the catalog matches; write the role from your own knowledge."
        return "\n".join(describe(e) for e in found)
    return beta_tool(find_talent)


def read_talent_tool(entries=None):
    """A tool for HR: open an agent profile or a skill's full guide."""
    from anthropic import beta_tool

    def read_talent(name_or_link: str) -> str:
        """Open one of our agent profiles, or the full guide (SKILL.md or README) of a skill or agent found with
        find_talent, or of a GitHub link the client gave. Build the new member's instructions from it, not just
        from its one-line description.

        Args:
            name_or_link: The entry's name as find_talent showed it, a skills/... or agents/... path, or a
                https://github.com/... link.
        """
        text = read_guide(name_or_link, entries)
        skill = skill_of(name_or_link)
        if skill and not text.startswith(("Nothing called", "No bundled file", "Couldn't open")):
            import agentic_os  # the UI's Workflow tab shows which skills are used, by whom
            stack = agentic_os._stack()
            agentic_os._emit({"type": "skill", "agent_id": stack[-1] if stack else None, "skill": skill,
                              "file": name_or_link if "/" in name_or_link else None})
        return text
    return beta_tool(read_talent)


def skill_of(name_or_link):
    """The bundled skill a read_talent request opens (by name, or a file inside its folder), else None."""
    want = (name_or_link or "").strip()
    m = re.match(r"skills/([\w-]+)/", want)
    if m:
        return m.group(1)
    names = {e["name"] for e in local_entries() if e["kind"] == "skill"}
    return want if want in names else next((n for n in names if n.lower() == want.lower()), None)
