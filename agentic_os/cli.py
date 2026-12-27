import argparse
import sys


from . import Agent, friendly_error, from_yaml


def main():
    p = argparse.ArgumentParser(prog="agentic-os", description="Run a single agent or an agents.yaml team.")
    p.add_argument("target", help="path to agents.yaml, a prompt for a single agent, `ui`, `design`, or `setup` (install the browser tools)")
    p.add_argument("yaml", nargs="?", default="agents.yaml",
                   help="with `ui`: the YAML file to open; with `design`: the idea to design a team for")
    p.add_argument("--topic", help="value for {topic} in the YAML")
    p.add_argument("--web", action="store_true", help="give the single agent web search")
    p.add_argument("--port", type=int, default=8000, help="with `ui`: port to serve on")
    p.add_argument("--approve", action="store_true", help="ask you to approve the final result (or request changes)")
    p.add_argument("--folder", default="examples", help="with `design`: where to save the team (beside providers.yaml)")
    p.add_argument("--run", action="store_true", help="with `design`: run the project with the new team right away")
    p.add_argument("--attach", action="append", default=[], metavar="FILE",
                   help="with `design`: a requirements document (PDF, Word, text, picture...); repeat for more")
    a = p.parse_args()
    brief = None
    if a.target == "setup":  # install or update the programs the app uses (also done before `ui` starts)
        from .tools import ensure_tools
        return ensure_tools()
    if a.target == "design":  # a super team for one idea: design the YAML, save it, optionally run it
        from pathlib import Path
        from . import attachments, team_builder, vision_model
        idea = a.yaml if a.yaml != "agents.yaml" else ""
        if a.attach:
            missing = [f for f in a.attach if not Path(f).is_file()]
            if missing:
                sys.exit("No such file: " + ", ".join(missing))
            brief = attachments.build_brief(a.attach, Path(a.folder) / "uploads" / "super-cli", vision_model(),
                                            status=lambda s: print(s, flush=True))
            idea = (idea + "\n\n" if idea else "Build what the attached requirements describe.\n\n") + \
                "Requirements attached: " + ", ".join(Path(f).name for f in a.attach)
        elif not idea:
            sys.exit('Give the idea, e.g. agentic-os design "a booking app for dog groomers", or --attach a document.')
        text, cfg = team_builder.design(idea, a.folder, brief=brief or "", status=lambda s: print(s, flush=True))
        path = team_builder.save(text, cfg, a.folder)
        print(f"Saved {path} ({len(cfg['roles'])} roles). Open it with: agentic-os ui {path}")
        if not a.run:
            return
        a.target, a.topic = str(path), a.topic or cfg.get("topic") or idea
    if a.target == "ui":
        from .tools import ensure_tools
        ensure_tools()  # the latest Obscura, before the app starts
        from .ui import serve
        return serve(a.yaml, a.port)

    def ask(result):
        print("\n=== FINAL RESULT: awaiting your approval ===\n" + result)
        feedback = input("\nPress Enter to approve, or type the changes you want: ").strip()
        return not feedback, feedback

    try:
        if a.target.endswith((".yaml", ".yml")):
            text = None
            from pathlib import Path
            if not Path(a.target).exists():  # a team kept only in the app's database (saved or designed in the app)
                db = Path(a.target).resolve().parent / "agentic-os.db"
                if db.exists():
                    from .store import Store
                    from .vault import load_secret
                    text = Store(db, load_secret()).team(Path(a.target).name)
                if text is None:
                    sys.exit(f"No such team: {a.target} (not on disk, nor in {db})")
            team = from_yaml(a.target, topic=a.topic, approve=ask if a.approve else None, attachments=brief or "", text=text)
            print("\n=== FINAL ===\n" + team.start())
        else:
            Agent(tools=["web_search"] if a.web else []).start(a.target)
    except Exception as e:
        msg = friendly_error(e)
        if not msg:
            raise
        sys.exit(msg)


if __name__ == "__main__":
    main()
