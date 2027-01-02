"""MCP servers as agent tools. A team YAML turns servers on under `mcp:` and a role lists the ones it uses
(`mcp: [context7, fetch]`). Each server starts once per project folder, in the background, and its tools join the
role's tools like any other, for every provider (the app calls them itself; nothing depends on Claude's MCP support).

Local servers run inside the same bubblewrap sandbox as run_command, with the network on: your home folder is
hidden and only the project folder is writable, so a browser server can't open file:///home/... or your keys.
Without bwrap (or gVisor's runsc, with AGENTIC_OS_SANDBOX=gvisor), local servers aren't started. Remote servers (`url:`) are called over HTTP.

A server that fails to start is reported once and skipped: the run carries on without it."""
import asyncio
import json
import os
import re
import shlex
import threading
from pathlib import Path

# Built-in servers: start them by name with `mcp: {context7: true}`. `tools` keeps the schema list short (every tool's
# schema goes with every request); `exclude` drops tools that reach outside the project or run arbitrary code.
CATALOG = {
    "context7": {
        "about": "Live, version-specific library docs and code examples (Upstash Context7)",
        "command": "npx -y @upstash/context7-mcp", "env": ["CONTEXT7_API_KEY"]},
    "fetch": {
        "about": "Read any web page as Markdown (MCP reference Fetch server)",
        "command": "uvx mcp-server-fetch"},
    "playwright": {
        "about": "Drive a real browser through accessibility snapshots: open pages, click, type, fill forms (Microsoft Playwright MCP)",
        "command": "npx -y @playwright/mcp@latest --headless --isolated --browser chrome --no-sandbox",
        "tools": ["browser_navigate", "browser_navigate_back", "browser_snapshot", "browser_click", "browser_type",
                  "browser_fill_form", "browser_press_key", "browser_select_option", "browser_hover", "browser_wait_for",
                  "browser_console_messages", "browser_network_requests", "browser_resize", "browser_evaluate",
                  "browser_handle_dialog", "browser_close"]},
    "codegraph": {
        "about": "A code knowledge graph of the project: how X works or reaches Y, callers and blast radius, in one call (CodeGraph)",
        # indexes the project once (kept out of git), then stays in step as agents edit; --force because the sandbox's
        # HOME sits inside the project folder, which CodeGraph would otherwise take for a parent of home
        "command": "export CODEGRAPH_TELEMETRY=0 DO_NOT_TRACK=1; [ -d .codegraph ] || npx -y @colbymchenry/codegraph@latest "
                   "init -y --force --local-only . >&2; exec npx -y @colbymchenry/codegraph@latest serve --mcp --no-telemetry --path {workspace}"},
    "obscura": {
        "about": "Fast, light headless browser: read pages as Markdown, links or text, click and fill forms (Obscura)",
        "command": "obscura mcp --slim"},
    "chrome-devtools": {
        "about": "Chrome DevTools: Lighthouse audits, performance traces, console and network (Chrome DevTools MCP)",
        "command": "npx -y chrome-devtools-mcp@latest --headless --isolated --no-usage-statistics --no-performance-crux --chrome-arg=--no-sandbox",
        "tools": ["new_page", "navigate_page", "list_pages", "select_page", "take_snapshot", "list_console_messages",
                  "get_console_message", "list_network_requests", "get_network_request", "lighthouse_audit",
                  "performance_start_trace", "performance_stop_trace", "performance_analyze_insight", "emulate",
                  "resize_page", "evaluate_script", "close_page"]},
    "github": {
        "about": "GitHub: repositories, issues, pull requests and Actions (GitHub's official remote server)",
        "url": "https://api.githubcopilot.com/mcp/", "headers": {"Authorization": "Bearer ${GITHUB_TOKEN}"},
        "env": ["GITHUB_TOKEN"]},
    "serena": {
        "about": "Semantic code search and symbol-level editing for the project (Serena)",
        "command": "uvx --from git+https://github.com/oraios/serena serena start-mcp-server --context ide-assistant --project {workspace}"},
    # Official servers from their makers' own GitHub repositories (commands as their READMEs give them). Each is off
    # until a team turns it on; one whose keys aren't set is skipped with a note, and the run carries on.
    "sequential-thinking": {
        "about": "Step-by-step reasoning with revisable thoughts for hard problems (MCP reference server)",
        "command": "npx -y @modelcontextprotocol/server-sequential-thinking"},
    "time": {
        "about": "Current time and time-zone conversion (MCP reference server)",
        "command": "uvx mcp-server-time"},
    "git": {
        "about": "Read the project's git history, diffs and branches (MCP reference server)",
        "command": "uvx mcp-server-git --repository {workspace}"},
    "markitdown": {
        "about": "Turn PDF, Word, Excel, PowerPoint, HTML and images into Markdown (Microsoft MarkItDown)",
        "command": "uvx markitdown-mcp"},
    "repomix": {
        "about": "Pack a codebase into one AI-friendly file for review or hand-over (Repomix)",
        "command": "npx -y repomix --mcp"},
    "brave-search": {
        "about": "Web, news, image and video search (Brave Search's official server)",
        "command": "npx -y @brave/brave-search-mcp-server --transport stdio", "env": ["BRAVE_API_KEY"]},
    "tavily": {
        "about": "Search, extract and crawl the web for research (Tavily's official remote server)",
        "url": "https://mcp.tavily.com/mcp/", "headers": {"Authorization": "Bearer ${TAVILY_API_KEY}"},
        "env": ["TAVILY_API_KEY"]},
    "exa": {
        "about": "Neural web and code search, company and people research (Exa's official remote server)",
        "url": "https://mcp.exa.ai/mcp", "headers": {"Authorization": "Bearer ${EXA_API_KEY}"},
        "env": ["EXA_API_KEY"]},
    "firecrawl": {
        "about": "Scrape, crawl and extract structured data from websites (Firecrawl's official server)",
        "command": "npx -y firecrawl-mcp@latest", "env": ["FIRECRAWL_API_KEY"]},
    "browserbase": {
        "about": "Cloud browsers for automation and scraping (Browserbase's official server)",
        "command": "npx -y @browserbasehq/mcp", "env": ["BROWSERBASE_API_KEY", "BROWSERBASE_PROJECT_ID"]},
    "apify": {
        "about": "Run Apify Actors: ready-made scrapers and automations (Apify's official server)",
        "command": "npx -y @apify/actors-mcp-server", "env": ["APIFY_TOKEN"]},
    "notion": {
        "about": "Search, read and write Notion pages and databases (Notion's official server)",
        "command": "npx -y @notionhq/notion-mcp-server", "env": ["NOTION_TOKEN"]},
    "mongodb": {
        "about": "Query MongoDB databases and Atlas, read-only (MongoDB's official server)",
        "command": "npx -y mongodb-mcp-server@latest --readOnly", "env": ["MDB_MCP_CONNECTION_STRING"]},
    "clickhouse": {
        "about": "Explore and query ClickHouse databases (ClickHouse's official server)",
        "command": "uv run --with mcp-clickhouse --python 3.12 mcp-clickhouse",
        "env": ["CLICKHOUSE_HOST", "CLICKHOUSE_USER", "CLICKHOUSE_PASSWORD"]},
    "elevenlabs": {
        "about": "Text to speech, voice cloning and transcription (ElevenLabs' official server)",
        "command": "uvx elevenlabs-mcp", "env": ["ELEVENLABS_API_KEY"]},
    "magic-ui": {
        "about": "Generate modern UI components from a description (21st.dev Magic)",
        "command": "npx -y @21st-dev/magic@latest", "env": ["TWENTY_FIRST_API_KEY"]},
    "microsoft-learn": {
        "about": "Search Microsoft's official docs and code samples: Azure, .NET, Microsoft 365 (Microsoft Learn's remote server, free, no key)",
        "url": "https://learn.microsoft.com/api/mcp"},
    "cloudflare-docs": {
        "about": "Up-to-date Cloudflare reference docs: Workers, Pages, R2, D1 and more (Cloudflare's documentation server)",
        "url": "https://docs.mcp.cloudflare.com/mcp"},
    "aws-docs": {
        "about": "Search and read AWS documentation and get recommendations (AWS Labs' documentation server)",
        "command": "uvx awslabs.aws-documentation-mcp-server@latest"},
    "huggingface": {
        "about": "Search Hugging Face models, datasets, Spaces and papers (Hugging Face's official remote server)",
        "url": "https://huggingface.co/mcp", "headers": {"Authorization": "Bearer ${HF_TOKEN}"}, "env": ["HF_TOKEN"]},
    "neon": {
        "about": "Manage Neon Postgres projects and branches, and run SQL (Neon's official remote server)",
        "url": "https://mcp.neon.tech/mcp", "headers": {"Authorization": "Bearer ${NEON_API_KEY}"}, "env": ["NEON_API_KEY"]},
    "sentry": {
        "about": "Look up Sentry issues, errors and traces to debug production (Sentry's official server)",
        "command": "npx -y @sentry/mcp-server@latest", "env": ["SENTRY_AUTH_TOKEN"]},
    "qdrant": {
        "about": "Store and search memories in a Qdrant vector collection (Qdrant's official server)",
        "command": "uvx mcp-server-qdrant", "env": ["QDRANT_URL", "COLLECTION_NAME"]},
}
# Where to get each server's keys: the maker's own sign-up or key page, shown as a link beside the key fields.
KEY_URLS = {
    "context7": "https://context7.com/dashboard",
    "github": "https://github.com/settings/personal-access-tokens/new",
    "brave-search": "https://api-dashboard.search.brave.com/app/keys",
    "tavily": "https://app.tavily.com/home",
    "exa": "https://dashboard.exa.ai/api-keys",
    "firecrawl": "https://www.firecrawl.dev/app/api-keys",
    "browserbase": "https://www.browserbase.com/settings",
    "apify": "https://console.apify.com/settings/integrations",
    "notion": "https://www.notion.so/profile/integrations",
    "mongodb": "https://cloud.mongodb.com/",
    "clickhouse": "https://console.clickhouse.cloud/",
    "elevenlabs": "https://elevenlabs.io/app/developers/api-keys",
    "magic-ui": "https://21st.dev/magic/console",
    "huggingface": "https://huggingface.co/settings/tokens",
    "neon": "https://console.neon.tech/app/settings/api-keys",
    "sentry": "https://sentry.io/settings/account/api/auth-tokens/",
    "qdrant": "https://cloud.qdrant.io/",
}
for _n, _u in KEY_URLS.items():
    CATALOG[_n]["key_url"] = _u


