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
    "rag-assistant": {
        "about": "An AI assistant that answers from your documents: ingestion, retrieval, guardrails and evals",
        "steps": [
            ("Define what it must answer and how to measure it", ["spec-driven-development", "evaluating-llms-harness"], ["fetch"]),
            ("Ingest and chunk the documents", ["llamaindex", "sentence-transformers"], ["markitdown"]),
            ("Store and retrieve", ["chroma", "qdrant-vector-search", "langchain"], ["context7"]),
            ("Shape the answers", ["instructor", "dspy", "prompt-engineering"], []),
            ("Add guardrails", ["llamaguard", "prompt-guard"], []),
            ("Evaluate and trace", ["langsmith-observability", "phoenix-observability", "evaluating-llms-harness"], []),
        ]},
    "fine-tune-model": {
        "about": "Fine-tune an open model for a task, with data prep, training, evals and a reproducible recipe",
        "steps": [
            ("Plan the model, data and budget", ["ml-training-recipes", "experimental-design"], ["fetch"]),
            ("Prepare the data", ["huggingface-datasets", "huggingface-tokenizers", "exploratory-data-analysis"], []),
            ("Train with LoRA or full fine-tuning", ["peft-fine-tuning", "unsloth", "fine-tuning-with-trl"], ["context7"]),
            ("Track the experiments", ["weights-and-biases", "mlflow"], []),
            ("Evaluate against the baseline", ["evaluating-llms-harness", "statistical-analysis"], []),
            ("Package the recipe", ["documentation-and-adrs"], ["git"]),
        ]},
    "llm-deployment": {
        "about": "Serve a model in production: quantize, pick an engine, load-test and watch cost and latency",
        "steps": [
            ("Pick the engine and hardware", ["serving-llms-vllm", "sglang", "llama-cpp"], ["context7"]),
            ("Quantize", ["gguf-quantization", "awq-quantization", "quantizing-models-bitsandbytes"], []),
            ("Speed it up", ["speculative-decoding", "optimize-for-gpu"], []),
            ("Deploy", ["modal-serverless-gpu", "skypilot-multi-cloud-orchestration", "docker-patterns"], []),
            ("Load-test and observe", ["performance-optimization", "observability-and-instrumentation"], []),
        ]},
    "ai-safety-review": {
        "about": "Red-team an AI feature and add guardrails, with a written safety policy",
        "steps": [
            ("Write the safety policy", ["constitutional-ai", "security-threat-model"], []),
            ("Red-team it: jailbreaks and prompt injection", ["prompt-guard", "security-review"], ["fetch"]),
            ("Add input and output guardrails", ["llamaguard", "nemo-guardrails"], []),
            ("Check the fixes hold", ["evaluating-llms-harness", "verification-before-completion"], []),
        ]},
    "multi-agent-system": {
        "about": "Design and build a system of cooperating AI agents, with tools, hand-offs and tracing",
        "steps": [
            ("Design the agents and their hand-offs", ["ai-agent-engineering", "crewai-multi-agent", "context-engineering"], ["sequential-thinking"]),
            ("Build their tools", ["mcp-builder", "api-and-interface-design"], ["context7"]),
            ("Wire them together", ["langchain", "dispatching-parallel-agents"], []),
            ("Trace and evaluate", ["langsmith-observability", "evaluating-llms-harness"], []),
        ]},
    "data-analysis-report": {
        "about": "Answer a business question from data: explore, analyse, chart and report",
        "steps": [
            ("Frame the question", ["research", "hypothesis-generation"], []),
            ("Load and explore the data", ["exploratory-data-analysis", "xlsx", "dask"], ["markitdown"]),
            ("Analyse", ["statistical-analysis", "statsmodels"], []),
            ("Chart it", ["seaborn", "scientific-visualization"], []),
            ("Write the report", ["better-writing", "docx"], []),
        ]},
    "ab-test": {
        "about": "Design, run and read out an A/B test you can trust",
        "steps": [
            ("Write the hypothesis and metric", ["hypothesis-generation", "ab-testing"], []),
            ("Size it", ["statistical-power", "experimental-design"], []),
            ("Instrument it", ["conversion-tracking", "analytics"], ["chrome-devtools"]),
            ("Read it out", ["statistical-analysis", "uncertainty-and-units"], []),
        ]},
    "demand-forecast": {
        "about": "Forecast demand or revenue with honest ranges, and turn it into a plan",
        "steps": [
            ("Gather the history", ["exploratory-data-analysis", "xlsx"], ["markitdown"]),
            ("Build the forecasts", ["timesfm-forecasting", "statsmodels", "pymc"], []),
            ("Check accuracy and ranges", ["statistical-analysis", "uncertainty-and-units"], []),
            ("Turn it into a plan", ["inventory-demand-planning", "scientific-visualization"], []),
        ]},
    "research-paper": {
        "about": "A literature-backed paper or white paper, with figures and a talk",
        "steps": [
            ("Review the literature", ["literature-review", "citation-management"], ["fetch", "markitdown"]),
            ("Form and test the argument", ["scientific-critical-thinking", "hypothesis-generation"], []),
            ("Write it", ["scientific-writing", "markdown-mermaid-writing"], []),
            ("Figures and slides", ["scientific-visualization", "scientific-slides"], []),
            ("Review it like a referee", ["peer-review"], []),
        ]},
    "grant-proposal": {
        "about": "A funding proposal: aims, evidence, plan, budget and a review before submission",
        "steps": [
            ("Find the evidence", ["literature-review", "research"], ["fetch"]),
            ("Write the aims and plan", ["research-grants", "scientific-writing"], []),
            ("Budget and timeline", ["planning-and-task-breakdown", "xlsx"], []),
            ("Review before submitting", ["peer-review", "better-writing"], []),
        ]},
    "api-service": {
        "about": "A documented, tested backend API with a contract, auth and deployment",
        "steps": [
            ("Design the contract", ["api-and-interface-design", "domain-modeling"], ["context7"]),
            ("Build it test-first", ["fastapi-patterns", "test-driven-development", "database-design"], ["git"]),
            ("Secure it", ["security-and-hardening", "error-handling"], []),
            ("Test the contract", ["api-contract-testing"], []),
            ("Document and deploy", ["documentation-and-adrs", "docker-patterns", "ci-cd-and-automation"], ["git"]),
        ]},
    "compliance-audit": {
        "about": "Check a product against a standard (HIPAA, ISO and the like), fix the gaps and file the evidence",
        "steps": [
            ("Map the requirements", ["iso-standards-readiness", "hipaa-compliance"], ["fetch", "markitdown"]),
            ("Find the gaps", ["security-audit", "healthcare-phi-compliance"], ["repomix"]),
            ("Fix and document", ["security-and-hardening", "documentation-and-adrs"], []),
            ("Index the evidence", ["verification-before-completion"], ["git"]),
        ]},
    "seo-content-engine": {
        "about": "Content that ranks and gets cited by AI search: research, pages, schema and measurement",
        "steps": [
            ("Research keywords and competitors", ["seo-audit", "competitor-profiling"], ["fetch"]),
            ("Plan the content", ["content-strategy", "programmatic-seo"], []),
            ("Write it", ["copywriting", "humanizer"], []),
            ("Mark it up", ["schema", "ai-seo"], ["chrome-devtools"]),
            ("Measure", ["analytics", "conversion-tracking"], []),
        ]},
    "fundraising-pack": {
        "about": "An investor pack: market, model, deck and data room",
        "steps": [
            ("Size the market", ["market-research", "market-research-reports"], ["fetch"]),
            ("Model the business", ["investor-materials", "xlsx"], []),
            ("Build the deck", ["pptx", "scientific-slides"], []),
            ("Prepare the data room", ["documentation-and-adrs", "pdf"], []),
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
