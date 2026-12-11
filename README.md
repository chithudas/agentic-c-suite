<div align="center">

# agentic-os

**Run a whole AI company from one idea.**
A CEO agent plans the work, department heads hand it to specialists, everyone works in parallel,
and you approve the final result, on NVIDIA, Claude, OpenAI or any model you plug in.

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Providers](https://img.shields.io/badge/models-NVIDIA%20%7C%20Claude%20%7C%20OpenAI-76b900)

![agentic-os demo: a CEO agent delegating to Product and Marketing teams in the live org chart](docs/demo.gif)

</div>

## Why agentic-os

- **A real org chart, not a chain.** CEO → 9 department heads → 20 specialists (engineering, legal, finance,
  security, sales, marketing, HR…). Managers delegate, review, send work back and decide.
- **Parallel by default.** Independent work goes out at once; a per-provider request cap keeps you under rate limits.
- **Smart model switching.** A small model rates every task and sends it to the provider's cheap, mid or top
  model, escalating on failure. NVIDIA Nemotron, Claude Haiku/Sonnet/Opus, OpenAI GPT, or your own.
- **You stay in charge.** Only the final result needs your approval; send it back with changes as often as you like.
- **Never lose work.** Every step, every agent's memory and every file is checkpointed to SQLite. Stop, close the
  laptop, come back, press **Resume**.
- **Projects.** Many projects side by side, each with its own folder, runs, task progress and files you can
  read, edit and download.
- **Tiny and hackable.** Plain Python and one HTML page. Teams are YAML; tools are plain functions.

## Quick start

```bash
git clone https://github.com/chithudas/agentic-os && cd agentic-os
pip install -e ".[gateway]"
agentic-os ui examples/software_company.yaml     # opens http://127.0.0.1:8000
```

Open **Settings**, paste a free [NVIDIA API key](https://build.nvidia.com/settings/api-keys) (or a Claude /
OpenAI key), type your idea, press **Run**.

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
agentic-os ui examples/software_company.yaml   # 30-role company: CEO -> 9 heads -> 20 specialists
```

### Company teams (`examples/software_company.yaml`)

- `manager: ceo` names the top role; `manages: [...]` gives a role a team it can delegate to (any depth).
- `workspace: output/{project}` gives every role `write_file` / `read_file` / `list_files`, confined to that folder.
- `department:` groups roles. In the UI (or `from_yaml(..., only_departments=[...], lite=True,
  specialist_model="claude-sonnet-5-5")`) you can run some departments only, drop specialists (lite), or put
  specialists on a cheaper model.
- `model: auto` routes each task: a quick Haiku 5.5 call rates it simple / standard / complex, which runs on
  Haiku 5.5 (low effort) / Sonnet 5.5 (medium) / Opus 5.5 (high). Managers never go below standard; `min_tier:` raises
  a role's floor; a refused, cut-off or empty reply retries one tier up; if the router fails, Opus is used.
  Other values: `mixed` (Opus heads, Sonnet specialists) or a model id. A role's `llm:` always wins.
- The final result waits for your approval (UI, or `--approve` on the CLI); you can send it back with changes.
- UI runs are checkpointed to `agentic-os.db` (SQLite, next to the YAML): every event, each agent's memory, task
  outputs and a result waiting for approval. The **Runs** tab lists past runs; **Stop** halts a run after the
  current Claude call returns; **Resume** continues a stopped, failed or interrupted run (a server restart marks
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

**API keys: Settings tab.** Paste each provider's key and save; keys are stored only on this computer in
`~/.config/agentic-os/keys.env` (chmod 600, override with `AGENTIC_OS_KEYS`) and never shown again. The
Claude key is optional: without it Claude uses your `ant auth login`. Saving restarts the model gateway.

**Model gateway.** Claude goes straight to Anthropic. Other providers go through LiteLLM, which
`agentic-os ui` starts on a free localhost port with a config generated from `providers.yaml` (beside the
team YAML; see `examples/providers.yaml`). Install it once: `pip install 'litellm[proxy]'`. To add a
provider, add an entry with its key name, LiteLLM model naming and three models. Running your own gateway
instead: set `AGENTIC_OS_GATEWAY_URL` and `AGENTIC_OS_GATEWAY_TOKEN`, and keys stay yours to manage.

Claude-only extras (`web_search` / `web_fetch`, effort, refusal fallback) are left out on other providers.
The UI only accepts requests from pages on this computer.

Tools are plain Python functions with type hints and a docstring (`Args:` section). See [examples/](examples/).

Defaults: model `claude-opus-5-5`, server-side refusal fallback enabled (`fallbacks="default"`).

Check: `python3 test_agentic_os.py` (offline, no API calls).

## Author

Created by [**chithudas**](https://github.com/chithudas). If agentic-os is useful to you, a ⭐ on GitHub helps
others find it. Issues and pull requests are welcome.

## License

[MIT](LICENSE)
