"""Where a project's output goes when you choose the folder yourself.

The agents' sandbox can write only inside a project's folder, so the folder you pick is what they can change. Only
folders under an allowed root are accepted (your home folder unless AGENTIC_OS_OUTPUT_ROOTS lists others, separated
by the OS path separator), never a root itself, never a hidden folder or one inside it (~/.config, ~/.ssh ...), and
never a folder that holds the app's code, its database or its keys.
"""
import os
from pathlib import Path


def roots():
    env = os.environ.get("AGENTIC_OS_OUTPUT_ROOTS", "")
    return [Path(p).expanduser().resolve() for p in env.split(os.pathsep) if p.strip()] or [Path.home().resolve()]


def check(path, protect=()):
    """The folder to use, resolved, or ValueError with a message for the page. protect: paths the folder must not
    hold (be or be above): the app's code, the database, the keys file, the team files' folder."""
    text = str(path or "").strip()
    if not text:
        raise ValueError("Give a folder.")
    if len(text) > 400 or "\0" in text or "\n" in text:
        raise ValueError("That folder path isn't valid.")
    p = Path(text).expanduser()
    if not p.is_absolute():
        raise ValueError("Give the full path, starting with / or ~/ (for example ~/projects/teamtodo).")
    p = p.resolve()  # follows links, so a link can't point the agents somewhere else
    allowed = roots()
    root = next((r for r in allowed if p.is_relative_to(r)), None)
    if root is None:
        raise ValueError("The folder must be inside " + " or ".join(str(r) for r in allowed) + ".")
    if p == root:
        raise ValueError(f"Pick a folder inside {root}, not {root} itself: the agents can change everything in it.")
    if any(part.startswith(".") for part in p.relative_to(root).parts):
        raise ValueError("Hidden folders (starting with a dot, like .config or .ssh) can't be used.")
    for q in protect:
        q = Path(q).expanduser().resolve()
        if q == p or q.is_relative_to(p):
            raise ValueError(f"That folder holds the app's own files ({q.name}); pick another.")
        if q.is_dir() and q.name == "agentic_os" and p.is_relative_to(q):
            raise ValueError("The app's code folder can't be used.")
    if p.exists() and not p.is_dir():
        raise ValueError("That path is a file, not a folder.")
    return p
