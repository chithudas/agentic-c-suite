"""Workflows: named recipes that say which skills and MCP servers to use, step by step, for a kind of work (a SaaS
MVP, a landing page, a security review). They are ours, built from the bundled skills and the MCP catalog. Pick one in
Create AI Workforce and its guide goes with the brief, so the manager plans along it and every agent sees it.

With a server they live in the database's catalog (kind "workflow"), where Settings can add more; without one, the
built-in list below is used."""
import re

# name -> about, then steps of (what, skills, mcp). Every skill and server named here must exist (a test checks).
BUILTIN = {
    "saas-mvp": {
        "about": "From an idea to a working, tested web app with a backend, a frontend and a launch checklist",
        "steps": [
            ("Sharpen the idea and write the spec", ["idea-refine", "spec-driven-development", "writing-plans"], ["fetch"]),
            ("Design the data model and the API", ["domain-modeling", "database-design", "api-and-interface-design"], ["context7"]),
            ("Build the backend with tests first", ["fastapi-patterns", "test-driven-development", "error-handling"], ["context7", "git"]),
            ("Build the frontend", ["frontend-design", "frontend-ui-engineering", "better-ui"], ["context7", "playwright"]),
            ("Test it like a user and fix what breaks", ["webapp-testing", "e2e-testing", "systematic-debugging"], ["playwright", "chrome-devtools"]),
            ("Review security and get it ready to ship", ["security-review", "verification-before-completion", "shipping-and-launch"], ["git"]),
        ]},
    "landing-page": {
        "about": "A fast, persuasive landing page: positioning, copy, design, SEO and conversion tracking",
        "steps": [
            ("Research the market and the competitors", ["market-research", "competitor-profiling", "customer-research"], ["fetch"]),
            ("Position the offer and write the copy", ["product-marketing", "copywriting", "offers"], []),
            ("Design and build the page", ["frontend-design", "design-taste", "better-typography"], ["playwright"]),
            ("Make it findable and measurable", ["seo-audit", "schema", "conversion-tracking"], ["chrome-devtools"]),
            ("Improve conversion", ["cro", "marketing-psychology", "ab-testing"], []),
        ]},
    "mobile-app": {
        "about": "A React Native (Expo) app from screens to the app stores",
        "steps": [
            ("Plan the screens and the flows", ["planning-and-task-breakdown", "ui-ux-design", "onboarding"], []),
            ("Build the app", ["mobile-development", "expo-router", "react-native-best-practices"], ["context7"]),
            ("Polish the interface and the motion", ["expo-ui", "gestures", "animate-expo"], []),
            ("Test it", ["react-native-testing", "systematic-debugging"], ["git"]),
            ("Release it", ["eas-app-stores", "eas-update", "aso"], []),
        ]},
    "security-review": {
        "about": "A threat model, a code audit and fixes, with proof that each fix works",
        "steps": [
            ("Map the attack surface and the threats", ["security-threat-model", "change-impact"], ["repomix", "git"]),
            ("Audit the code and the dependencies", ["security-audit", "security-review", "find-bugs"], ["git"]),
            ("Fix and harden", ["security-and-hardening", "security-best-practices", "test-driven-development"], ["context7"]),
            ("Prove the fixes", ["verification-before-completion", "requesting-code-review"], ["playwright"]),
        ]},
    "market-research-report": {
        "about": "A sourced research report on a market: size, competitors, customers and a recommendation",
        "steps": [
            ("Gather sources", ["research", "market-research"], ["fetch", "markitdown"]),
            ("Profile the competitors", ["competitor-profiling", "competitors", "product-teardown"], ["fetch"]),
            ("Understand the customers", ["customer-research", "pricing"], []),
            ("Write the report with charts", ["better-writing", "diagram-design", "docx"], []),
        ]},
    "launch-campaign": {
        "about": "A product launch: plan, content, emails, social posts and PR",
        "steps": [
            ("Plan the launch", ["launch", "marketing-plan", "content-strategy"], []),
            ("Write the content", ["copywriting", "social", "humanizer"], ["fetch"]),
            ("Set up emails", ["emails", "email-best-practices", "react-email"], []),
            ("Reach the press and communities", ["public-relations", "community-marketing", "influencer-marketing"], []),
            ("Measure and iterate", ["analytics", "growth-experiments", "attribution"], []),
        ]},
    "codebase-onboarding": {
        "about": "Understand an existing codebase and document it: architecture, decisions and how to work in it",
        "steps": [
            ("Pack and read the codebase", ["codebase-onboarding", "codebase-design"], ["repomix", "git"]),
            ("Draw the architecture", ["diagram-design", "documentation-and-adrs"], []),
            ("Write the guides", ["better-writing", "writing-for-agents"], ["markitdown"]),
        ]},
    "data-pipeline": {
        "about": "Ingest, clean and analyse data, with a notebook and a short report of the findings",
        "steps": [
            ("Design the pipeline", ["data-pipelines", "database-design"], ["context7"]),
            ("Load and clean the data", ["python-patterns", "xlsx", "error-handling"], ["markitdown"]),
            ("Analyse it", ["data-science", "jupyter-notebook"], []),
            ("Report the findings", ["better-writing", "diagram-design"], []),
        ]},
    "ui-redesign": {
        "about": "Redesign an existing interface: audit, design system, rebuild and an accessibility pass",
        "steps": [
            ("Audit the current interface", ["interface-review", "accessibility-audit", "viewport-audit"], ["playwright", "chrome-devtools"]),
            ("Set the design direction and system", ["design-taste", "design-md", "better-colors"], []),
            ("Rebuild the screens", ["frontend-ui-engineering", "better-layout", "react-components"], ["context7"]),
            ("Add motion and polish", ["better-motion", "design-polish", "animation-performance"], ["chrome-devtools"]),
            ("Check accessibility again", ["better-accessibility", "webapp-testing"], ["playwright"]),
        ]},
}


