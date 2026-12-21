#!/usr/bin/env python3
"""Author profiles: one folder per author, profile/<author>/ (outside git), with the parts of profile.example/
(voice.md, brand.md, channel.md, recording.md; brand.json, fonts/ and luts/ optional). The one place that builds a
profile/ path: brand.py and the skills ask it (root(), file(), `which`).

Which profile a video uses: edit.json "author", a slug (lowercase letters, digits, '-'). Left out, the only profile is
the default; with several, "author" is required (refused, naming them). No profile at all: None, the defaults apply.
A part the folder lacks is the default too (no brand.json: the default brand). An "author" with no folder is refused.

A flat profile/ (an older clone's single profile: the part files at its top, its subfolders its own fonts/ and luts/)
still works as the only profile until it is migrated. With "author" set, or for a new author, it is refused: migrate
it first. Files at the top of profile/ next to author folders are refused everywhere, naming them. Hidden entries
(.DS_Store) count for nothing. `new` of a second profile lists the videos with no "author" in edit.json: fill them in.

  .venv/bin/python src/vtk/authors.py which --name <name>      # the video's profile folder (or --author <slug>)
  .venv/bin/python src/vtk/authors.py new --author <slug>      # profile/<slug>/ from profile.example/, no README
  .venv/bin/python src/vtk/authors.py migrate --author <slug>  # a flat profile/ into profile/<slug>/

migrate moves every entry of the flat profile/ into profile/<slug>/ and deletes nothing; refused when profile/<slug>/
exists or profile/ is not flat. It points brand.json's font files under profile/ at the new folder, and lists the
lines that still name a profile/ path (the profile's own .md files, videos/*/preset.json LUTs) to update with the
author. The agent confirms the slug with the author before running it.
"""
import argparse, glob, json, os, re, shutil, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import video as workspace  # noqa: E402

PROFILES = os.path.join(ROOT, "profile")  # the single seam tests patch
EXAMPLE = os.path.join(ROOT, "profile.example")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
NEW = "authors.py new --author <slug>"
MIGRATE = "authors.py migrate --author <slug>"
FLAT_FOLDERS = ("fonts", "luts")  # a flat profile/'s own subfolders


def _entries():
    if not os.path.isdir(PROFILES):
        return []
    return sorted(n for n in os.listdir(PROFILES) if not n.startswith("."))


def is_flat():
    """Is profile/ an older clone's single profile (files at its top, no subfolder but fonts/ and luts/)? Files at its
    top next to author folders are refused (SystemExit naming both): neither layout can be read from it."""
    names = _entries()
    stray = [n for n in names if os.path.isfile(os.path.join(PROFILES, n))]
    folders = [n for n in names if os.path.isdir(os.path.join(PROFILES, n)) and n not in FLAT_FOLDERS]
    if stray and folders:
        raise SystemExit(f"profile: profile/ has author folders ({', '.join(folders)}) and files at its top "
                         f"({', '.join(stray)}): move each file into its author's folder, or out of profile/")
    return bool(stray)


def authors():
    """The slugs with a profile/<author>/ folder; [] for a flat profile/ (its subfolders are its own)."""
    if is_flat():
        return []
    return [n for n in _entries() if os.path.isdir(os.path.join(PROFILES, n))]


def check_slug(author):
    if not isinstance(author, str) or not SLUG.fullmatch(author):
        raise SystemExit(f'profile: "author" is a slug (lowercase letters, digits, "-"), got {author!r}')
    return author


def root(author=None):
    """The profile folder (absolute) of author, or of the only profile when author is None. None: no profile, the
    defaults apply. SystemExit: a bad or unknown author, several profiles and no author, a flat profile/ and an
    author."""
    if author is not None:
        check_slug(author)
        if is_flat():
            raise SystemExit(f'profile: "author" is {author!r} but profile/ is still flat (one author\'s files at its '
                             f"top): move it into its author's folder first, `{MIGRATE}`")
        d = os.path.join(PROFILES, author)
        if not os.path.isdir(d):
            raise SystemExit(f"profile: profile/{author}/ doesn't exist (profiles: {', '.join(authors()) or 'none'}): "
                             f'fix "author" or create it with `authors.py new --author {author}`')
        return d
    if is_flat():
        return PROFILES
    names = authors()
    if len(names) > 1:
        raise SystemExit(f'profile: several profiles ({", ".join(names)}): set "author" in the video\'s edit.json '
                         f"(no video: pass --author <slug>)")
    return os.path.join(PROFILES, names[0]) if names else None


def file(author, name):
    """A part of author's profile (root(author)/name, which may not exist); None without a profile."""
    d = root(author)
    return os.path.join(d, name) if d else None


def author_of(v):
    """A video's edit.json "author" (None: left out, or no video). Present, it must be a slug: null is refused."""
    edit = v.edit() if v else {}
    return check_slug(edit["author"]) if "author" in edit else None