def key_url(name, cfg, builtin):
    """Where to get a server's keys. A built-in server takes it from KEY_URLS, so one stored in the database before the
    link existed still shows it; a server you added keeps its own, if it has one."""
    url = (KEY_URLS.get(name) if builtin else None) or (cfg or {}).get("key_url") or ""
    return url if str(url).startswith("https://") else ""

RESULT_CHARS = 20_000   # a tool result keeps at most this much text (page snapshots can be huge)
START_TIMEOUT = 180     # first start downloads the server
CALL_TIMEOUT = 120

_loop = None
_servers = {}           # (name, workspace) -> _Server
_lock = threading.Lock()


def _event_loop():
    global _loop
    with _lock:
        if _loop is None:
            _loop = asyncio.new_event_loop()
            threading.Thread(target=_loop.run_forever, daemon=True, name="mcp").start()
        return _loop


CUSTOM_FILE = Path(os.environ.get("AGENTIC_OS_MCP_FILE", "~/.config/agentic-os/mcp.json")).expanduser()


def custom():
    """Servers added from the Settings page: {name: {about, command or url, env}}, from the database when the server
    keeps the catalog there, otherwise from mcp.json."""
    from agentic_os import talent
    if talent._store is not None:
        return {r["name"]: r["data"] for r in talent._store.catalog("mcp") if r["source"] != "builtin"}
    return json_custom()


