import argparse
import sys


from . import Agent, friendly_error, from_yaml


def main():
    p = argparse.ArgumentParser(prog="agentic-os", description="Run a single agent or an agents.yaml team.")
    p.add_argument("target", help="path to agents.yaml, a prompt for a single agent, or `ui`")
    p.add_argument("yaml", nargs="?", default="agents.yaml", help="with `ui`: the YAML file to open")
    p.add_argument("--topic", help="value for {topic} in the YAML")
    p.add_argument("--web", action="store_true", help="give the single agent web search")
    p.add_argument("--port", type=int, default=8000, help="with `ui`: port to serve on")
    p.add_argument("--approve", action="store_true", help="ask you to approve the final result (or request changes)")
    a = p.parse_args()
    if a.target == "ui":
        from .ui import serve
        return serve(a.yaml, a.port)

    def ask(result):
        print("\n=== FINAL RESULT: awaiting your approval ===\n" + result)
        feedback = input("\nPress Enter to approve, or type the changes you want: ").strip()
        return not feedback, feedback

    try:
        if a.target.endswith((".yaml", ".yml")):
            team = from_yaml(a.target, topic=a.topic, approve=ask if a.approve else None)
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
