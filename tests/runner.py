"""The suite in parallel, for bin/test: each test module of the folder (tests/, or -s DIR) runs in a worker process of
its own, at most -j at a time (default half the cores, at least 1), the slowest of the last run first. Stdlib only.

The output is unittest's: each module's progress (dots, or -v lines) as it ends, then every failing test's traceback,
one `Ran N tests in Xs` and one `OK (...)` / `FAILED (...)` line for the whole run, which bin/ci reads. A worker that
dies (os._exit, a signal) or exits without its result (sys.exit(0) at import) fails the run as one more erroring
test, named `<module> (its worker exited with N)`; so does one still running after --timeout seconds, killed with its
process group: a hung test (an ffmpeg waiting on input) fails the run instead of holding it, and `git push`, forever.
Before the summary, the three slowest modules of the run, `Slowest modules: test_x 9.1s, ...`, which bin/ci shows.

Options:
  -j N              N workers. -j 1 runs `unittest discover` in one process, as before this runner.
  -s DIR            the folder of test modules (default tests); its top-level test*.py, as discover finds them.
  -v -q -k -b --locals -c   unittest's own, given to every worker: their output combines.
  --durations N     combines too: one list of the N slowest tests across modules.
  -f                each worker stops at its first failure, and no new module starts after one.
  --timeout S       a module's limit in seconds (default 180; 0: none). The serial runs (-j 1 asked for, modules)
                    have none, and refuse it; the default -j runs workers, even one.
  modules           (tests.test_render, tests/test_render.py) skip all of this: unittest itself, serially.

Each module's time goes to vtk-test-times.json in the git dir (a run with -k or -f keeps none); with no time for a
module, the larger file goes first. Ctrl-C (SIGINT) or SIGTERM stops every worker's process group, the ffmpeg and git
they started included, and exits 130 or 143.

    bin/test -j 4 -v
"""
import argparse, json, os, shutil, signal, subprocess, sys, tempfile, time, unittest, warnings

SEP1, SEP2 = "=" * 70, "-" * 70


