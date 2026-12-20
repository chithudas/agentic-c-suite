<div align="center">

<img src="docs/logo.png" width="180" alt="Agentic C-Suite logo">

# Agentic C-Suite

**Your AI mini-factory. Put an idea in, get finished work out.**

Run a whole AI company from one idea. A CEAO agent plans the work, department heads hand it to specialists, everyone works in parallel,
and you approve the final result, on NVIDIA, Claude, OpenAI or any model you plug in.

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Providers](https://img.shields.io/badge/models-NVIDIA%20%7C%20Claude%20%7C%20OpenAI-76b900)
[![Watch for new company models](https://img.shields.io/github/watchers/chithudas/agentic-c-suite?style=social&label=Watch%20for%20new%20models)](https://github.com/chithudas/agentic-c-suite/subscription)

![Detailed UI tour: every tab and sidebar option, and a live run with time, token use and the model chosen for each task](docs/ui-tour.gif)

</div>

## Why Agentic C-Suite

- **A real org chart, not a chain.** CEAO → 9 department heads → 21 specialists (engineering, legal, finance,
  security, sales, marketing, HR…). Managers delegate, review, send work back and decide.
- **Parallel by default.** Independent work goes out at once; a per-provider request cap keeps you under rate limits.
- **Smart model switching.** A small model rates every task and sends it to the provider's cheap, mid or top
  model, escalating on failure, so you pay top-model prices only where it matters.
  NVIDIA Nemotron, Claude Haiku/Sonnet/Opus, OpenAI GPT, or your own.
- **You stay in charge.** Nothing ships without your approval; send it back with changes as often as you like,
  and edit every agent's instructions right in the UI.
- **Never lose work.** Every step, every agent's memory and every file is checkpointed to SQLite. Stop, close the
  laptop, come back, press **Resume**.
- **Projects.** Many projects side by side, each with its own folder, runs, task progress and files you can
  read, edit and download.
- **Tiny and hackable.** Plain Python and one HTML page. Teams are YAML; tools are plain functions.

## A mini-factory that's easy to use

Agentic C-Suite works like a small factory on your laptop. You don't write prompts or wire up agents yourself.

1. **Pick a company model.** A ready-made team with its roles, departments and hand-offs already set up.
2. **Type your idea.** One sentence is enough, for example *"a shared to-do list app for small teams"*.
3. **Press Run.** Watch the org chart light up as work moves from desk to desk.
4. **Approve.** Review the result, send it back with changes, or approve it. Download the files.

No servers or database to set up. One `pip install`, one command, one browser tab.

## Company models

Six ready-made companies, all in `examples/`. More are on the way.

| Company model | What it produces | Agents |
|---|---|---|
| **Software company** (`software_company.yaml`) | Product spec, UX, architecture, code, tests, security review, legal and finance notes, launch plan | 31 |
| **Education company** (`education_company.yaml`) | Curriculum map, assessments, learning design, student-privacy review (FERPA, COPPA), school pilot plan, plus the app | 26 |
| **Health company** (`health_company.yaml`) | Clinical workflow and hazard log, HIPAA checklist, FHIR mapping, regulatory assessment, plus clinic operations: insurance verification, billing and coding, patient collections, administration and medical records, medicine procurement and inventory, medical waste management | 39 |
| **ERP company** (`erp_company.yaml`) | Finance and supply-chain process maps, integrations, data migration, segregation of duties, go-live plan, plus the app | 28 |
| **Telecom company** (`telecom_company.yaml`) | Network design and NOC runbook, billing engine, SIM-swap and fraud controls, telecom regulatory checklist, plus the app | 29 |
| **Communication company** (`communication_company.yaml`) | Mail ingestion and parsing, classification and routing, SPF/DKIM/DMARC deliverability, phishing review, plus the app | 28 |
| Marketing agency (`agency.yaml`) | Strategy → research → copy → edit, as a simple pipeline | 4 |
| Research crew (`agents.yaml`) | Researched write-up on any topic | 2 |

Every company also has HR: hiring, payroll and benefits. Pick one from the **company switcher** at the top
of the app. Each company is led by a **CEAO** (Chief
Executive Agentic Officer) and an agentic C-suite of department heads with their specialists.

⭐ **Star** the repo and click **Watch → Custom → Releases** to hear when a new company model ships.
A company model is a single YAML file, so you can also build your own today (see [Company teams](#company-teams-examplessoftware_companyyaml)).

## Quick start

You need **Python 3.10 or newer** and git. Check with `python3 --version` (the Python built into macOS is
3.9, which is too old: get a newer one from [python.org](https://www.python.org/downloads/)).

```bash
git clone https://github.com/chithudas/agentic-c-suite
cd agentic-c-suite
python3 -m venv .venv                 # Windows: py -m venv .venv
source .venv/bin/activate             # Windows: .venv\Scripts\activate
python -m pip install -e ".[gateway]"
agentic-os ui examples/software_company.yaml     # opens http://127.0.0.1:8000
```

Next time, from the `agentic-c-suite` folder, activate again (`source .venv/bin/activate`) and run the last line.

Open **Settings**, paste a free [NVIDIA API key](https://build.nvidia.com/settings/api-keys) (or a Claude /
OpenAI key), type your idea, press **Run**.

## How it fits together

```mermaid
flowchart TB
    you(["You: idea + approval"]) --> ui["Browser UI<br/>Projects · Org chart · Tasks · Files · Settings"]
    ui --> runner["Runner"]
    runner <--> db[("SQLite checkpoints<br/>events · memory · task outputs")]
    runner --> ceo["CEAO agent"]
    ceo -->|delegate / delegate_parallel| heads["Department heads<br/>Product · Engineering · Legal · Finance · ..."]
    heads -->|delegate| specs["Specialists<br/>PM · Backend · Frontend · QA · ..."]
    specs -->|write_file / read_file| ws[("Project folder<br/>output/your-project")]
    ceo & heads & specs --> router{"Smart router<br/>simple · standard · complex"}
    router --> claude["Claude<br/>Haiku · Sonnet · Opus"]
    router --> gw["LiteLLM gateway<br/>(started for you)"]
    gw --> nvidia["NVIDIA Nemotron"]
    gw --> openai["OpenAI GPT"]
    gw --> more["Any LiteLLM provider"]
    ceo -->|final result| approve{"Your approval"}
    approve -->|request changes| ceo
    approve -->|approve| done(["Done"])
```

## Smart model switching

Every agent call is rated before it runs. A small, cheap router model reads the task and answers
`simple`, `standard` or `complex` with a one-line reason, and the task goes to that tier's model of the
provider you picked. You only pay top-model prices for the work that needs them.

```mermaid
flowchart LR
    task["Task"] --> r{"Router model<br/>rates it"}
    r -->|simple| s["Cheap model"]
    r -->|standard| m["Mid model"]
    r -->|complex| c["Top model"]
    s & m -->|empty, cut off or refused| up["Retry one tier up"]
    up --> c
```

| Tier | NVIDIA (default) | Claude | OpenAI |
|---|---|---|---|
| simple | Nemotron 3.5 Lightning 30B | Haiku 5.5 | GPT-5 nano |
| standard | Nemotron 3.5 Super 120B | Sonnet 5.5 | GPT-5 mini |
| complex | Nemotron 3 Ultra 550B | Opus 5.5 | GPT-5 |

- **Stays in one provider.** Pick NVIDIA and every tier is an NVIDIA model; pick Claude and every tier is Claude.
- **Managers think harder.** Anyone who manages a team never drops below `standard`; give any role a floor
  with `min_tier: complex`.
- **Self-correcting.** An empty, cut-off or refused reply is retried on the next tier up.
- **Visible.** The org chart and Tasks tab show which model each agent is running on.
- **Other modes.** `mixed` (heads on the top model, specialists on the mid one), one model for everyone,
  or `llm: <model id>` on a single role. Change the models per tier in `providers.yaml`.

## You approve, you steer

Agents never ship without you. When the CEAO finishes, the run pauses with a **Final result ready for your
approval** banner.

```mermaid
sequenceDiagram
    participant You
    participant CEAO
    participant Team
    CEAO->>Team: delegate work (in parallel)
    Team-->>CEAO: reports + files
    CEAO->>You: final result (run pauses, checkpointed)
    alt Request changes
        You->>CEAO: "Add dark mode, shorten the PRD"
        CEAO->>Team: hand rework to the right owners
        Team-->>CEAO: updated work
        CEAO->>You: revised result (round 2, 3, ...)
    else Approve
        You->>CEAO: Approve
    end
```

- **Request changes** as many rounds as you like; the CEAO splits the changes by owner and hands each one down
  to the team that does the work, hiring specialists through HR when a change needs new skills.
- **Safe to walk away.** A result waiting for approval survives restarts; **Resume** brings the banner back.
- **Edit the instructions.** **Edit team YAML** in the sidebar opens the whole team: every role's goal,
  backstory, instructions, who manages whom, tasks and models. Change it and save; the next run uses it.
- **Edit the output.** The **Files** tab lets you read, edit and download every file the team wrote, or the
  whole project as a zip.
- **Stop any time.** **Stop** halts after the current model call; nothing is lost.

## HR hires the specialists you need

Department heads lead; their teams do the work. A head can save plans, decisions and summaries, but code and
everything else goes to a team member. When nobody on the team fits a piece of work, or a member keeps failing
at it, the head calls **request_hire**: the HR Recruiter designs a new specialist, who joins that head's team at
once and stays for the rest of the run (and after a **Resume**).

The Recruiter hires from Agentic C-Suite's own talent, shipped in the package:

- **79 agent profiles** in [`agentic_os/agents/`](agentic_os/agents): every specialist from the six company
  models (so the software company can borrow the health company's Medical Billing & Coding Specialist), plus
  roles none of them have, such as Data Engineer, Mobile Developer, Site Reliability Engineer, Cloud Architect,
  Accessibility Specialist, SEO Specialist, Growth Marketer, Prompt Engineer and UI Designer.
- **150 skills** in [`agentic_os/skills/`](agentic_os/skills), all in one place: step-by-step methods, checklists,
  scripts and data the team works by. They cover engineering discipline (debugging, TDD, verification, planning,
  plan and code review, minimal code, specs, incremental delivery), stacks (FastAPI, Python, React, TypeScript, Rust,
  Postgres, Docker, CI/CD), design (DESIGN.md systems, art direction, UI/UX data, polish, diagrams, accessibility),
  documents (Word, Excel, PowerPoint, PDF), animation and launch films, security audits, 48 marketing and sales
  skills, and industry know-how (HIPAA and patient records, inventory and scheduling, telecom billing). A skill's
  scripts run in place: inside `run_command` the skills folder is mounted read-only at `$SKILLS_DIR`. Some skills are
  adapted from open-source projects; credits and licences are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Team roles take skills too: `skills: [design-md, javascript-animation]` on a role lists them in its instructions
and gives it `read_talent`, so it opens a guide in full only when a task needs it. In the software company the UX
Designer writes the project's `DESIGN.md`, the Frontend Dev builds to it, developers debug systematically and prove
work with real output before calling it done, the CTAO plans and reviews, and the Marketing Manager can make
animated launch videos.

Add your own: one Markdown file per agent or skill, with `name`, `role` (agents), `department` and `description`
at the top. HR searches yours first. A run hires at most 8 people; set `max_hires:` in a team YAML to change that,
or `hiring: false` to turn hiring off. Bundled third-party material is listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Library at a glance

- `Agent`: role, goal, backstory, instructions, tools, memory
- `Task`: description, expected output, context from other tasks
- `Agents`: `sequential` or `hierarchical` (a manager delegates to each agent as a tool)
- YAML teams (`roles -> tasks`, `{topic}`), custom tools from `tools.py`, built-in `web_search` / `web_fetch` (Claude)
- CLI: `agentic-os agents.yaml` or `agentic-os "prompt"`

## Use

```python
from agentic_os import Agent
Agent(instructions="You are a helpful assistant", tools=["web_search"]).start("Latest on fusion power?")
```

```bash
agentic-os examples/agents.yaml --topic "AI agents in healthcare"
agentic-os "Explain RAG in 3 bullets" --web
agentic-os ui examples/agents.yaml      # web UI on http://127.0.0.1:8000
agentic-os ui examples/software_company.yaml   # 31-role company: CEAO -> 9 heads -> 21 specialists
```

### Company teams (`examples/software_company.yaml`)

- `manager: ceo` names the top role; `manages: [...]` gives a role a team it can delegate to (any depth).
- `workspace: output/{project}` gives every role `write_file` / `read_file` / `list_files`, confined to that folder.
  The people who do the work (not the heads) also get `run_command`, so they can run tests and builds and report
  real output. It runs in a [bubblewrap](https://github.com/containers/bubblewrap) sandbox: only the project folder
  is writable, your home folder (keys, `~/.ssh`) is hidden, there is no network, and each command stops after
  5 minutes (at most 15). Set `AGENTIC_OS_COMMAND_NETWORK=1` to let commands install packages, or turn the tool off
  with `commands: false` in the YAML or `AGENTIC_OS_COMMANDS=0`. Without `bwrap` installed the tool isn't offered.
- `department:` groups roles. In the UI (or `from_yaml(..., only_departments=[...], lite=True,
  specialist_model="claude-sonnet-5-5")`) you can run some departments only, drop specialists (lite), or put
  specialists on a cheaper model.
- `model: auto` turns on smart model switching (see above); `auto:claude` / `auto:openai` pick the provider.
- The final result waits for your approval (UI, or `--approve` on the CLI); you can send it back with changes.
- UI runs are checkpointed to `agentic-os.db` (SQLite, next to the YAML): every event, each agent's memory, task
  outputs and a result waiting for approval. The **Runs** tab lists past runs; **Stop** halts a run after the
  current model call returns; **Resume** continues a stopped, failed or interrupted run (a server restart marks
  running runs as interrupted). On resume, agents get their memory back and each manager is told which reports
  already finished; a task that was mid-way starts over. Saved files stay on disk.
- Work runs in parallel where it can: a manager hands independent pieces to several team members at once
  (`delegate_parallel`), and a task with `context:` waits only for the tasks it names, so tasks whose inputs are
  ready run together (tasks without `context:` still wait for the one before). Up to 4 at once
  (`agentic_os.MAX_PARALLEL`); each agent still works on one thing at a time.
- **Files** tab: view, edit, download each generated file, or download the whole project as a zip.
- Legal and finance outputs are drafts for a licensed professional to review. Code is reviewed by reading, not run.

### Providers: NVIDIA (default), Claude, OpenAI, ...

Pick a **Provider** in the UI, then how to use it: **smart switching** (each task goes to that provider's
simple / standard / complex model, so NVIDIA tasks only use NVIDIA models and Claude tasks only Claude
models), heads on its complex model with specialists on standard, or one model for everyone.
Plain `model: auto` / `mixed` use the **default provider**, NVIDIA unless you change it in Settings.
In team YAML you can also name one: `model: auto:claude`, `model: mixed:openai`, a model id, or
`llm: <model id>` on one role.

**Several keys per provider.** Add up to 10 keys per provider in the Settings tab, name them and put them in
order. Calls use the first key; when it hits its rate limit or runs out of credit, the next key takes over.
Settings shows each key's requests in the last minute and tokens used. You can switch moving on off.

**API keys: Settings tab.** Paste each provider's key and save; keys are stored only on this computer in
`~/.config/agentic-os/keys.env` (chmod 600, override with `AGENTIC_OS_KEYS`) and never shown again. The
Claude key is optional: without it Claude uses your `ant auth login`. Saving restarts the model gateway.

**Model gateway.** Claude goes straight to Anthropic. Other providers go through LiteLLM, which
`agentic-os ui` starts on a free localhost port with a config generated from `providers.yaml` (beside the
team YAML; see `examples/providers.yaml`). The Quick start's `.[gateway]` install includes it. To add a
provider, add an entry with its key name, LiteLLM model naming and three models. Running your own gateway
instead: set `AGENTIC_OS_GATEWAY_URL` and `AGENTIC_OS_GATEWAY_TOKEN`, and keys stay yours to manage.

Claude-only extras (`web_search` / `web_fetch`, effort, refusal fallback) are left out on other providers.
The UI only accepts requests from pages on this computer.

Tools are plain Python functions with type hints and a docstring (`Args:` section). See [examples/](examples/).

Defaults: model `claude-opus-5-5`, server-side refusal fallback enabled (`fallbacks="default"`).

Check: `python3 test_agentic_os.py` (offline, no API calls).

## Contribute

Contributions of every size are welcome: a new company model, a provider, a bug fix, better docs.
See [CONTRIBUTING.md](CONTRIBUTING.md) to get started.

- 💡 [Submit an idea](https://github.com/chithudas/agentic-c-suite/issues/new?template=idea.yml)
- 💬 [Send feedback](https://github.com/chithudas/agentic-c-suite/issues/new?template=feedback.yml)

### Contributors

Everyone who helps is listed here. Thank you!

<a href="https://github.com/chithudas/agentic-c-suite/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=chithudas/agentic-c-suite" alt="Contributors">
</a>

## Help it grow

Agentic C-Suite is a one-person open-source project, and it grows by word of mouth. If it saved you time
or sparked an idea, a few small things make a big difference:

- ⭐ Star the repo, so others can find it
- Share what you built with it: a post, a demo, a screenshot of your org chart
- Mention it to a friend, a team or a community that would enjoy it
- Write about it, or show it in a talk or a video, and send me the link so I can share it too

## Author

Created by **Chidambara Das Ganesan Nageswari** ([GitHub](https://github.com/chithudas) · [LinkedIn](https://www.linkedin.com/in/chithudas/)).
Questions, feedback or partnerships: [open an issue](https://github.com/chithudas/agentic-c-suite/issues/new/choose).

### Other projects

- [agentos-kit](https://github.com/chithudas/agentos-kit): open-source multi-agent operating system for AI software development
- [soap_xml](https://github.com/chithudas/soap_xml): npm module for SOAP with raw XML actions
- [bitechat](https://github.com/chithudas/bitechat): bite chat
- [polypop.github.io](https://github.com/chithudas/polypop.github.io)
- [All projects](https://github.com/chithudas?tab=repositories)

## License

[MIT](LICENSE)
