<div align="center">

<img src="docs/logo.png" width="180" alt="Agentic C-Suite logo">

# Agentic C-Suite

**Your AI mini-factory. Put an idea in, get finished, checked work out.**

A whole AI company runs from one idea. A CEAO agent plans the work, department heads hand it to specialists,
everyone works in parallel with 367 built-in skills, QA runs the real checks, and you approve the result.
Works with NVIDIA (free tier), Claude, OpenAI or any model you plug in.

**367 skills · 31 MCP servers · 23 workflows · 97 agent profiles**, all in the box, kept in one catalog you can browse,
filter and extend from Settings.

[![License: AGPL-3.0 or commercial](https://img.shields.io/badge/license-AGPL--3.0%20%7C%20commercial-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Providers](https://img.shields.io/badge/models-NVIDIA%20%7C%20Claude%20%7C%20OpenAI-76b900)
![Skills](https://img.shields.io/badge/skills-367-8a63d2)
![MCP servers](https://img.shields.io/badge/MCP%20servers-31-22d3ee)
![Workflows](https://img.shields.io/badge/workflows-23-2dd4bf)
![Agent profiles](https://img.shields.io/badge/agent%20profiles-97-f59e0b)
[![Watch for new company models](https://img.shields.io/github/watchers/chithudas/agentic-c-suite?style=social&label=Watch%20for%20new%20models)](https://github.com/chithudas/agentic-c-suite/subscription)

![UI tour of a scripted demo run: Create AI Workforce with the saas-mvp workflow, the org chart filling in as the CEAO hands TeamTodo down to every department, the Workflows and Agents pages, the final result waiting for approval with QA's verdict, Tasks as Kanban and timeline, Activity, Memory, Files, Summary, Projects, and Settings with the skills grouped by area, the MCP server key fields and the workflows](docs/ui-tour-v4.gif)

</div>

## Why Agentic C-Suite

- **A real org chart, not a chain.** CEAO → department heads → specialists across product, engineering, security,
  legal, finance, sales, marketing and HR. Managers delegate, review, send work back and decide.
- **Work that's checked, not just claimed.** Developers run their own tests in a sandbox, and before anything
  reaches you QA runs every check in the project. A check that passed in an earlier round and fails now counts as
  a regression. You see QA's verdict next to the result.
- **367 skills, built in.** Proven methods for debugging, TDD, planning, code review, design systems, Word, Excel
  and PowerPoint, security audits, marketing and more. Each role gets the skills its job needs and opens them only
  when a task calls for one.
- **Parallel by default.** Independent work goes out at once, shared across your keys and paced to their
  requests-per-minute limit.
- **Smart model switching.** A small model rates every task and sends it to a cheap, mid or top model. If a
  provider takes a model down, work moves to the next tier instead of failing.
- **You stay in charge.** Nothing ships without your approval. Send it back with changes as often as you like.
- **Never lose work.** Every step, every agent's memory and every file is checkpointed. Stop, close the laptop,
  come back, press **Resume**.
- **Live docs and a real browser.** MCP servers give agents version-specific library docs (Context7), the web
  (Fetch) and a browser to test the app like a user (Playwright, Chrome DevTools), sandboxed like everything else.
- **Tiny and hackable.** Plain Python and one HTML page. Teams are YAML, skills are Markdown, tools are functions.

## How it works

1. **Pick a company model:** a ready-made team with roles, departments and hand-offs already set up.
2. **Type your idea:** one sentence is enough, such as *"a shared to-do list app for small teams"*. Attach a brief,
   a spec or mockups if you have them.
3. **Press Run:** the org chart lights up as work moves from desk to desk. A glowing comet flies from a manager to
   whoever it hands work to, and back up with the result; finished work flashes green (✓ done), failures red, and a
   new hire arrives in a burst of sparks. Whoever is working gets a pulsing ring, the CEAO's card shimmers while the
   run goes, the lines from a manager to its team flow while the team works, and parallel copies pop in as they
   join. Heads hire specialists when they need skills nobody on the team has. (Motion is off if your system asks for
   reduced motion.) Opening a run with many rounds of changes jumps straight to where it is now: the saved history
   loads behind a dimmed chart instead of replaying every old round on screen.
4. **Review:** when the team is done, QA checks everything and the result waits for you. Approve it, or send it back
   with changes. Read, edit and download every file the team wrote.

No servers or database to set up. One install, one command, one browser tab.

## Quick start

You need **Python 3.10 or newer** and git. Check with `python3 --version` (the Python built into macOS is 3.9,
which is too old: get a newer one from [python.org](https://www.python.org/downloads/)).

```bash
git clone https://github.com/chithudas/agentic-c-suite
cd agentic-c-suite
python3 -m venv .venv                 # Windows: py -m venv .venv
source .venv/bin/activate             # Windows: .venv\Scripts\activate
python -m pip install -e ".[gateway]"
agentic-os ui examples/software_company.yaml     # opens http://127.0.0.1:8000
```

Open **Settings → AI models & keys**, paste a free [NVIDIA API key](https://build.nvidia.com/settings/api-keys) (or a
Claude or OpenAI key), open **✦ Create AI Workforce**, type your idea and press **Run**. Next time, activate the
environment again and run the last line.

On Linux, install [bubblewrap](https://github.com/containers/bubblewrap) (`sudo apt install bubblewrap`) so agents
can run tests and builds in a sandbox. Without it everything else still works, but work is reviewed by reading.

The first `agentic-os ui` also installs the latest [Obscura](https://github.com/h4ckf0r0day/obscura) browser into
`~/.local/bin` (Linux and macOS), for agents that read the web. Run `agentic-os setup` to do it on its own.

## The app, page by page

One browser tab, with a menu on the left. Every number on every page comes from the run's own records: nothing is
estimated or made up, and what the app doesn't record (prices, priorities, deadlines) isn't shown.

| Page | What it's for |
|---|---|
| [**✦ Create AI Workforce**](#create-ai-workforce) | Describe the idea, attach documents, shape the team, pick a workflow and models, press Run |
| [**Overview**](#overview) | The command center: what's running, what needs you, a live mini org chart |
| [**Organization**](#organization) | The org chart, with hover cards and a side panel for every agent |
| [**Agents**](#agents) | The operations center: every agent's status, work, tokens and model |
| [**Projects**](#projects-and-runs) | The portfolio: progress, health and risk for every project |
| [**Workflows**](#workflows-page) | One run's stages, execution map, QA verdicts and approval rounds |
| [**Tasks**](#tasks) | Every task as a table, Kanban board, timeline or insights |
| [**Activity**](#activity) | The live feed, delegation, model usage, deliverables and errors |
| [**Memory**](#memory-and-handovers) | What each agent remembers, every hand-off, each round, and a handover document |
| [**Files**](#files) | The project's files: preview, upload, organise, download |
| [**Summary**](#summary) | The executive dashboard for any date range, with insights and exports |
| [**Runs**](#projects-and-runs) | Every run: compare, resume, run again |
| [**Finance**](#finance) | Where the tokens went, by department, model, agent and API key |
| [**Settings**](#settings) | Models and keys, routing, the catalog of skills, MCP servers, agents and workflows, security and health |

### Create AI Workforce

The **✦ Create AI Workforce** panel (top right, folds away) is where a run starts:

- **Idea**: one sentence is enough. Attach a brief, a spec, a sheet or mockups (PDF, Word, PowerPoint, Excel, text, pictures, or a zip of them): drop them
  on the box or paste a screenshot. Pictures are described in writing for the whole team.
- **Project name**, **team size** (full team, or lite: heads only) and **departments** to include.
- **Output folder** (optional): where a new project's files go, for example `~/code/teamtodo`. It is kept with the
  project, so every run and resume writes there, and Files, downloads and copied paths follow it. Empty means the team
  file's default folder. The agents' sandbox can change everything in this folder, so it must be inside your home
  folder (or a root listed in `AGENTIC_OS_OUTPUT_ROOTS`), not the home folder itself, not hidden (`~/.config`,
  `~/.ssh`) and not one holding the app's code, database or keys. A project keeps its folder: to use another, start
  a new project. **Projects → + New project** has the same field.
- **Workflow**: none, or a recipe the team follows step by step (see [Workflows](#workflows-recipes-a-run-follows)).
- **Provider** and **models**: smart routing by task difficulty, mixed, or one model for everyone.
- **Run** shows an estimate first; **Stop run** stops it and keeps everything for Resume.

### Overview

An animated start-up, then **Current work**: the run's project and brief with its status (working, waiting for your
approval, interrupted), and the change request it is on now (its title, when you gave it, the full text on demand, and
this round's tasks done and working, so a resumed run doesn't look like it started over). Then cards for agents, active work, tasks done and anything needing your attention, a live mini
org chart, an activity chart, each department's share of the work, recent events and quick actions. Times read as days,
hours, minutes and seconds. Approving a final result gets a small celebration.

### Organization

You at the top, the CEAO under you, and one column per department (**+ more** unfolds long teams). The chart comes
alive as work moves: a comet flies from a manager to whoever it hands work to and back with the result, finished work
flashes green, failures red, a new hire arrives in a burst of sparks, and whoever is working gets a pulsing ring.

- **Hover** anyone for a card: how long they've been working, which LLM they're on, tasks and tokens, and their skills
  and MCP servers (the ones used this run lit up).
- **Click** anyone for a side panel: Overview, Tasks, Activity, Tools, Model, Memory, Traces (each task step by step:
  model choice, skills, MCP calls, hand-offs), Performance and History.
- Other views: **Department** (who worked for whom), **Workload** (tasks and tokens per agent) and **Performance**
  (each department's success rate). Zoom, fit, full screen and drag to pan.
- A run with many rounds of changes opens where it is now: the history loads behind a dimmed chart instead of replaying.

### Agents

Cards for total, running, idle, stopped and failed agents, tasks, failures, work in parallel and tokens; then a table of
every agent (department, kind, status, tasks with a live progress bar, failures, time busy, first start, last activity,
tokens, model). Sort any column, filter, choose columns, select rows, and export agents or execution records as CSV or
JSON. **Pause run** and **Resume run** act on the whole run. **Assign task** writes a change request for that agent
while a round waits for your approval (work reaches agents through the CEAO).

### Workflows page

The command center for one run:

- The five stages (Starting, Team at work, QA check, Waiting for you, Done), the current one glowing.
- Ten cards: team size, working now, agents used, skills assigned, in use and used, MCP servers and calls, failed tasks
  and retries.
- An **execution map** drawn from the team's real structure (idea, CEAO, each executive with its team, specialists, QA,
  your approval, done), with moving comets on the live connections.
- Run intelligence, a searchable delegation table, every QA check with its PASS or FAIL verdict, and every approval
  round and change request. **Approve** goes through the same gate as the approval bar.
- **Pause**, **Resume**, **Retry failed** and **View traces** sit in the header. The full skills and MCP tables, used
  and in use, are one click below.

### Tasks

Cards for total, in progress, waiting for an agent, waiting for you, completed, failed and cancelled (click one to
filter), status pills, search, and filters by agent, department, project and start time. The number beside Tasks in
the menu is the open tasks: in progress, waiting for an agent and waiting for you, as the cards count them. Four views:

- **Table**, paged, with real progress (a manager's task counts the tasks it delegated).
- **Kanban**: to do, in progress, waiting, review, done and failed, with cards gliding between columns as they move.
- **Timeline**: every task on a time axis, indented by delegation, with QA checks, approvals and change requests marked.
- **Insights**: success rate, average duration, trends, workload by agent and department, retries and failures.

Click a task for its description, agent, manager, progress, timeline, delegation chain, retries, tool calls, result or
error, and deliverables. **New Task** reaches the CEAO as a change request during an approval round, or starts a run.

### Activity

Cards for events, tasks started, completed and failed, active agents, delegations, model calls and tokens, a trend and
the success rate, and six views: **Live feed** (every event, searchable and filterable, with a raw Log tab per task),
**Delegation** (who handed work to whom), **Executions** (the step-by-step tree), **Model usage** (tokens by model,
input and output, calls, provider errors), **Deliverables** (every file saved, linked to the task that wrote it) and
**Errors** (failed tasks, run errors and failed MCP calls, with Retry for a failed run). If the live stream drops, the
page reconnects from the last event it saw and says when updates have stalled.

### Memory and handovers

- **Agent memory**: what each agent carries into its next task (its last 10 tasks and answers), searchable across agents.
- **Handovers**: every hand-off with the brief and what came back, grouped by round.
- **Iteration history**: each round as a timeline card (tasks, failures, agents, tokens, files, QA verdicts, stops and
  resumes, the result sent to you and your decision).
- **Handover document**: where the run stands (brief, status, latest result, change requests, open work, failures,
  recent files, busiest agents) as Markdown to copy or download, for a person or the next run.

### Files

Cards for files, folders, storage, this week's changes, what agents made in the open run and the trash; a folder tree
with breadcrumbs; grid and table views; search; type filters; sorting; and recent files.

- **Upload** by dropping files anywhere (or onto a folder): progress, cancel, retry, type and size checks (20 MB) and
  duplicate detection (replace or keep both).
- **Preview** Markdown, code, CSV, JSON, images and PDFs, with details (who made it, the task, related files, an
  outline) and history (every save recorded in the run).
- **New folder, rename, copy, move** (also by dragging), copy path, download, **ZIP** of a selection, and **move to
  trash**, which asks first and can be undone. Nothing is deleted for good here. Earlier versions aren't kept.

### Projects and Runs

**Projects** is the portfolio: cards for total, active, completed, interrupted, failed and at-risk projects; each project
with progress, tasks, failures, agents, runs, files, last activity and a health score (the success rate of its finished
tasks, less for a failed latest run or a quiet week) with its delivery risk; grid, table and timeline views; sortable
column headers; filters; and a panel with Open, Resume, Run again and Export.

**Runs** is the execution and recovery center: counts by outcome, success rate, average duration, tasks and tokens; a
sortable, searchable table with column choice and CSV export; and a run panel (overview with the prompt, timeline,
delegation, tasks, models, tools and logs, deliverables, errors, checkpoints).

- Click a run to unfold its **prompt** (with Copy), settings, attached files and change requests.
- The prompt is **editable**: change it and press **Start run with this prompt**. The original run keeps its own.
- **Run again** loads a run's prompt and settings into Create AI Workforce; nothing starts by itself.
- **Resume** continues from the last checkpoint. **Compare** puts any two runs side by side.

### Summary

The executive dashboard for 7, 30 or 90 days or a custom range: projects, agents, tasks done and failed, run success
rate, tokens, average run time and approval requests (each opens its page); insights from the records (most productive
department, top agents, projects needing attention, unusual token days, repeated failures); and charts for execution,
completion, tokens, productivity, department performance, success versus failure, and models. Export **CSV**, or
**PDF** through the print dialog. The open run's result has its own **Run result** tab, which a live approval opens.

### Finance

Where the tokens went: this run by department, model and agent, tokens over time, and each saved API key's calls and
tokens today and in all (key names only, never the keys). The providers don't report prices, so it counts tokens.

### Settings

| Section | What's there |
|---|---|
| **General** | Landing page, time format, motion |
| **AI models & keys** | Paste each provider's keys (several per provider: the next takes over when one runs out), name them, set their order, pick the default provider |
| **Model routing** | The simple, standard and complex models per provider, fallback, a log of each model choice with its reason, and **View providers.yaml** |
| **Team files** | Every company YAML the app keeps, to open or edit |
| **✦ Skills** · **⌁ MCP servers** · **☺ Agents** · **⇢ Workflows** | The catalog, below |
| **Integrations** | The MCP servers this team turns on, and whether each is running |
| **Security** | Local-only access, read-only mode, approvals, where keys live, the sandbox, and whether database encryption is on |
| **Notifications** | Which live toasts you get |
| **Storage & backup** | Database size, project files, disk, trash, and a ZIP of the project |
| **Advanced** | Runtime limits and the variables that set them |
| **System health** | Live checks: backend, database, model gateway, keys, storage, MCP servers, agent runtime |

**The catalog.** Skills, MCP servers, agents and workflows each have a section, with its total beside it in the
Settings menu. Each opens with animated totals (click one to filter by it), then:

- **Search**, and **filter chips** that show how many entries each would match.
- **Group** by area, department, status, key, kind or origin, in folding groups; **sort** by name, most used, size,
  skills or steps, either way; **cards or a compact list**. The layout you pick is remembered in the browser.
- **Details** for every entry: a skill's full text and which roles use it; a server's command, the keys it needs and the
  snippet to turn it on; an agent's skills and servers; a workflow's steps, with **Use in Create AI Workforce**.
- **+ Add** a skill, an agent profile (hireable at once), an MCP server (usable by name in a team file) or a workflow.
- Skills are grouped into 14 areas: Engineering practice, Stacks, Quality and security, Design and interface, Mobile,
  Platforms and data, AI and agents, Data and ML, Research and writing, Marketing and sales, Writing and comms,
  Documents, Media and Industry.

**MCP server keys.** Open a server to see the keys it needs and whether each is set, and to save, replace or remove
them. A **Get a key ↗** link opens the maker's own sign-up or key page in a new tab. Cards mark each key ✓ or ✗, and a **Key missing** filter shows what still needs one. Keys are kept with the LLM
keys in the local keys file, never in the database, and never sent back to the page.

### Everywhere

- **Search** agents, projects and files from the top bar (press `/`); **Ctrl+K** opens the command palette (pages,
  actions, projects, runs, agents).
- The **bell** keeps the approvals, results, hires and failures that also pop up as toasts.
- The left menu folds to icons with **Collapse**; **☰ Setup** hides the run setup column. Both are remembered.
- Motion is off if your system asks for reduced motion, or if you pick **No animation** in Settings → General.
- **Read-only mode**: start with `AGENTIC_OS_READONLY=1` to show the app without letting anyone run anything (a demo,
  or a preview of a branch). Every page works, but running, stopping, approving and saving answer 403.

### Where things are kept

| What | Where |
|---|---|
| Runs, events, agent memory, task outputs, projects | `agentic-os.db` beside the team file (SQLite) |
| The catalog: skills, agent profiles, MCP servers, workflows | the `catalog` table. The bundled ones are copied in at start; skill folders stay on disk for their templates and scripts |
| Team YAMLs | the `teams` table. Teams saved in the app are kept only there; the YAMLs in `examples/` seed a new install, and a file you drop or edit on disk is taken in as the newer version |
| `providers.yaml` | the `config` table, taken in from the file (and again when the file is edited) |
| API keys, LLM and MCP | `~/.config/agentic-os/keys.env`, readable by you alone. Never in the database |
| Project files | `output/<project>/` beside the team file |

**Encryption at rest.** Point `AGENTIC_OS_DB_KEY_FILE` at a private file holding a secret (at least 12 characters,
`chmod 600`; `~/.config/agentic-os/db.key` is used if it exists). The catalog, the team YAMLs and `providers.yaml` are
then sealed in `agentic-os.db`: a key is derived from the secret with scrypt, and each value is encrypted and
authenticated with Fernet (`cryptography`). Without the key those columns are unreadable, and the server won't start
without it or with a wrong one. Plain rows are sealed on the first start with a key. Entry names stay plain for
lookups, and run history isn't covered. **Keep a copy of the secret somewhere safe:** without it, what you added
can't be recovered.

### The API behind the page

Everything the page does goes through a small local HTTP API (127.0.0.1 only). The read-only parts are handy for
scripts:

| Read | Change (refused in read-only mode) |
|---|---|
| `GET /runs`, `/runstats?run=…`, `/insights`, `/health` | `POST /run` (with `workflow`), `/resume`, `/stop`, `/approve` |
| `GET /catalog` (skills with areas, agents, MCP servers with which keys are set, workflows) | `POST /catalog` (add a skill, agent, MCP server or workflow) |
| `GET /teams`, `/team?file=…`, `/providers` | `POST /save` (a team YAML), `/design` (a super team) |
| `GET /memory?run=…&agent=…`, `/memories?run=…` | `POST /mcpkey` (an MCP server's key), `/settings` (LLM keys) |
| `GET /raw`, `/zip?paths=…` (files) | `POST /upload`, `/fs` (folders, rename, move, trash) |

## Super team: a company designed for your idea

Don't see a company model that fits? Open **✨ Super team** at the top of the app: a page of its own for designing a
company for one idea, in four steps (Idea, Options, Design, Review and run). Type the idea (or start from one of the
examples), pick your options and press **Design the team**. A designer agent on your provider's strongest model
writes a team YAML for it in steps, so no answer is too long to come back whole: first the structure (departments,
heads, specialists and the CEAO's phases), then each department's briefs, three departments at a time. The result: the departments it needs (5 to 9), a head for each, 20 to 40 specialists with concrete
instructions and the files they save, skills from the catalog, MCP servers where they help, QA and HR. The app checks
the design (one top role, every team member exists, no loops, everyone reachable, a department and instructions for
each role) and sends any problems back to be fixed. Skills or servers that don't exist are dropped.

**Options shape the design.** Every choice goes to the designer as a rule, and the page remembers them in your browser:

| Option | What it does |
|---|---|
| **Team size** | Compact (3 to 5 departments, 10 to 20 roles), Balanced (5 to 9, 20 to 40) or Large (7 to 10, 35 to 55) |
| **Departments** | Click a department to require it, again to leave it out, again to let the designer decide |
| **Deliverables** | Web app, mobile app, API, admin dashboard, marketing site, docs, pitch deck, launch plan, financial model, legal documents: someone owns each |
| **Tech stack** | Typed or picked from suggestions; the team is staffed for it |
| **Compliance** | GDPR, HIPAA, SOC 2, PCI DSS, ISO 27001, WCAG, FERPA, COPPA, CCPA: each gets an owner and a checklist |
| **QA and hiring** | QA before approval on or off, with up to 5 fix rounds; hiring during the run on or off, with the most hires allowed. Written into the team file |
| **Workflow** | Plan the CEAO's phases along a workflow recipe, with its skills and servers; the run follows it too |
| **MCP servers** | Which servers the designer may hand out (all, only those needing no key, or your pick); keys you haven't set are marked |
| **Anything else** | Free-form notes for the designer |

The side panel sums up your choices with the expected team size, then shows the design's progress: a ring, and the
steps (reading the requirements, structure, each department's briefs, checking) with the time taken. The options are
also noted at the top of the team file. API: `POST /design` takes them as `options`.

**Have a requirements document?** Press **Attach requirements** (or drop files on the idea box, or paste a screenshot):
PDF, Word, PowerPoint, Excel (.xlsx), text, CSV, JSON, YAML, HTML, pictures, or a zip of any of these, up to 20 MB a file and 40 MB in all. The idea becomes
optional. The designer reads the documents' text and a written description of each picture, and designs the team for
everything they ask for. When you press **Run this team** the same files go to the team, saved in the project's
`brief/` folder and summarised into the brief, just like files attached on the main page. An Excel workbook is read sheet by sheet, as rows of values. A zip is opened
in memory and the readable files inside it are read (up to 50); nothing in it is unpacked to disk or run, and the brief
lists anything it left out.

![Super team page (a scripted demo): start from an example idea, pick options (team size, required and left-out departments, deliverables, stack, compliance, a workflow, the MCP servers allowed), watch the design progress, then review PawBook: counts, the CEAO's phases and one card per department, search, the roles table and the team file](docs/super-team-v2.gif)

**You review it before anything runs.** The review opens with the team's counts (roles, departments, specialists,
skills, MCP servers, QA, hiring) and three tabs: **Organization** (the CEAO with the phases of the work, and one card per
department with its head and specialists, their skills and MCP servers; find a role, skill or server, click anyone to
read their full instructions, or expand all), **Roles table** (sortable) and **Team file (YAML)** (copy or download).
Then **Run this team**, **Redesign**, **⇩ YAML**, or **Open in main page** to adjust it with **Edit team YAML**. The team
is kept in the app's database, joins the company switcher, and is listed under *Your super teams* (searchable, newest
first) to review again.

For "a mobile and web app for independent dog groomers: booking, SMS reminders, payments, pet history" it designed
*GroomerFlow*: 28 roles across product, engineering (backend, mobile, web, QA), DevOps, security, legal and privacy,
marketing, finance (with a billing-ops specialist) and HR.

An example ships in the repo: `examples/agentflow-studio_team.yaml`, *AgentFlow Studio*, designed from the idea "a
LangChain / LangGraph / LangSmith kind of app": 27 roles across product, engineering, security, legal, marketing,
finance and HR. Open it from the company switcher, or review it on the Super team page.

From the terminal: `agentic-os design "your idea"` saves the team; add `--attach requirements.pdf` (repeat for more
files) to design from documents, and `--run` to run it.

## Company models

Six ready-made companies in `examples/`, each led by a **CEAO** (Chief Executive Agentic Officer) and a C-suite of
department heads with their specialists. Every company has HR for hiring, payroll and benefits.

| Company model | What it produces | Agents |
|---|---|---|
| **Software company** (`software_company.yaml`) | Product spec, UX and DESIGN.md, architecture, code, tests, security review, legal and finance notes, launch plan | 31 |
| **Education company** (`education_company.yaml`) | Curriculum map, assessments, learning design, student-privacy review (FERPA, COPPA), school pilot plan, plus the app | 26 |
| **Health company** (`health_company.yaml`) | Clinical workflow and hazard log, HIPAA checklist, FHIR mapping, regulatory assessment, plus clinic operations: insurance verification, billing and coding, collections, records, procurement, medical waste | 39 |
| **ERP company** (`erp_company.yaml`) | Finance and supply-chain process maps, integrations, data migration, segregation of duties, go-live plan, plus the app | 28 |
| **Telecom company** (`telecom_company.yaml`) | Network design and NOC runbook, billing engine, SIM-swap and fraud controls, regulatory checklist, plus the app | 29 |
| **Communication company** (`communication_company.yaml`) | Mail ingestion and parsing, classification and routing, SPF/DKIM/DMARC deliverability, phishing review, plus the app | 28 |
| Marketing agency (`agency.yaml`) | Strategy → research → copy → edit, as a simple pipeline | 4 |
| Research crew (`agents.yaml`) | A researched write-up on any topic | 2 |
| AgentFlow Studio (`agentflow-studio_team.yaml`) | A super team designed for an LLM-agent platform like LangChain / LangGraph / LangSmith | 27 |

Pick one from the **company switcher** at the top of the app. A company model is a single YAML file, so you can
build your own (see [Build your own team](#build-your-own-team)). ⭐ Star the repo and click **Watch → Custom →
Releases** to hear when a new one ships.

## How it fits together

```mermaid
%%{init: {"themeVariables": {"edgeLabelBackground": "#ffffff", "lineColor": "#8a94a6", "clusterBkg": "#f7f3ff", "titleColor": "#26165c"}}}%%
flowchart TB
    you(["🧑 You: idea + approval"]) --> ui["Browser UI<br/>Overview · Organization · Agents · Projects · Workflows · Tasks · Activity<br/>Memory · Files · Summary · Runs · Finance · Settings"]
    ui --> runner["Runner"]
    runner <--> db[("SQLite checkpoints<br/>events · memory · task outputs")]
    runner --> ceo
    subgraph company["The company"]
        ceo["CEAO"] -->|delegate / delegate_parallel| heads["Department heads"]
        heads -->|delegate| specs["Specialists"]
        heads -->|request_hire, any manager| hr["HR Recruiter<br/>97 profiles"]
        hr -->|new specialist joins the team| specs
    end
    specs -->|write_file · run_command| ws[("Project folder<br/>bubblewrap sandbox")]
    specs <-->|read_talent| skills[["367 skills"]]
    specs <-->|tools| mcp[["MCP servers<br/>Context7 · Fetch · Playwright · DevTools"]]
    mcp -.-|run inside| ws
    ceo -->|result| qa["QA runs every check"]
    qa -->|failures, up to 2 fix rounds| ceo
    qa -->|result + QA verdict| approve{"Your approval"}
    approve -->|request changes| ceo
    approve -->|approve| done(["✅ Done"])
    company -.->|"every agent's model call"| router{"Smart router"}
    router --> claude["Claude"]
    router --> gw["LiteLLM gateway<br/>NVIDIA · OpenAI · any provider"]

    classDef you fill:#ffe8a3,stroke:#c99a06,color:#3a2c00
    classDef ui fill:#e3ecff,stroke:#5b7fd6,color:#14264f
    classDef agent fill:#ece4ff,stroke:#7b5cd6,color:#26165c
    classDef qa fill:#d9f7e6,stroke:#2f9e62,color:#0d3b22
    classDef store fill:#e9eef3,stroke:#7a8794,color:#1d2630
    classDef kit fill:#ffe3ec,stroke:#d65b86,color:#4f1428
    classDef model fill:#dff6fb,stroke:#2aa3bf,color:#0b3843
    class you,approve,done you
    class ui,runner ui
    class ceo,heads,specs,hr agent
    class qa qa
    class db,ws store
    class skills,mcp kit
    class router,claude,gw model
    style company fill:#f7f3ff,stroke:#9d86e6,color:#26165c
    linkStyle default stroke:#8a94a6,stroke-width:1.6px,color:#1d2630
```

**A run, step by step.** How work is handed down, how HR hires a specialist mid-run, and how agents use skills and MCP servers before QA checks the result:

```mermaid
%%{init: {"theme": "base", "themeVariables": {"actorBkg": "#ece4ff", "actorBorder": "#7b5cd6", "actorTextColor": "#26165c", "actorLineColor": "#8a94a6", "signalColor": "#5c6670", "signalTextColor": "#1d2630", "labelBoxBkgColor": "#ffffff", "labelBoxBorderColor": "#8a94a6", "labelTextColor": "#1d2630", "loopTextColor": "#1d2630", "noteBkgColor": "#ffffff", "noteTextColor": "#1d2630", "noteBorderColor": "#8a94a6"}}}%%
sequenceDiagram
    autonumber
    participant You
    participant CEAO
    participant CTAO
    participant HR as HR Recruiter
    participant Dev as Backend Dev ×2
    participant Hire as New hire
    participant Kit as Skills and MCP
    participant QA
    rect rgb(236, 228, 255)
    Note over You,QA: Delegation
    You->>CEAO: idea (and attached brief)
    CEAO->>CTAO: build v1 (delegate_parallel to heads)
    CTAO->>Dev: API and tests at once: Backend Dev and its copy
    end
    rect rgb(255, 227, 236)
    Note over You,QA: Hiring, when nobody on the team fits
    CTAO->>HR: request_hire: accessibility audit
    HR->>Kit: find_talent / read_talent (97 profiles, 367 skills)
    HR-->>Hire: designs the role, with skills and MCP servers to match
    Hire-->>CTAO: joins the CTAO's team for the rest of the run
    CTAO->>Hire: audit the frontend (WCAG 2.2 AA)
    end
    rect rgb(223, 246, 251)
    Note over You,QA: Work, with skills and MCP servers
    Dev->>Kit: read_talent: test-driven-development, fastapi-patterns
    Dev->>Kit: Context7: current FastAPI docs
    Dev->>Dev: write_file, run_command (tests in the sandbox)
    Hire->>Kit: read_talent: accessibility-audit
    Hire->>Kit: Playwright: open the app, check the screens
    Dev-->>CTAO: done, with real test output
    Hire-->>CTAO: 2 contrast issues fixed
    CTAO-->>CEAO: v1 built and checked
    end
    rect rgb(217, 247, 230)
    Note over You,QA: QA check before you see it
    CEAO->>QA: the round's result
    QA->>Kit: run every check in qa/checks.md, Playwright, Lighthouse
    QA-->>CEAO: failures go back, up to 2 fix rounds
    end
    rect rgb(255, 240, 196)
    QA->>You: result + QA verdict: approve or request changes
    end
    Note over You,QA: The Workflow tab records each hire, skill opened and MCP call, live while it runs
```

## QA before approval: checked, not just claimed

Agents are good at saying work is done. Agentic C-Suite makes them prove it.

- **Developers check their own work.** Everyone who builds things has `run_command`: tests, builds, linters and
  type checks run for real, in a sandbox, and the real output goes in the report.
- **QA runs once per round, right before you see the result.** It runs every check the project has (backend
  tests, frontend builds, `cargo test`, whatever exists) and keeps them in `qa/checks.md`. That list only grows,
  so a fix from round two that breaks in round five shows up as a regression.
- **Failures go back to their owners**, then QA checks again (up to `qa_fix_rounds`, default 2). Whatever
  happens, the result reaches you with QA's verdict: passed, or still failing with the details.
- **The sandbox** ([bubblewrap](https://github.com/containers/bubblewrap)): only the project folder is writable,
  your home folder (keys, `~/.ssh`) is hidden, there's no network by default, and each command stops after 5
  minutes (15 at most). Set `AGENTIC_OS_COMMAND_NETWORK=1` to let commands install packages.
- **Stronger isolation: gVisor.** bwrap uses Linux namespaces, so commands still talk to your kernel. On a shared
  server, set `AGENTIC_OS_SANDBOX=gvisor` to run every command and local MCP server in
  [gVisor](https://gvisor.dev) instead. The layout is the same (the system read-only, home and `/run` hidden, only the
  project folder writable, offline unless allowed), but each command also gets gVisor's own user-space kernel, so it
  never makes system calls to the host kernel directly. It runs rootless, with no sudo and no Docker; it needs
  `runsc` on your PATH ([install it](https://gvisor.dev/docs/user_guide/install/)). Expect commands to start a
  little slower.

Set `qa: false` in a team YAML to turn the QA step off, or `qa: <role>` to make another role do it.

## 367 skills, all in the box

Skills are step-by-step methods with checklists, and often scripts and data. They live in
[`agentic_os/skills/`](agentic_os/skills), one folder each:

| Area | Skills include |
|---|---|
| Engineering practice | systematic debugging, test-driven development, verification before completion, writing and reviewing plans, code review (giving and receiving), minimal code, specs, incremental delivery, change impact, scope-creep checks on a diff, why code exists from git history, dependency manifest checks, hand-off briefs |
| Stacks | FastAPI, Python, React, TypeScript, Rust, Postgres and migrations, Docker, deployment, CI/CD, E2E testing, Vite, Next.js |
| Quality and security | API contract testing, security audit and hardening, performance, observability, accessibility audit |
| Interface craft | Jakub Krehel's better-UI set (layout, typography, colour, motion, accessibility, interface review), Emil Kowalski's design engineering and animation skills, Apple-style design, Google Stitch design-to-code and shadcn/ui |
| Mobile | Expo (UI, router, design system, upgrades, app stores, updates), React Native (best practices, testing, upgrades, brownfield), SwiftUI, iOS simulator |
| Platforms and data | Supabase and Postgres best practices, Neon, ClickHouse, Sanity, Cloudflare (Wrangler, Workers, Durable Objects, web performance), deploys to Vercel, Netlify, Render and Cloudflare, Azure (deploy, diagnostics, compliance, cost), .NET and C# |
| Delivery workflow | brainstorming, executing plans, parallel and subagent-driven work, git worktrees, finishing a branch, finding bugs, code review, fixing CI, addressing PR comments, PR writing, Playwright browser testing |
| Writing and comms | humanizer, better writing, Resend email (React Email, deliverability), Notion knowledge capture, Linear, Jupyter, Hugging Face CLI and datasets |
| Design | DESIGN.md design systems (134 to start from), art direction, searchable UI/UX data (styles, palettes, fonts), design polish, diagrams, themes |
| Documents | Word, Excel, PowerPoint, PDF, interface copywriting, ADRs |
| Media | animated films drawn in code, Remotion launch films, music made in code |
| Marketing and sales | 48 skills: CRO, copywriting, SEO and AI search, pricing, launch, email, cold outreach, PR, referrals, sales enablement and more |
| Industry | HIPAA, PHI and patient-record patterns, clinical reports and decision support, DICOM images, inventory, production scheduling and logistics, telecom billing, investor materials |
| AI engineering | fine-tuning (PEFT, Unsloth, TRL, Axolotl, LLaMA-Factory), serving (vLLM, SGLang, llama.cpp) and quantization, RAG (LangChain, LlamaIndex, Chroma, FAISS, Pinecone, Qdrant, DSPy, Instructor), evals and tracing (lm-eval harness, LangSmith, Phoenix), guardrails (Llama Guard, NeMo Guardrails, Prompt Guard), multi-agent systems, speech and vision (Whisper, CLIP, Segment Anything, Stable Diffusion), GPU training at scale |
| Data and ML | exploratory analysis, statistics and power, experiment design, scikit-learn, SHAP, statsmodels, PyMC, forecasting (TimesFM), Dask and Vaex, NetworkX, GeoPandas, simulation and optimisation, experiment tracking |
| Research and writing | literature reviews, citations, peer review, scientific writing, slides and figures, grant proposals, hypotheses, ISO readiness, Mermaid diagrams |

**Every role gets the skills its job needs.** In the team YAML, `skills: [test-driven-development,
systematic-debugging]` puts a short list in the role's instructions and gives it `read_talent`. Every task starts with
the agent opening the one or two skills that fit it, so long guides stay out of every prompt but still get used. Each
skill an agent opens is recorded and shows in the **Workflow** tab. In the software company the UX Designer
writes the project's `DESIGN.md` and the Frontend Dev builds to its tokens. Developers debug from the root cause
and test first. The CTAO plans and reviews. Marketing can make animated launch videos.

**A skill's scripts run in place.** Inside `run_command` the skills folder is mounted read-only at `$SKILLS_DIR`,
so an agent can run, say, `python "$SKILLS_DIR/ui-ux-intelligence/scripts/search.py" "fintech dashboard"
--design-system` without copying anything.

**How an agent works a task.** Skills and MCP servers are part of every task, and each use is recorded:

```mermaid
%%{init: {"themeVariables": {"edgeLabelBackground": "#ffffff", "lineColor": "#8a94a6", "clusterBkg": "#f7f3ff", "titleColor": "#26165c"}}}%%
flowchart LR
    t(["📋 Task from a manager"]) --> sk["Open the skills that fit<br/>(read_talent)"]
    sk --> docs["Look up current docs<br/>(Context7)"]
    docs --> work["Write the code and files<br/>(write_file)"]
    work --> run["Run tests and builds<br/>(run_command, sandboxed)"]
    run -->|fails| work
    run --> ui["Check it in a real browser<br/>(Playwright)"]
    ui --> rep(["📤 Report with real output"])
    sk -.->|recorded| wf[["Workflow tab:<br/>used · in use now"]]
    docs -.->|recorded| wf
    ui -.->|recorded| wf

    classDef start fill:#ffe8a3,stroke:#c99a06,color:#3a2c00
    classDef skill fill:#ffe3ec,stroke:#d65b86,color:#4f1428
    classDef mcp fill:#dff6fb,stroke:#2aa3bf,color:#0b3843
    classDef work fill:#ece4ff,stroke:#7b5cd6,color:#26165c
    classDef check fill:#d9f7e6,stroke:#2f9e62,color:#0d3b22
    classDef tab fill:#f3f4f6,stroke:#9aa3ad,color:#2b3138
    class t,rep start
    class sk skill
    class docs,ui mcp
    class work work
    class run check
    class wf tab
    linkStyle default stroke:#8a94a6,stroke-width:1.6px,color:#1d2630
```

Some skills are adapted from open-source projects. Each keeps its licence file in its folder, and
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) lists every source.

## MCP servers: live docs, a real browser, the web

Agents can use [MCP](https://modelcontextprotocol.io) servers as tools, with every provider, NVIDIA included (the
app runs the servers and calls them itself). Each server starts once per project, inside the same sandbox as
`run_command` with the network on, so a browser server can't open your home folder or keys. Each role is told when to
reach for each of its servers: Context7 before writing code against a library, the browser before calling UI work
done, Fetch for anything on the web. Every call is recorded and shows in the **Workflow** tab, live while it runs.

| Server | What agents do with it | Used by (software company) |
|---|---|---|
| `context7` ([Upstash Context7](https://github.com/upstash/context7)) | Pull live, version-specific library docs instead of guessing APIs | CTAO, Backend, Frontend, DevOps |
| `fetch` ([MCP reference servers](https://github.com/modelcontextprotocol/servers)) | Read any web page as Markdown | CTAO, Backend, DevOps, research and marketing roles |
| `playwright` ([Microsoft Playwright MCP](https://github.com/microsoft/playwright-mcp)) | Use the app like a person would: open pages, click, type, fill forms | Frontend, UX, QA |
| `codegraph` ([CodeGraph](https://github.com/colbymchenry/codegraph)) | Ask how code works, what calls a function and what a change could break, in one call, instead of reading file after file. Indexes the project once into `.codegraph/` (kept out of git) and stays in step as agents edit; usage statistics off | CTAO, Backend, Frontend, QA |
| `obscura` ([Obscura](https://github.com/h4ckf0r0day/obscura)) | A fast, light headless browser: read pages as Markdown, links or text, click and fill forms. Installed for you (see below) | Business Analyst, Product Manager, CMO, Marketing Manager (and research roles HR hires) |
| `chrome-devtools` ([Chrome DevTools MCP](https://github.com/ChromeDevTools/chrome-devtools-mcp)) | Lighthouse audits, performance traces, console and network | QA |
| `git`, `sequential-thinking`, `time` ([MCP reference servers](https://github.com/modelcontextprotocol/servers)) | The project's history and diffs; step-by-step reasoning; time zones | git: Backend, QA, Tech Writer · sequential-thinking: CTAO |
| `markitdown` ([Microsoft MarkItDown](https://github.com/microsoft/markitdown)) | Read PDF, Word, Excel, PowerPoint and images as Markdown | Business Analyst, Tech Writer, Contracts Counsel |
| `repomix` ([Repomix](https://github.com/yamadashy/repomix)) | Pack the codebase into one file for review and hand-over | CTAO, Tech Writer |
| `github` (GitHub's official server) | Repositories, issues, pull requests, Actions; needs `GITHUB_TOKEN` | off by default |
| `serena` ([Serena](https://github.com/oraios/serena)) | Semantic code search and symbol-level edits | off by default |
| `brave-search`, `tavily`, `exa` ([Brave](https://github.com/brave/brave-search-mcp-server), [Tavily](https://github.com/tavily-ai/tavily-mcp), [Exa](https://github.com/exa-labs/exa-mcp-server)) | Web search for research; need `BRAVE_API_KEY`, `TAVILY_API_KEY`, `EXA_API_KEY` | off by default |
| `firecrawl`, `browserbase`, `apify` ([Firecrawl](https://github.com/firecrawl/firecrawl-mcp-server), [Browserbase](https://github.com/browserbase/mcp-server-browserbase), [Apify](https://github.com/apify/apify-mcp-server)) | Scrape and crawl sites, cloud browsers, ready-made scrapers; need their keys | off by default |
| `notion`, `mongodb`, `clickhouse` ([Notion](https://github.com/makenotion/notion-mcp-server), [MongoDB](https://github.com/mongodb-js/mongodb-mcp-server), [ClickHouse](https://github.com/ClickHouse/mcp-clickhouse)) | Notion pages and databases; MongoDB (read-only); ClickHouse queries | off by default |
| `elevenlabs`, `magic-ui` ([ElevenLabs](https://github.com/elevenlabs/elevenlabs-mcp), [21st.dev Magic](https://github.com/21st-dev/magic-mcp)) | Speech and transcription; UI components from a description | off by default |
| `microsoft-learn`, `cloudflare-docs`, `aws-docs` ([Microsoft Learn](https://github.com/MicrosoftDocs/mcp), [Cloudflare](https://github.com/cloudflare/mcp-server-cloudflare), [AWS Labs](https://github.com/awslabs/mcp)) | Official cloud documentation, no key needed | off by default |
| `huggingface`, `neon`, `sentry`, `qdrant` ([Hugging Face](https://github.com/huggingface/hf-mcp-server), [Neon](https://github.com/neondatabase/mcp-server-neon), [Sentry](https://github.com/getsentry/sentry-mcp), [Qdrant](https://github.com/qdrant/mcp-server-qdrant)) | Models and datasets; Postgres projects and SQL; production errors; vector memory. Each needs its key | off by default |

Every server above is its maker's own, with the command its README gives. **Settings → MCP servers** shows which keys
each server needs and whether they're set; open a server to enter, replace or remove its key (`POST /mcpkey`). Keys are
kept with the LLM keys in the local keys file (`~/.config/agentic-os/keys.env`, readable by you alone), never in the
database, and never sent back to the page. A remote server whose key isn't set is skipped with a note, and the run
carries on.

```yaml
mcp:                          # top level of a team YAML: the servers this team may use
  context7: true              # a built-in server, as is
  my-db:                      # any other server: a command (local, sandboxed) or url: (remote)
    command: npx -y @my/db-mcp --readonly
    env: [MY_DB_URL]          # passed in from your environment
    tools: [query, describe]  # keep the schema list short: every tool's schema goes with every request
roles:
  backend_dev:
    mcp: [context7, fetch]    # the servers this role uses
```

Servers download on first use (Node's `npx` or `uvx`) and need [bubblewrap](https://github.com/containers/bubblewrap).
Obscura is a standalone program, so `agentic-os ui` installs it before the app starts (or run `agentic-os setup`).
Each time, it fetches the latest release from [Obscura's GitHub](https://github.com/h4ckf0r0day/obscura/releases),
installs it if it's missing or older, checks the download against the SHA-256 GitHub publishes, and uses the plain
build, never the "stealth" ones. It goes in `~/.local/bin`, which the sandbox can read. Offline, the app starts
anyway and keeps what's installed. Set `AGENTIC_OS_NO_INSTALL=1` to skip it.
A server that can't start is reported in the run and skipped. Set `AGENTIC_OS_MCP=0` to turn them all off. Tools that
run arbitrary code or reach outside the project (such as Playwright's `browser_run_code_unsafe`) are left out. Find
more servers in [awesome-mcp-servers](https://github.com/punkpeye/awesome-mcp-servers),
[modelcontextprotocol/servers](https://github.com/modelcontextprotocol/servers) and
[best-of-mcp-servers](https://github.com/tolkonepiu/best-of-mcp-servers).

## Workflows: recipes a run follows

A workflow is a named recipe of steps, each naming the skills to open and the MCP servers to use. 23 come built in
(`agentic_os/workflows.py`):

| For | Workflows |
|---|---|
| Building software | `saas-mvp`, `api-service`, `mobile-app`, `ui-redesign`, `codebase-onboarding`, `security-review`, `compliance-audit` |
| AI products | `rag-assistant`, `multi-agent-system`, `fine-tune-model`, `llm-deployment`, `ai-safety-review` |
| Data and research | `data-pipeline`, `data-analysis-report`, `ab-test`, `demand-forecast`, `research-paper`, `grant-proposal`, `market-research-report` |
| Growth | `landing-page`, `launch-campaign`, `seo-content-engine`, `fundraising-pack` |
 Pick one under **Workflow** in Create AI
Workforce and its steps go with the brief, so the manager plans along them and every agent sees them; it's kept with
the run, so a resumed run follows it too. **Settings → Workflows** lists them and adds new ones (one line per step:
`what to do | skills | MCP servers`; names are checked against the catalog). They're stored in the database's
`catalog` table with everything else. API: `GET /catalog` returns `workflows`; `POST /run` takes `workflow`.

## HR hires the specialists you need

Department heads lead; their teams do the work. A head can save plans, decisions and summaries, but code and
everything else goes to a team member. When nobody on the team fits a piece of work, or a member keeps failing at
it, the head calls **request_hire**: the HR Recruiter designs a new specialist from **97 agent profiles** and the
skill catalog, and the new hire joins that head's team at once and stays for the rest of the run. Hires work like
team roles: the skills HR picks plus a baseline for their kind of role (verification and debugging for engineers,
test strategy for QA), and MCP servers matched to the role from those the team turned on.

Profiles include every specialist from the six companies (so the software company can borrow the health company's
Medical Billing & Coding Specialist) plus roles none of them have: Data Engineer, Mobile Developer, Site
Reliability Engineer, Cloud Architect, Accessibility Specialist, SEO Specialist, Growth Marketer, Prompt Engineer,
UI Designer and more. A run hires at most 8 people (`max_hires:`); `hiring: false` turns hiring off.

## Smart model switching

A small, cheap router model reads each task and answers `simple`, `standard` or `complex` with a one-line reason.
The task goes to that tier's model of the provider you picked, so you pay top-model prices only where it matters.

```mermaid
%%{init: {"themeVariables": {"edgeLabelBackground": "#ffffff", "lineColor": "#8a94a6", "clusterBkg": "#f7f3ff", "titleColor": "#26165c"}}}%%
flowchart LR
    task["Task"] --> r{"Router model<br/>rates it"}
    r -->|simple| s["Cheap model"]
    r -->|standard| m["Mid model"]
    r -->|complex| c["Top model"]
    s -->|empty, cut off or refused| m
    m -->|empty, cut off or refused| c
    down["Provider refuses a model<br/>(down, degraded, removed)"] -.->|skip it 10 min:<br/>nearest tier, lower first| r
    floor["Managers never below mid;<br/>min_tier sets a role's floor"] -.- r

    classDef cheap fill:#d9f7e6,stroke:#2f9e62,color:#0d3b22
    classDef mid fill:#fff1c9,stroke:#c99a06,color:#3a2c00
    classDef top fill:#ffe0e0,stroke:#d65b5b,color:#4f1414
    classDef router fill:#e3ecff,stroke:#5b7fd6,color:#14264f
    classDef note fill:#f3f4f6,stroke:#9aa3ad,color:#2b3138,stroke-dasharray: 4 3
    class s cheap
    class m mid
    class c top
    class task,r router
    class down,floor note
    linkStyle default stroke:#8a94a6,stroke-width:1.6px,color:#1d2630
```

| Tier | NVIDIA (default) | Claude | OpenAI |
|---|---|---|---|
| simple | Nemotron 3.5 Lightning 30B | Haiku 5.5 | GPT-5 nano |
| standard | Nemotron 3.5 Super 120B | Sonnet 5.5 | GPT-5 mini |
| complex | Nemotron 3 Ultra 550B | Opus 5.5 | GPT-5 |

- **Stays in one provider.** Pick NVIDIA and every tier is an NVIDIA model.
- **Managers think harder.** Anyone who manages a team never drops below `standard`; give any role a floor with
  `min_tier: complex`.
- **Self-correcting.** An empty, cut-off or refused reply is retried one tier up. A model the provider refuses
  (down, degraded, removed) is skipped for 10 minutes and the task moves to the nearest other tier.
- **Visible.** Each agent's card shows the model it's on and why.
- **Other modes.** `mixed` (heads on the top model, specialists on the mid one), one model for everyone, or
  `llm: <model id>` on a single role. Change the models per tier in `providers.yaml`.

## You approve, you steer

```mermaid
%%{init: {"theme": "base", "themeVariables": {"actorBkg": "#e3ecff", "actorBorder": "#5b7fd6", "actorTextColor": "#14264f", "actorLineColor": "#8a94a6", "signalColor": "#5c6670", "signalTextColor": "#1d2630", "labelBoxBkgColor": "#ffffff", "labelBoxBorderColor": "#8a94a6", "labelTextColor": "#1d2630", "loopTextColor": "#1d2630", "noteBkgColor": "#fff7d6", "noteTextColor": "#3a2c00", "noteBorderColor": "#c99a06"}}}%%
sequenceDiagram
    participant You
    participant CEAO
    participant Team
    participant QA
    rect rgb(236, 228, 255)
    CEAO->>Team: delegate work (in parallel)
    Team-->>CEAO: reports, files, real test output
    end
    rect rgb(217, 247, 230)
    CEAO->>QA: the round's result
    loop up to 2 fix rounds, while checks fail
        QA-->>CEAO: failures to fix
        CEAO->>Team: hand each failure to its owner
        Team-->>CEAO: fixed
    end
    end
    rect rgb(255, 240, 196)
    QA->>You: result + QA verdict (run pauses, checkpointed)
    alt Request changes
        You->>CEAO: "Add email invites, make pricing cheaper"
        Note over CEAO,QA: the change round runs the same way, QA included
    else Approve
        You->>CEAO: Approve
    end
    end
```

- **Request changes** as many rounds as you like. The CEAO splits the changes by owner and hands each one to the
  team that does the work, hiring through HR when a change needs new skills.
  The approval bar closes as soon as the server takes your decision, even on a page left open for hours.
- **Change requests after you approve.** Once a result is approved, the bar stays as **Approved and delivered** with
  **Request changes** (also on the Overview's Current work panel). Your request reopens that run as a new round: the
  team picks up from the delivered result with its memory and files, nothing starts over, and the new result comes
  back to you for approval. Only one run works at a time, so stop any other run first.
- **Attach files to a change request.** Both change requests (in an approval round, and after you approve) take files:
  press **Attach files**, drop them on the box or paste a screenshot. Word, PDF, Markdown, text, Excel, PowerPoint,
  pictures, or a zip of any of these; up to 20 MB a file and 40 MB in all. A file can stand in for the text. The files
  are saved in the project's `brief/changes-<time>/` folder and read like the idea's files, so what they say (and a
  written description of each picture) goes to the CEAO with your request. API: `POST /approve` and `POST /reopen`
  take `files` as `[{name, data: base64}]`.
- **Waiting isn't working.** A run waiting for your approval doesn't block a new one: start another run (from the main
  page or the Super team page) and the waiting run steps aside with its result saved. It keeps waiting for you: approve
  it and the saved result is delivered at once, or request changes and it picks up from its checkpoint as soon as
  nothing else is working. A server restart leaves a waiting run waiting too; only a run that was working is marked
  interrupted.
- **Safe to walk away.** A result waiting for approval survives restarts; **Resume** brings it back.
- **See what's at work.** The **Workflow** tab shows how the work flows (CEAO → heads → specialists → QA → you) with
  the current stage lit, and every agent, skill and MCP server: what's assigned, what's been used this run, and what's
  in use right now. It says plainly when something isn't known, for example when a run started before use was recorded.
- **Each run keeps its team.** A run uses the copy of the team file it started with, also after **Resume**, so editing
  the team changes new runs, not ones already under way. The Workflow tab shows the open run's own copy.
- **Edit the team.** **Edit team YAML** in the sidebar opens every role's goal, instructions, skills, who manages
  whom and models. Save, and the next run uses it.
- **Edit the output.** The **Files** tab lets you read, edit and download every file, or the whole project as a zip.
- **Stop any time.** **Stop** halts after the current model call; nothing is lost.

Legal and finance outputs are drafts for a licensed professional to review.

## Build your own team

A team is one YAML file. The essentials, from `examples/software_company.yaml`:

```yaml
process: hierarchical
manager: ceo                    # the top role
workspace: output/{project}     # everyone gets file tools in this folder; builders get run_command
model: auto                     # smart model switching (auto:claude, mixed, or a model id)

roles:
  cto:
    name: CTAO
    department: Engineering
    manages: [backend_dev, frontend_dev, qa_engineer]
    skills: [writing-plans, plan-review, codebase-design]
    min_tier: complex
    instructions: |
      Read product/ files, save docs/architecture.md, then hand off to your team...
  backend_dev:
    name: Backend Dev
    department: Engineering
    skills: [test-driven-development, systematic-debugging, fastapi-patterns]
    instructions: |
      Write the backend exactly to the API spec...
```

- `manages:` gives a role a team it can delegate to (`delegate`, `delegate_parallel`), at any depth.
- `department:` groups roles. In the UI you can run some departments only, or **lite** mode, where heads do their
  specialists' work.
- `mcp:` turns on MCP servers and a role's `mcp: [...]` picks the ones it uses (see above).
- `qa:`, `qa_fix_rounds:`, `max_hires:`, `hiring:`, `commands:` tune QA, hiring and the sandbox.
- Add your own agent profiles and skills: one Markdown file each in `agentic_os/agents/` or
  `agentic_os/skills/<name>/SKILL.md`, with `name` and `description` at the top. HR searches them first.
- Tools are plain Python functions with type hints and a docstring, in a `tools.py` beside the YAML.

## Use it as a library

```python
from agentic_os import Agent, from_yaml
Agent(instructions="You are a helpful assistant", tools=["web_search"]).start("Latest on fusion power?")
team = from_yaml("examples/software_company.yaml", topic="A shared to-do list for small teams")
print(team.start())
```

```bash
agentic-os examples/agents.yaml --topic "AI agents in healthcare"
agentic-os "Explain RAG in 3 bullets" --web
agentic-os ui examples/software_company.yaml   # web UI on http://127.0.0.1:8000
```

- `Agent`: role, goal, backstory, instructions, tools, memory (its last 10 tasks)
- `Task`: description, expected output, context from other tasks
- `Agents`: `sequential` or `hierarchical`; tasks whose inputs are ready run in parallel (up to 4 at once)

## Providers and keys

- **Settings tab.** Paste each provider's key and save. Keys stay on this computer in
  `~/.config/agentic-os/keys.env` (chmod 600) and are never shown again. Without a Claude key, Claude uses your
  `ant auth login`.
- **Several keys per provider.** Add up to 10 keys and name them. By default calls are shared across all of them;
  turn off **Share calls across all saved keys** to use them in the order you set instead. Either way, when one hits
  its rate limit or runs out of credit, the others take over. Settings shows each key's requests this minute and
  tokens used.
- **Calls paced to the limit.** With a provider's `rpm` set (NVIDIA: 40 a minute per key), the app sends up to 90% of
  rpm × keys a minute (72 with two NVIDIA keys) and runs rpm × keys ÷ 5 calls at once (16 with two keys, at most 24),
  so the keys' minute is used without running into the limit. Settings shows the current numbers. Set
  `AGENTIC_OS_MAX_CALLS` to fix the calls at once yourself; `AGENTIC_OS_MAX_PARALLEL` (default 16) caps the tasks one
  manager hands out at once.
- **Wide, precise hand-offs.** A manager sends every ready piece in one call (up to 32, `AGENTIC_OS_MAX_PIECES`);
  16 run at once and the rest start as those finish. Extra pieces for one member go to helper copies of them
  ("Frontend Dev #2", "#3"), each told to change only its own piece's files and check its work against the piece's
  acceptance criteria; the manager checks every result. Commands (builds, tests, installs) share
  `AGENTIC_OS_MAX_COMMANDS` slots (default half the CPU cores) so wide work doesn't overload the machine.
- **Model gateway.** Claude goes straight to Anthropic. Other providers go through LiteLLM, which the app starts on a
  free localhost port from `providers.yaml`. To add a provider, add an entry with its key name and three models. To
  run your own gateway instead, set `AGENTIC_OS_GATEWAY_URL` and `AGENTIC_OS_GATEWAY_TOKEN`.
- **Local only.** The UI accepts requests only from pages on this computer. To reach it remotely, put an
  authenticating proxy in front of it.

Run the tests with `python3 test_agentic_os.py` (offline, no API calls).

## Contribute

Contributions of every size are welcome: a company model, a skill, a provider, a bug fix, better docs.
See [CONTRIBUTING.md](CONTRIBUTING.md) to get started.

- 💡 [Submit an idea](https://github.com/chithudas/agentic-c-suite/issues/new?template=idea.yml)
- 💬 [Send feedback](https://github.com/chithudas/agentic-c-suite/issues/new?template=feedback.yml)

### Contributors

Everyone who helps is listed here. Thank you!

<a href="https://github.com/chithudas/agentic-c-suite/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=chithudas/agentic-c-suite" alt="Contributors">
</a>

## Help it grow

Agentic C-Suite is a one-person open-source project, and it grows by word of mouth. If it saved you time or sparked
an idea:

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

Agentic C-Suite is **dual-licensed**:

- **Open source, under the [GNU AGPL-3.0](LICENSE).** Use it, study it, change it and share it, for any purpose,
  commercial included. If you give a changed version to others, or let people use it over a network (for example
  as a hosted service), give them its complete source under the AGPL too. Keep the [LICENSE](LICENSE) and
  [NOTICE](NOTICE) files with any copy.
- **Commercial licence**, for businesses that want to ship it or run a changed version without publishing their
  source: see [COMMERCIAL.md](COMMERCIAL.md).

Contributions are accepted under a short [Contributor License Agreement](CLA.md): you keep your copyright, and the
project may use your work under both licences.

Earlier copies keep the licence they came with: MIT up to commit d3abc13, Apache-2.0 up to commit e7b7ba8.

When you reuse parts of it:

- **The app's own code and skills** (`agentic_os/`, including the skills written for it, the team YAMLs in
  `examples/`, the tests): AGPL-3.0, or a commercial licence, as above.
- **Bundled skills from other projects** keep their own licences, all of them free to reuse: MIT, Apache-2.0 or
  CC BY 4.0. Each folder has its `LICENSE` file (and a `NOTICE` for Apache ones, saying what was changed): keep
  them with any skill you copy. [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) lists every source.
- **Programs the app installs or starts** (Obscura, CodeGraph, gVisor, and the MCP servers run with `npx` or
  `uvx`) aren't part of this repository: each comes from its maker under its own licence, listed in the notices.
