"""One browser script from an illustration style's TypeScript/React sources, with esbuild.

The packages (React, esbuild) are pinned by src/vtk/js/package-lock.json, each with its integrity hash. `npm ci`
installs them once, install scripts off, into `.cache/js-<hash of the lock>/` (gitignored; the main checkout's,
src/vtk/models.py); after that bundling needs only Node, no network. Another lock is another folder, so a changed pin never mixes with the old packages.

A `Math.random()` written that way is replaced in the bundle by src/vtk/js/random.js (React calls it, HyperFrames' lint
refuses it). `window.Math.random()` or a destructured `random` is not: tests/test_jsbundle.py looks for them in every
style's bundle.

bundle(entry, out) is all a style needs: `illustration.py init` calls it for a style with a src/page.tsx.
"""
import hashlib, os, shutil, subprocess, sys, tempfile, time

from vtk import models

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PINS = os.path.join(ROOT, "src", "vtk", "js")
NEEDS = [os.path.join("esbuild", "bin", "esbuild"), os.path.join("react", "package.json"),
         os.path.join("react-dom", "package.json")]
# an install takes seconds: a temporary folder older than this (s) belongs to one that was killed
STALE = 3600


def cache_dir():
    with open(os.path.join(PINS, "package-lock.json"), "rb") as f:
        return os.path.join(models.cache(), "js-" + hashlib.sha256(f.read()).hexdigest()[:12])


def run(cmd, cwd, hint, env=None):
    """A Node command with its output on stderr (fd 2), so stdout carries only the caller's results."""
    try:
        subprocess.run(cmd, cwd=cwd, check=True, stdout=2, env=env)
    except FileNotFoundError:
        raise SystemExit(f"jsbundle: {cmd[0]} not found; illustrations need Node 22+ (see README)")
    except subprocess.CalledProcessError as e:
        raise SystemExit(f"jsbundle: `{' '.join(cmd[:2])}` exited {e.returncode} (its output is above); {hint}")


def complete(cache):
    return all(os.path.isfile(os.path.join(cache, "node_modules", p)) for p in NEEDS)


def ensure(cache=None):
    """The folder holding node_modules/, installing the pinned packages the first time. The install happens in a
    temporary folder beside it and is renamed into place, so a failed one leaves nothing behind."""
    cache = cache or cache_dir()
    if complete(cache):
        return cache
    parent = os.path.dirname(cache)
    os.makedirs(parent, exist_ok=True)
    for d in os.listdir(parent):
        d = os.path.join(parent, d)
        try:
            stale = os.path.basename(d).startswith(".js-") and time.time() - os.path.getmtime(d) > STALE
        except FileNotFoundError:  # another install finished and renamed its folder meanwhile
            continue
        if stale:
            shutil.rmtree(d, ignore_errors=True)
    work = tempfile.mkdtemp(prefix=".js-", dir=parent)
    try:
        for f in ("package.json", "package-lock.json"):
            shutil.copyfile(os.path.join(PINS, f), os.path.join(work, f))
        print("jsbundle: installing React and esbuild (once)", file=sys.stderr, flush=True)
        # --include=dev: npm leaves esbuild out under NODE_ENV=production
        run(["npm", "ci", "--include=dev", "--ignore-scripts", "--no-audit", "--no-fund"], work, "the first install needs internet")
        if not complete(work):
            raise SystemExit(f"jsbundle: npm ci left out one of {', '.join(NEEDS)}; the package layout changed")
        if os.path.exists(cache) and not complete(cache):  # left incomplete by hand: rebuild it
            shutil.rmtree(cache)
        try:
            os.rename(work, cache)
        except OSError:
            if not complete(cache):  # else another run installed the same lock meanwhile: use that one
                raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return cache


def bundle(entry, out, cache=None):
    """Bundle `entry` (.tsx/.ts) and everything it imports into the one minified script `out`. The packages' licence
    comments stay in it, at the end (esbuild's default for a bundle)."""
    cache = ensure(cache)
    modules = os.path.join(cache, "node_modules")
    # the sources live outside the cache: NODE_PATH is where esbuild finds the packages they import. An empty
    # tsconfig: esbuild would otherwise read any it finds in a folder above the sources
    run(["node", os.path.join(modules, "esbuild", "bin", "esbuild"), os.path.abspath(entry), "--bundle", "--minify",
         "--format=iife", "--target=chrome120", "--jsx=automatic", "--tsconfig-raw={}", "--charset=utf8",
         '--define:process.env.NODE_ENV="production"',
         "--define:Math.random=seededRandom", f"--inject:{os.path.join(PINS, 'random.js')}",
         "--log-level=warning", f"--outfile={os.path.abspath(out)}"],
        os.path.dirname(os.path.abspath(entry)), f"it was bundling {entry}", {**os.environ, "NODE_PATH": modules})
    return out
