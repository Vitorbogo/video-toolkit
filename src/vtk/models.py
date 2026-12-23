"""Where models/ is (ignored by git: Parakeet 487 MB, face landmarker 3.7 MB; how to download: README), and .cache/.

A git worktree of the repo (an agent's, under .claude/worktrees/) gets only what git tracks, so it has no models/.
It then uses the main checkout's, found through the worktree's .git file ("gitdir: <main>/.git/worktrees/<name>")
without running git. .cache/ (npm packages, pinned and downloaded by lucide.py and jsbundle.py) is always the main
checkout's, so a new worktree downloads nothing again.
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main_checkout(root):
    """root of a worktree -> the main checkout's root, or None (root is the main checkout, or not in git)."""
    try:
        with open(os.path.join(root, ".git")) as f:
            line = f.read().strip()
    except (IsADirectoryError, FileNotFoundError, NotADirectoryError):
        return None
    if not line.startswith("gitdir:"):
        return None
    gitdir = os.path.normpath(os.path.join(root, line[len("gitdir:"):].strip()))
    common = os.path.dirname(os.path.dirname(gitdir))           # <main>/.git/worktrees/<name> -> <main>/.git
    return os.path.dirname(common)


def folder(root=ROOT):
    """root/models, or the main checkout's when root is a worktree without one of its own."""
    own = os.path.join(root, "models")
    if os.path.isdir(own):
        return own
    main = main_checkout(root)
    if main and os.path.isdir(os.path.join(main, "models")):
        return os.path.join(main, "models")
    return own


def cache(root=ROOT):
    """The main checkout's .cache/, from any of its worktrees."""
    return os.path.join(main_checkout(root) or root, ".cache")