def _store():
    from agentic_os import talent
    return talent._store


def entries():
    """Every workflow as {name, about, steps: [{what, skills, mcp}], source}."""
    s = _store()
    if s is not None:
        return [{"name": r["name"], "source": r["source"], **r["data"]} for r in s.catalog("workflow")]
    return [{"name": n, "source": "ours", **_data(w)} for n, w in BUILTIN.items()]


def _data(w):
    return {"about": w["about"], "steps": [{"what": a, "skills": list(sk), "mcp": list(m)} for a, sk, m in w["steps"]]}


def seed_entries():
    return [{"kind": "workflow", "name": n, "source": "ours", "data": _data(w)} for n, w in BUILTIN.items()]


def get(name):
    return next((w for w in entries() if w["name"] == name), None)


def guide(name):
    """The workflow as Markdown for the brief, or '' if there is no such workflow."""
    w = get(name)
    if not w:
        return ""
    lines = [f"## Workflow to follow: {w['name']}", w.get("about", ""), "",
             "Plan the work along these steps, in order. Each step names the skills to open (read_skill) and the MCP "
             "tools to use when you have them; a step that doesn't apply can be skipped, with a word on why.", ""]
    for i, st in enumerate(w["steps"], 1):
        extra = [f"skills: {', '.join(st['skills'])}"] if st.get("skills") else []
        extra += [f"MCP: {', '.join(st['mcp'])}"] if st.get("mcp") else []
        lines.append(f"{i}. {st['what']}" + (f" ({'; '.join(extra)})" if extra else ""))
    return "\n".join(lines)


def add(name, about, steps):
    """A new workflow from Settings: steps as [{what, skills, mcp}]; unknown skills and servers are refused."""
    from agentic_os import mcp_servers, talent
    name = re.sub(r"[^a-z0-9-]+", "-", (name or "").strip().lower()).strip("-")[:60]
    if not name:
        raise ValueError("Give the workflow a name.")
    if get(name):
        raise ValueError(f"{name} exists already.")
    skills = {e["name"] for e in talent.local_entries() if e["kind"] == "skill"}
    servers = set(mcp_servers.CATALOG) | set(mcp_servers.custom())
    clean = []
    for st in steps or []:
        what = str(st.get("what") or "").strip()[:200]
        sk, mc = [str(x) for x in st.get("skills") or []], [str(x) for x in st.get("mcp") or []]
        bad = [x for x in sk if x not in skills] + [x for x in mc if x not in servers]
        if bad:
            raise ValueError(f"Not in the catalog: {', '.join(bad)}")
        if what:
            clean.append({"what": what, "skills": sk, "mcp": mc})
    if not clean:
        raise ValueError("Give the workflow at least one step.")
    data = {"about": (about or "").strip()[:300], "steps": clean}
    s = _store()
    if s is None:
        raise ValueError("Workflows are added through the app's server.")
    s.add_catalog("workflow", name, data)
    return {"name": name, **data, "stored": "database"}