def json_custom():
    """Servers in mcp.json (where they were kept before the database, and still are without a server)."""
    try:
        data = json.loads(CUSTOM_FILE.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def add_custom(name, about, command=None, url=None, env=()):
    """Register a server by name, so a team can turn it on with `mcp: {name: true}` like a built-in one."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,40}", name or ""):
        raise ValueError("Name: 2-41 lowercase letters, digits or dashes.")
    if name in CATALOG or name in custom():
        raise ValueError(f"{name} exists already.")
    if bool(command) == bool(url):
        raise ValueError("Give either a command (a local server) or a URL (a remote one).")
    if url and not re.match(r"https://", url):
        raise ValueError("A remote server's URL must start with https://")
    env = [e for e in (env or []) if re.fullmatch(r"[A-Z][A-Z0-9_]{1,60}", e)]
    entry = {"about": (about or "").strip()[:300], **({"command": command.strip()} if command else {"url": url.strip()}), **({"env": env} if env else {})}
    from agentic_os import talent
    if talent._store is not None:
        talent._store.add_catalog("mcp", name, entry)
        return entry
    data = custom() | {name: entry}
    CUSTOM_FILE.parent.mkdir(parents=True, exist_ok=True)
    CUSTOM_FILE.write_text(json.dumps(data, indent=2))
    os.chmod(CUSTOM_FILE, 0o600)
    return entry


def spec(name, cfg):
    """The server's settings: the catalog entry (built in, or added in Settings), overridden by the YAML's (`true`
    means the catalog as is)."""
    from agentic_os import talent
    row = next((r["data"] for r in talent._store.catalog("mcp") if r["name"] == name), None) if talent._store is not None else None
    base = dict(row or CATALOG.get(name) or custom().get(name) or {})
    if isinstance(cfg, dict):
        base.update(cfg)
    elif cfg is not True:
        raise ValueError(f"mcp: {name}: use `true` for a built-in server, or give command: or url:")
    if not base.get("command") and not base.get("url"):
        raise ValueError(f"mcp: {name} isn't built in: give it a command: (local) or url: (remote)")
    return base


def _expand(text, env):
    for k, v in env.items():
        text = text.replace("${" + k + "}", v)
    return text


class _Server:
    def __init__(self, name, cfg, workspace):
        self.name, self.cfg, self.workspace = name, cfg, workspace
        self.session, self.tools, self.error = None, [], None
        self._stop = None

    async def _run(self, ready):
        from agentic_os import settings as _keys
        saved = _keys.read_keys()  # keys entered in Settings, from the local keys file
        env = {k: os.environ.get(k) or saved.get(k) for k in self.cfg.get("env", []) if os.environ.get(k) or saved.get(k)}
        argv = None
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
            if self.cfg.get("url"):
                from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
                missing = [k for k in self.cfg.get("env", []) if k not in env]
                if missing:
                    raise RuntimeError(f"set {', '.join(missing)} to use it")
                headers = {k: _expand(v, env) for k, v in (self.cfg.get("headers") or {}).items()}
                transport = streamable_http_client(self.cfg["url"], http_client=create_mcp_http_client(headers=headers))
            else:
                from agentic_os import sandbox_argv, sandbox_missing
                if sandbox_missing():
                    raise RuntimeError(sandbox_missing())
                cmd = self.cfg["command"].replace("{workspace}", shlex.quote(str(self.workspace)))
                argv = sandbox_argv(self.workspace, cmd, network=True, env=env, caches=True)
                transport = stdio_client(StdioServerParameters(command=argv[0], args=argv[1:]))
            async with transport as streams:
                async with ClientSession(streams[0], streams[1]) as session:
                    await session.initialize()
                    listed = (await session.list_tools()).tools
                    keep, drop = self.cfg.get("tools"), set(self.cfg.get("exclude") or [])
                    self.tools = [t for t in listed if (keep is None or t.name in keep) and t.name not in drop]
                    self.session, self._stop = session, asyncio.Event()
                    ready.set()
                    await self._stop.wait()
        except BaseException as e:  # a broken server never takes the run down with it
            while isinstance(e, BaseExceptionGroup) and e.exceptions:  # the real cause, not "unhandled errors in a TaskGroup"
                e = e.exceptions[0]
            self.error = f"{type(e).__name__}: {e}"[:300] if not isinstance(e, asyncio.CancelledError) else "stopped"
        finally:
            self.session = None
            if argv:
                from agentic_os import gvisor_forget
                await asyncio.to_thread(gvisor_forget, argv)  # a gVisor container left behind when it was stopped
            ready.set()

    def start(self):
        self.workspace.mkdir(parents=True, exist_ok=True)
        (self.workspace / ".agent-home").mkdir(exist_ok=True)
        loop = _event_loop()
        ready = threading.Event()
        loop.call_soon_threadsafe(lambda: loop.create_task(self._run(ready)))
        if not ready.wait(START_TIMEOUT):
            self.error = f"didn't start within {START_TIMEOUT} s"
        return self

    def call(self, tool, args):
        if not self.session:
            return f"error: the {self.name} server isn't running ({self.error or 'stopped'})"
        fut = asyncio.run_coroutine_threadsafe(self.session.call_tool(tool, args), _event_loop())
        try:
            result = fut.result(CALL_TIMEOUT)
        except Exception as e:
            return f"error: {self.name}.{tool} failed: {type(e).__name__}: {e}"[:1000]
        parts = []
        for c in result.content or []:
            if getattr(c, "type", "") == "text":
                parts.append(c.text)
            elif getattr(c, "type", "") == "resource" and hasattr(c.resource, "text"):
                parts.append(c.resource.text)
            else:
                parts.append(f"[{getattr(c, 'type', 'content')} omitted]")
        structured = _field(result, "structured_content", "structuredContent")
        if not parts and structured is not None:
            parts.append(json.dumps(structured))
        text = "\n".join(parts) or "(no output)"
        if len(text) > RESULT_CHARS:
            text = text[:RESULT_CHARS] + f"\n[... cut: {len(text):,} characters in all]"
        return ("error: " if _field(result, "is_error", "isError") else "") + text


def _field(obj, *names):  # mcp v2 names fields in snake_case, v1 in camelCase
    for n in names:
        if hasattr(type(obj), "model_fields") and n in type(obj).model_fields or n in getattr(obj, "__dict__", {}):
            return getattr(obj, n)
    return None


def server(name, cfg, workspace):
    """The running server for this project folder, started on first use."""
    workspace = Path(workspace).resolve()
    key = (name, str(workspace))
    with _lock:
        s = _servers.get(key)
    if s is None or (s.error and not s.session):
        s = _Server(name, cfg, Path(workspace)).start()
        with _lock:
            _servers[key] = s
    return s


def tools_for(names, mcp_cfg, workspace, taken=(), report=None):
    """Tools for a role's `mcp: [...]`. Names that clash with tools the role has get the server's name in front.
    report(text) hears about servers that couldn't start."""
    from anthropic import beta_tool
    out, taken = [], set(taken)
    for name in names:
        if name not in (mcp_cfg or {}):
            raise ValueError(f"role uses mcp server {name!r}, but the team's mcp: section doesn't turn it on")
        s = server(name, spec(name, mcp_cfg[name]), workspace)
        if s.error and not s.session:
            if report:
                report(f"MCP server {name} isn't available ({s.error}); agents carry on without it")
            continue
        for t in s.tools:
            tool_name = t.name if t.name not in taken else f"{name}_{t.name}"[:64]
            taken.add(tool_name)
            schema = _field(t, "input_schema", "inputSchema") or {"type": "object"}

            def call(_s=s, _t=t.name, **kwargs):
                return _traced(_s, _t, kwargs)
            out.append(beta_tool(call, name=tool_name, description=(t.description or t.name)[:1024], input_schema=schema))
    return out


_calls = iter(range(1, 1 << 62))


def _traced(s, tool, args):
    """Call the tool and tell the UI it started and ended (the Workflow tab shows MCP servers in use)."""
    import agentic_os
    stack, cid = agentic_os._stack(), next(_calls)
    base = {"type": "mcp", "call": cid, "agent_id": stack[-1] if stack else None, "server": s.name, "tool": tool}
    agentic_os._emit({**base, "phase": "start"})
    out = s.call(tool, args)
    agentic_os._emit({**base, "phase": "done", "ok": not out.startswith("error:")})
    return out


def status():
    """Servers started in this process: name, project folder, running or why not, tool count."""
    with _lock:
        items = list(_servers.items())
    return [{"server": name, "project": Path(ws).name, "running": bool(s.session), "error": s.error,
             "tools": len(s.tools)} for (name, ws), s in items]


USE = {  # when to reach for each built-in server: said in the role's instructions, so agents use them, not just have them
    "context7": "before you write or fix code that calls a library or framework, look up its current docs with "
                "resolve-library-id and query-docs instead of relying on memory",
    "fetch": "when a task needs anything from the web (a spec, a changelog, an error message, a competitor page), fetch it",
    "playwright": "before you report UI work done, open the running app in the browser, click through the change and "
                  "check what you see",
    "codegraph": "before you read files to understand code, ask codegraph_explore how it works or what calls it, and check "
                 "its blast radius before you change a function; treat the source it returns as already read",
    "obscura": "to read web pages quickly (as Markdown, links or text); for checking UI work, use the playwright browser",
    "chrome-devtools": "for performance, accessibility or console and network questions, run a Lighthouse audit or a trace",
    "github": "for repository, issue, pull request and Actions questions",
    "serena": "to find symbols and references across the project before editing",
}


def guidance(names, mcp_cfg):
    """The line a role's instructions get about its MCP servers: what each is and when to use it."""
    return "Your MCP tools (they run in the project sandbox, with network). Use them: " + "; ".join(
        f"{n} ({spec(n, mcp_cfg[n]).get('about', n)}): {USE.get(n, 'use it when the task calls for it')}" for n in names) + "."


def stop_all():
    with _lock:
        servers = list(_servers.values()); _servers.clear()
    for s in servers:
        if s._stop:
            _event_loop().call_soon_threadsafe(s._stop.set)