def parse(argv):
    p = argparse.ArgumentParser(prog="bin/test", description="The test suite, its modules in parallel.")
    p.add_argument("-j", type=int, metavar="N",
                   help="worker processes (default: half the cores); -j 1 is one unittest process")
    p.add_argument("-s", metavar="DIR", default="tests", help="the folder of test modules (default: tests)")
    p.add_argument("-v", dest="verbosity", action="store_const", const=2, default=1)
    p.add_argument("-q", dest="verbosity", action="store_const", const=0)
    p.add_argument("-k", action="append", metavar="PATTERN")
    p.add_argument("-f", action="store_true")
    p.add_argument("-b", action="store_true")
    p.add_argument("-c", action="store_true")
    p.add_argument("--locals", action="store_true")
    p.add_argument("--durations", type=int, metavar="N")
    p.add_argument("--timeout", type=float, metavar="S",
                   help="a module's limit in seconds, killed past it (default 180; 0: none)")
    p.add_argument("modules", nargs="*", help="tests.<module> or tests/<file>.py: unittest itself, serially")
    a = p.parse_args(argv)
    if a.j is not None and a.j < 1: p.error("-j must be at least 1")
    if a.timeout is not None and a.timeout < 0: p.error("--timeout must be 0 or more")
    # only an asked-for -j 1 is unittest itself: half of a 2-core machine is one worker, still under the time limit
    a.serial = bool(a.modules) or a.j == 1
    if a.serial and a.timeout is not None: p.error("--timeout needs the parallel run: not with -j 1 or modules")
    if a.j is None: a.j = max(1, (os.cpu_count() or 2) // 2)
    if a.timeout is None: a.timeout = 180
    return a


def unittest_args(a):
    """The options for unittest, rebuilt from the parsed ones."""
    out = {0: ["-q"], 1: [], 2: ["-v"]}[a.verbosity]
    out += [flag for flag, on in (("-f", a.f), ("-b", a.b), ("-c", a.c), ("--locals", a.locals)) if on]
    for k in a.k or []: out += ["-k", k]
    if a.durations is not None: out += ["--durations", str(a.durations)]
    return out


def modules(folder):
    """The top-level test*.py modules of folder, as unittest's discover finds them, largest file first."""
    names = [n[:-3] for n in os.listdir(folder) if n.startswith("test") and n.endswith(".py") and n[:-3].isidentifier()]
    return sorted(names, key=lambda n: (-os.path.getsize(os.path.join(folder, n + ".py")), n))


def times_file(folder):
    """The timings file in the git dir; None outside a repo, or without git."""
    try:
        r = subprocess.run(["git", "-C", folder, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                           capture_output=True, text=True)
    except OSError:
        return None
    return os.path.join(r.stdout.strip(), "vtk-test-times.json") if r.returncode == 0 else None


def load_times(path):
    try:
        with open(path) as f: return {k: float(v) for k, v in json.load(f).items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def save_times(path, times):
    """Merged into the file, replaced atomically: two checkouts share it."""
    merged = {**load_times(path), **times}
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".vtk-test-times.")
    with os.fdopen(fd, "w") as f: json.dump(merged, f, indent=0, sort_keys=True)
    os.replace(tmp, path)


class Interrupted(Exception):
    pass


def kill(procs):
    """Each worker's process group, the ffmpeg and git it started included: SIGTERM, then SIGKILL 3 s later."""
    # macOS refuses killpg (EPERM) to a group left with only its dead, unreaped leader
    for p in procs:
        try: os.killpg(p.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError): pass
    deadline = time.time() + 3
    for p in procs:
        try: p.wait(max(0.0, deadline - time.time()))
        except subprocess.TimeoutExpired: pass
        try: os.killpg(p.pid, signal.SIGKILL)   # the group's stragglers too, its leader dead or not
        except (ProcessLookupError, PermissionError): pass
        p.wait()


def parallel(a, folder):
    path = times_file(folder)
    times = load_times(path) if path else {}
    # slowest first; a module with no time yet before all of them, by size (modules() order)
    todo = sorted(modules(folder), key=lambda n: -times.get(n, float("inf")))
    cmd = [sys.executable, os.path.abspath(__file__), "--worker"]
    opts = unittest_args(a)
    tmp = tempfile.mkdtemp(prefix="vtk-test.")
    running = {}   # module -> (Popen, its output file, its result file, start time)
    took, blocks, durations = {}, [], []
    counts = dict(run=0, failures=0, errors=0, skipped=0, expected=0, unexpected=0)
    stop = []

    def on_signal(signum, frame):
        stop.append(signum)
    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    start = time.perf_counter()
    try:
        while todo or running:
            if stop: raise Interrupted
            while todo and len(running) < a.j and not (a.f and blocks):
                name = todo.pop(0)
                out, res = os.path.join(tmp, name + ".out"), os.path.join(tmp, name + ".json")
                with open(out, "w") as f:
                    p = subprocess.Popen([*cmd, res, folder, name, *opts], stdin=subprocess.DEVNULL, stdout=f,
                                         stderr=subprocess.STDOUT, start_new_session=True)
                running[name] = (p, out, res, time.perf_counter())
            if a.f and blocks and not running: break
            for name, (p, out, res, t0) in list(running.items()):
                late = p.poll() is None and a.timeout and time.perf_counter() - t0 > a.timeout
                if late: kill([p])
                elif p.poll() is None: continue
                del running[name]
                took[name] = time.perf_counter() - t0
                with open(out, errors="replace") as f: text = f.read()
                sys.stderr.write(text)
                sys.stderr.flush()
                reported = os.path.exists(res)
                if reported:
                    with open(res) as f: r = json.load(f)
                    for k in counts: counts[k] += r[k]
                    blocks += r["blocks"]
                    durations += r["durations"]
                # no result is a crash too, exit 0 or not: os._exit(0) in a test, sys.exit(0) at import
                if late or p.returncode != 0 or not reported:
                    how = ("passed the %g s limit (--timeout)" % a.timeout if late
                           else "was killed by %s" % signal.Signals(-p.returncode).name if p.returncode < 0
                           else "exited with %d" % p.returncode + ("" if p.returncode else " before its result"))
                    tail = "".join(text.splitlines(keepends=True)[-30:])
                    blocks.append("%s\nERROR: %s (its worker %s)\n%s\n%s" % (SEP1, name, how, SEP2, tail))
                    counts["run"] += 1; counts["errors"] += 1
            time.sleep(0.02)
    except Interrupted:
        signum = stop[0]
        kill([p for p, *_ in running.values()])
        print("\nbin/test: interrupted", file=sys.stderr)
        return 128 + signum
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    elapsed = time.perf_counter() - start
    if path and not (a.k or a.f) and took:
        try: save_times(path, took)
        except OSError: pass
    return summary(counts, blocks, durations, took, elapsed, a)


def summary(c, blocks, durations, took, elapsed, a):
    """unittest's end of run, for the whole suite."""
    err = sys.stderr
    if a.verbosity: err.write("\n")
    for b in blocks: err.write(b if b.endswith("\n") else b + "\n")
    if a.durations is not None and durations:
        ls = sorted(durations, key=lambda d: d[1], reverse=True)
        if a.durations > 0: ls = ls[:a.durations]
        err.write("Slowest test durations\n%s\n" % SEP2)
        shown = [(t, s) for t, s in ls if a.verbosity >= 2 or s >= 0.001]
        for t, s in shown: err.write("%-10s %s\n" % ("%.3fs" % s, t))
        err.write("\nSome durations are hidden.  Use -v to show them.\n" if len(shown) < len(ls) else "\n")
    if took:
        slowest = sorted(took.items(), key=lambda kv: -kv[1])[:3]
        err.write("Slowest modules: %s\n" % ", ".join("%s %.1fs" % kv for kv in slowest))
    err.write("%s\nRan %d test%s in %.3fs\n\n" % (SEP2, c["run"], "" if c["run"] == 1 else "s", elapsed))
    infos = [("failures", c["failures"]), ("errors", c["errors"]), ("skipped", c["skipped"]),
             ("expected failures", c["expected"]), ("unexpected successes", c["unexpected"])]
    infos = ", ".join("%s=%d" % kv for kv in infos if kv[1])
    ok = not (c["failures"] or c["errors"] or c["unexpected"])
    if ok and c["run"] == 0:
        err.write("NO TESTS RAN\n")
        return 5
    err.write(("OK" if ok else "FAILED") + (" (%s)" % infos if infos else "") + "\n")
    return 0 if ok else 1


def worker(res, folder, name, argv):
    """One module, through unittest.main (its own options); the counts, tracebacks and durations go to res."""
    sys.path.insert(0, os.path.abspath(folder))

    class Runner(unittest.TextTestRunner):
        def run(self, test):
            result = self._makeResult()
            unittest.registerResult(result)
            result.failfast, result.buffer, result.tb_locals = self.failfast, self.buffer, self.tb_locals
            with warnings.catch_warnings():
                if self.warnings: warnings.simplefilter(self.warnings)
                result.startTestRun()
                try: test(result)
                finally: result.stopTestRun()
            self.stream.flush()
            blocks = ["%s\n%s: %s\n%s\n%s" % (SEP1, kind, result.getDescription(t), SEP2, tb)
                      for kind, lst in (("ERROR", result.errors), ("FAIL", result.failures)) for t, tb in lst]
            blocks += ["%s\nUNEXPECTED SUCCESS: %s\n" % (SEP1, result.getDescription(t))
                       for t in result.unexpectedSuccesses]
            out = dict(run=result.testsRun, failures=len(result.failures), errors=len(result.errors),
                       skipped=len(result.skipped), expected=len(result.expectedFailures),
                       unexpected=len(result.unexpectedSuccesses), blocks=blocks,
                       durations=getattr(result, "collectedDurations", []))
            # whole or not at all: the runner may kill this worker past --timeout, even after its tests
            with open(res + ".tmp", "w") as f: json.dump(out, f)
            os.replace(res + ".tmp", res)
            return result

    unittest.main(module=None, argv=["bin/test", name, *argv], testRunner=Runner, exit=False)


def main(argv):
    if argv[:1] == ["--worker"]:
        worker(*argv[1:4], argv[4:])
        return 0
    a = parse(argv)
    if a.modules:
        os.execv(sys.executable, [sys.executable, "-m", "unittest", *unittest_args(a), *a.modules])
    if a.serial:
        os.execv(sys.executable, [sys.executable, "-m", "unittest", "discover", "-s", a.s, *unittest_args(a)])
    return parallel(a, os.path.abspath(a.s))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
