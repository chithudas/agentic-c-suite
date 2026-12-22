# Platinum redesign: audit and plan

Branch `ui/platinum-redesign`. The goal is to turn the run page into an AI workforce command center without losing what works today. Each step is one small commit on this branch. `main` and the live service stay untouched until the branch is reviewed.

## What the app is today (audit)

| Piece | Where | Notes |
|---|---|---|
| Stack | Python `ThreadingHTTPServer` (`agentic_os/ui.py`), with one self-contained page each for `ui.html` and `super.html` | No framework, no build step and no npm. Each page is plain HTML, CSS and JS, read from disk on every request. The redesign keeps this. |
| Routes | `/` the run page, `/super` the Super team page, plus the JSON endpoints `/runs`, `/projects`, `/setup`, `/team`, `/supers`, `/files`, `/file`, `/zip`, `/settings`, `/mcp`, `/design`, `/run`, `/resume`, `/stop`, `/approve`, `/save` | No route or API contract changes are planned. |
| Live data | `/stream?run=` NDJSON: the saved history, then `caught_up`, then live events, with `ping` every 15 s | Event types: start, done, model, tokens, file, hired, skill, mcp, approval, decision, final, status, error, stopped, interrupted, resumed |
| Organisation | The page config's `org` (top plus nodes) is built from the team YAML; `departments` and `team` too | It is the real hierarchy: CEAO, then department heads, then specialists. Hired agents arrive as `hired` events. |
| Storage | SQLite `agentic-os.db`, with the tables runs, events, memory, task_outputs and projects | No migrations are planned. |
| Auth | The service listens on localhost only. Remote access goes through a basic-auth proxy and a Cloudflare tunnel. | There are no users, roles or permissions inside the app, so there is nothing to gate in the UI beyond what the server already refuses. |
| Tests | `python test_agentic_os.py` | It covers the server, the stream and the page markers. There is no linter or typechecker. |

## Real data available for each proposed workspace

| Workspace | Real source | Plan |
|---|---|---|
| Overview | Counts from the stream (working, queued, done, hand-offs, tokens, files and time), `awaiting` approval, `/runs`, `/projects` and the org size | Build it from these. Add no trend percentages, because there is no history of them. |
| Organisation | `org` config plus events | Keep the current chart and add pan, zoom, fit, search, filters and an agent drawer |
| Agents | `org` nodes and per-agent tasks, tokens, models, skills and MCP calls from the stream | Drawer tabs: Overview, Tasks, Activity, Tools and Model. Memory gets its own read-only endpoint (an addition) or is left out. |
| Projects, Tasks, Workflow, Activity, Files, Summary, Runs and Settings | They exist today | Restyle them only |
| Traces | `model`, `tokens` and `mcp` events (model, tier and tokens; MCP start and end) | Show them per agent in the drawer. There is no latency data beyond the MCP start and end times. |
| Approvals | `approval` and `decision` events | Add a history of rounds and keep the approval bar |
| Finance | Tokens for each agent and each run | Show tokens only, because there are no prices or budgets |
| Evaluations, users, roles, budgets, notifications service | **None** | Leave them out. They would be dead links or fake data. |

## Steps

1. **Design tokens and navigation shell**: navy surfaces, a blue primary, violet for orchestration, and a collapsible left navigation that replaces the tab row. Every view and id is unchanged.
2. **Overview** (done): an animated hero and boot loader, KPI cards that count up, a mini org tree, an activity chart, a department donut, recent events, quick actions, header search, the notification bell, toasts, and a celebration when you approve a result.
3. **Org canvas** (done): the platinum hierarchy (owner, CEAO, department columns with + more), Hierarchy, Department, Workload and Performance views, zoom, fit, full screen, drag to pan, a loading screen and hover cards with skills, MCP, running time and LLM.
4. **Agent drawer** (done): click an agent to see its overview (success ring, current task), tasks, activity, tools and model, from the stream.
5. **Agent Operations Center** (done): nine real metrics, a sortable, filterable, paged table with column choice, row selection and CSV/JSON export, run-level pause/resume, the Create AI Workforce panel, and Memory, Traces, Performance and History in the agent panel. API addition: `GET /memory?run=&agent=` (read-only, one agent's saved conversation, trimmed).
6. **Workflow Command Center** (done): stage timeline, ten cards, an execution map from the real structure with live comets, Run intelligence, delegation table, QA verdicts and approval history, run actions. Model costs show as not reported (no prices in the data).
7. **Motion pass** (done across every page): entrances, count-ups, pulses only while running, comets, drawer slides; reduced motion switches it off.
8. **Remaining pages and Finance** (done): page headers everywhere, the Runs prompt view (editable, Run again), Token Finance, and `AGENTIC_OS_READONLY` for previews.
14. **Projects, Runs, Summary, Settings** (done): portfolio with health and risk, execution and recovery center with run comparison, executive dashboard with computed insights, nine-section administration with live health, and a Ctrl+K command palette. Read-only API additions: `GET /runstats`, `GET /insights`, `GET /health`. Not built, because nothing backs them: budgets, milestones, archiving or duplicating projects, user roles, resuming from an earlier checkpoint, and costs.
13. **Memory & Handover** (done): agent memory with search (`GET /memories`), handovers by round, iteration history, and a Markdown handover document.
12. **File System** (done): dashboard, folder tree, grid/table, search, type filters, uploads with progress/cancel/retry/duplicates, preview panel (text, Markdown, CSV, JSON, images, PDF), details and save history from events, folder/rename/copy/move/trash/restore, ZIP of a selection. API additions: `mtime` in `/files`, `GET /trash`, `GET /raw` (images sandboxed, PDFs), `POST /upload`, `POST /fs`, `paths` on `/zip`; all held to the project folder and refused in read-only mode.
11. **Activity & Observability Center** (done): eight cards, trend and success ring, Live feed, Delegation, Executions, Model usage, Deliverables and Errors; stream reconnect from the last event, de-duplication by sequence number, a stale indicator, and runs no longer cross-feed when you switch.
10. **Task Command Center** (done): seven status cards, pills, filters, Table, Kanban (cards glide between columns), Timeline and Insights views, the task panel, New Task along real paths, live new-task toasts.
9. **Responsive and accessibility audit** (done): every page at 1440, 1024 and 390 px, checked for errors, sideways overflow and controls without a name; the tablet header overflow and phone card overflow fixed.
7. **Approvals history and token finance view**.
8. **Responsive and accessibility check** with Playwright screenshots at desktop, tablet and phone sizes, and the tests.

The illustrative figures in the design PDF (48 agents, +12 %, and so on) are never shown. Every number on screen comes from the server.