def unassigned():
    """The videos/ folders whose edit.json has no "author" (or no edit.json): with several profiles, root() refuses
    them until it is set."""
    if not os.path.isdir(workspace.VIDEOS):
        return []
    names = sorted(n for n in os.listdir(workspace.VIDEOS)
                   if not n.startswith(".") and os.path.isdir(os.path.join(workspace.VIDEOS, n)))
    return [n for n in names if "author" not in workspace.Video(n).edit()]


def of_video(v):
    """root() of a video's author."""
    return root(author_of(v))


def new(author):
    """profile/<author>/ from profile.example/ (its README left out). Refused when it exists or profile/ is flat."""
    check_slug(author)
    if is_flat():
        raise SystemExit(f"profile: profile/ is still flat (one author's files at its top): move it into its "
                         f"author's folder first, `{MIGRATE}`, then add {author!r}")
    d = os.path.join(PROFILES, author)
    if os.path.exists(d):
        raise SystemExit(f"profile: profile/{author}/ exists already")
    os.makedirs(PROFILES, exist_ok=True)
    shutil.copytree(EXAMPLE, d, ignore=shutil.ignore_patterns("README.md"))
    return d


def _point_fonts(d, author):
    """brand.json's font files under profile/ -> under profile/<author>/. Writes only when one changed."""
    p = os.path.join(d, "brand.json")
    try:
        with open(p, encoding="utf-8") as f: b = json.load(f)
    except (OSError, ValueError):
        return  # no file, or one brand.load will name as invalid
    fonts = b.get("fonts") if isinstance(b, dict) else None
    changed = False
    for f in (fonts.values() if isinstance(fonts, dict) else ()):
        path = f.get("file") if isinstance(f, dict) else None
        if isinstance(path, str) and path.startswith("profile/") and not path.startswith(f"profile/{author}/"):
            f["file"] = f"profile/{author}/" + path[len("profile/"):]
            changed = True
    if changed:
        with open(p, "w", encoding="utf-8") as f:
            json.dump(b, f, indent=2, ensure_ascii=False); f.write("\n")


def stale(d, author):
    """"file:line: text" for each line that still names a profile/ path outside profile/<author>/: in the profile's
    .md files and videos/*/preset.json."""
    old = re.compile(rf"profile/(?!{re.escape(author)}/)[\w.-]")
    paths = sorted(glob.glob(os.path.join(d, "**", "*.md"), recursive=True)) \
        + sorted(glob.glob(os.path.join(workspace.VIDEOS, "*", "preset.json")))
    out = []
    for p in paths:
        with open(p, encoding="utf-8", errors="replace") as f:
            out += [f"{p}:{n}: {line.strip()}" for n, line in enumerate(f, 1) if old.search(line)]
    return out


def migrate(author):
    """A flat profile/ into profile/<author>/ -> (folder, stale lines). Moves, never deletes; refused when the
    folder exists or profile/ is not flat."""
    check_slug(author)
    if not is_flat():
        raise SystemExit("profile: profile/ is not flat (no files at its top): nothing to migrate")
    d = os.path.join(PROFILES, author)
    if os.path.exists(d):
        raise SystemExit(f"profile: profile/{author}/ exists already: pick another name, nothing was moved")
    names = _entries()
    os.mkdir(d)
    for n in names:
        os.rename(os.path.join(PROFILES, n), os.path.join(d, n))
    _point_fonts(d, author)
    return d, stale(d, author)


def shown(path):
    return (os.path.relpath(path, ROOT) if path.startswith(ROOT + os.sep) else path) + os.sep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("which", help="the profile folder of a video (--name) or an author (--author)")
    g = w.add_mutually_exclusive_group()
    g.add_argument("--name", help="video folder videos/<name>/: its edit.json \"author\", or the only profile")
    g.add_argument("--author")
    for cmd, text in (("new", "profile/<author>/ from profile.example/"),
                      ("migrate", "move a flat profile/ into profile/<author>/")):
        sub.add_parser(cmd, help=text).add_argument("--author", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "which":
        d = of_video(workspace.named(ap, a.name).require()) if a.name else root(a.author)
        if d is None:
            raise SystemExit(f"profile: no profile yet: create one with `{NEW}` (profile.example/README.md)")
        print(shown(d))
        if d == PROFILES:
            print(f"(flat profile/ of an older clone: confirm the author's name with them, then `{MIGRATE}`)")
    elif a.cmd == "new":
        print("created", shown(new(a.author)))
        names = authors()
        if len(names) > 1 and unassigned():
            print(f'several profiles now ({", ".join(names)}): these videos have no "author" in edit.json and are '
                  f"refused until it is set (ask the author whose each one is):")
            for n in unassigned(): print(" ", n)
    else:
        d, lines = migrate(a.author)
        print("moved profile/ into", shown(d))
        if lines:
            print("still naming the old profile/ paths: update them to", shown(d))
            for line in lines: print(" ", line)


if __name__ == "__main__":
    main()
