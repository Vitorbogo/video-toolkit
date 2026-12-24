"""Lucide icons for the flat-icons illustration style, downloaded on first use (not in git).

The pinned npm package `lucide-static` is fetched once with `npm pack` (npm checks the tarball's integrity) and
only its `icons/*.svg`, `tags.json` and `LICENSE` are kept, in `.cache/lucide-static-<version>/` (gitignored; the
main checkout's, src/vtk/models.py).
After that, everything works offline. Commands: `illustration.py icons find|add`.
"""
import json, os, re, shutil, subprocess, sys, tarfile, tempfile

from vtk import models

VERSION = "1.73.0"
PACKAGE = f"lucide-static@{VERSION}"
CACHE = os.path.join(models.cache(), f"lucide-static-{VERSION}")
ICON = re.compile(r"^package/icons/([a-z0-9]+(?:-[a-z0-9]+)*)\.svg$")
KEEP = {"package/tags.json": "tags.json", "package/LICENSE": "LICENSE"}


def run_npm(args, cwd):
    """npm with its output on stderr (fd 2), so stdout carries only this script's results."""
    try:
        subprocess.run(["npm"] + args, cwd=cwd, check=True, stdout=2)
    except FileNotFoundError:
        raise SystemExit("lucide: npm not found; illustrations need Node 22+ (see README)")
    except subprocess.CalledProcessError as e:
        raise SystemExit(f"lucide: `npm {' '.join(args)}` exited {e.returncode} (its output is above); "
                         f"the first download needs internet")


def icon_dir(cache=None):
    return os.path.join(cache or CACHE, "icons")


def _complete(cache):
    return os.path.isdir(icon_dir(cache)) and os.path.isfile(os.path.join(cache, "tags.json"))


def _extract(tgz, out):
    """Only the icons, tags.json and LICENSE, each written by a name this function builds (never the archive's)."""
    os.makedirs(os.path.join(out, "icons"))
    count = 0
    with tarfile.open(tgz, "r:gz") as t:
        for m in t.getmembers():
            if not m.isfile():
                continue
            icon = ICON.match(m.name)
            target = (os.path.join("icons", icon.group(1) + ".svg") if icon else KEEP.get(m.name))
            if not target:
                continue
            with t.extractfile(m) as src, open(os.path.join(out, target), "wb") as dst:
                shutil.copyfileobj(src, dst)
            count += bool(icon)
    if not count or not os.path.isfile(os.path.join(out, "tags.json")):
        raise SystemExit(f"lucide: {PACKAGE} had no icons or no tags.json; the package layout changed")


def ensure(cache=None):
    """The cache folder, downloading and extracting the pinned package the first time."""
    cache = cache or CACHE
    if _complete(cache):
        return cache
    if os.path.exists(cache):  # an incomplete folder left by hand: rebuild it
        shutil.rmtree(cache)
    parent = os.path.dirname(cache)
    os.makedirs(parent, exist_ok=True)
    work = tempfile.mkdtemp(prefix=".lucide-", dir=parent)
    try:
        print(f"lucide: downloading {PACKAGE} (once)", file=sys.stderr, flush=True)
        run_npm(["pack", PACKAGE, "--silent"], cwd=work)
        tgz = os.path.join(work, f"lucide-static-{VERSION}.tgz")
        if not os.path.isfile(tgz):
            raise SystemExit(f"lucide: npm pack did not write {os.path.basename(tgz)}")
        out = os.path.join(work, "out")
        _extract(tgz, out)
        try:
            os.rename(out, cache)
        except OSError:
            if not _complete(cache):  # else another run downloaded it meanwhile: use that one
                raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return cache


def _names(cache):
    return sorted(f[:-4] for f in os.listdir(icon_dir(cache)) if f.endswith(".svg"))


def find(words, cache=None):
    """Icon names matching any word: exact name first, then a name containing it, then a Lucide tag."""
    cache = ensure(cache)
    with open(os.path.join(cache, "tags.json"), encoding="utf-8") as f:
        tags = json.load(f)
    words = [w.lower().strip() for w in words if w.strip()]
    ranked = []
    for name in _names(cache):
        tagset = {t.lower() for t in tags.get(name, [])}
        ranks = [0 if w == name else 1 if w in name else 2 if w in tagset else None for w in words]
        ranks = [r for r in ranks if r is not None]
        if ranks:
            ranked.append((min(ranks), name))
    return [n for _, n in sorted(ranked)]


def add(names, dest, cache=None):
    """Copy the named icons into dest (a video's illustration/assets/). Nothing is copied if any name is unknown."""
    cache = ensure(cache)
    known = set(_names(cache))
    for n in names:
        if n not in known:
            hint = find([n], cache)[:8]
            raise SystemExit(f"lucide: no icon '{n}'" + (f"; close: {', '.join(hint)}" if hint else
                                                          "; try `illustration.py icons find <word>`"))
    os.makedirs(dest, exist_ok=True)
    paths = []
    for n in names:
        p = os.path.join(dest, n + ".svg")
        shutil.copyfile(os.path.join(icon_dir(cache), n + ".svg"), p)
        paths.append(p)
    return paths
