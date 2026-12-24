"""bin/test and the runner it calls (tests/runner.py): the suite's modules in parallel worker processes, one combined
summary that bin/ci reads, a crashed worker reported, Ctrl-C leaving no process behind. Each case points the runner
at a temp folder of tiny fake test modules (-s), never at the real suite.

    bin/test tests.test_runner
"""
import importlib.util, json, os, shutil, signal, subprocess, sys, tempfile, textwrap, time, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN_TEST = os.path.join(ROOT, "bin", "test")

PASS = """
import unittest
class P(unittest.TestCase):
    def test_a(self): pass
    def test_b(self): pass
    @unittest.skip("not here")
    def test_c(self): pass
"""
FAIL = """
import unittest
class F(unittest.TestCase):
    def test_ok(self): pass
    def test_wrong(self): self.assertEqual(1, 2, "the failing assert")
"""
ERROR = """
import unittest
class E(unittest.TestCase):
    def test_raises(self): raise RuntimeError("the erroring test")
"""
IMPORT_ERROR = """
import unittest, no_such_module_here
"""
CRASH = """
import os, unittest
class C(unittest.TestCase):
    def test_exits(self): os._exit(3)
"""
# exit 0 without the worker's result: a crash all the same
CRASH_ZERO = """
import os, unittest
class Z(unittest.TestCase):
    def test_exits(self): os._exit(0)
"""
EXIT_AT_IMPORT = """
import sys
sys.exit(0)
"""
FAIL_TWICE = """
import unittest
class T(unittest.TestCase):
    def test_one(self): self.fail("the first failure")
    def test_two(self): self.fail("the second failure")
"""
# a module that logs its name and pid when imported: which modules started, in which process
MARK = "import os\nopen(os.environ['STARTED'], 'a').write('%s %d\\n' % (__name__, os.getpid()))\n"
# a test that starts a child (ffmpeg's stand-in), records both pids and waits: for the Ctrl-C case
HANG = """
import os, subprocess, time, unittest
class H(unittest.TestCase):
    def test_hangs(self):
        child = subprocess.Popen(["sleep", "60"])
        with open(os.path.join(os.environ["PIDS"], "%d-%d" % (os.getpid(), child.pid)), "w"): pass
        time.sleep(60)
"""


def load_runner():
    spec = importlib.util.spec_from_file_location("vtk_test_runner", os.path.join(ROOT, "tests", "runner.py"))
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    return runner


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class Runner(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.dir = os.path.join(self.tmp, "tests")
        os.mkdir(self.dir)
        # no GIT_* from an enclosing git (a hook running the suite); git outside any repo for the timings file
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env["GIT_CEILING_DIRECTORIES"] = self.tmp
        self.env["STARTED"] = os.path.join(self.tmp, "started")

    def modules(self, **sources):
        for name, text in sources.items():
            with open(os.path.join(self.dir, name + ".py"), "w") as f: f.write(textwrap.dedent(text))

    def run_test(self, *args, timeout=60):
        return subprocess.run([BIN_TEST, "-s", self.dir, *args], env=self.env, capture_output=True, text=True,
                              timeout=timeout)

    def git_repo(self):
        """self.tmp as a git repo, so the runner keeps its timings file there; the file's path."""
        subprocess.run(["git", "init", "-q", self.tmp], env=self.env, check=True)
        del self.env["GIT_CEILING_DIRECTORIES"]
        return os.path.join(self.tmp, ".git", "vtk-test-times.json")

    def started(self):
        """The modules MARK logged since the last call, as (name, pid), in the order they started."""
        log = os.path.join(self.tmp, "started")
        if not os.path.exists(log): return []
        with open(log) as f: rows = [l.split() for l in f.read().splitlines()]
        os.remove(log)
        return [(name, int(pid)) for name, pid in rows]

    def summary(self, r):
        """The last 'Ran N tests' and OK/FAILED lines, bin/ci's patterns."""
        lines = r.stderr.splitlines()
        ran = [l for l in lines if l.startswith("Ran ")]
        result = [l for l in lines if l.startswith(("OK", "FAILED", "NO TESTS RAN"))]
        return ran[-1].split(" in ")[0] if ran else None, result[-1] if result else None

    def test_a_green_suite_in_parallel_counts_like_the_serial_run(self):
        self.modules(test_one=PASS, test_two=PASS, test_three=PASS)
        r = self.run_test("-j", "3")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.summary(r), ("Ran 9 tests", "OK (skipped=3)"))
        serial = self.run_test("-j", "1")
        self.assertEqual((serial.returncode, self.summary(serial)), (0, self.summary(r)), serial.stderr)

    def test_a_single_process_with_j_1(self):
        """-j 1 is unittest discover itself: every module in one process, no worker."""
        self.modules(test_one=MARK + PASS, test_two=MARK + PASS)
        r = self.run_test("-j", "1")
        self.assertEqual((r.returncode, self.summary(r)), (0, ("Ran 6 tests", "OK (skipped=2)")), r.stderr)
        started = self.started()
        self.assertEqual(sorted(name for name, _ in started), ["test_one", "test_two"])
        self.assertEqual(len({pid for _, pid in started}), 1, started)

    def test_failures_errors_and_crashes_fail_the_run_each_named_with_its_traceback(self):
        self.modules(test_pass=PASS, test_fail=FAIL, test_error=ERROR, test_import=IMPORT_ERROR, test_crash=CRASH,
                     test_crash_zero=CRASH_ZERO, test_exit_at_import=EXIT_AT_IMPORT)
        r = self.run_test("-j", "3")
        self.assertEqual(r.returncode, 1, r.stderr)
        # pass 3 + fail 2 + error 1 + the import error 1 + the three crashed modules 1 each
        self.assertEqual(self.summary(r), ("Ran 10 tests", "FAILED (failures=1, errors=5, skipped=1)"))
        self.assertIn("FAIL: test_wrong (test_fail.F.test_wrong)", r.stderr)
        self.assertIn("AssertionError: 1 != 2 : the failing assert", r.stderr)
        self.assertIn("ERROR: test_raises (test_error.E.test_raises)", r.stderr)
        self.assertIn("RuntimeError: the erroring test", r.stderr)
        self.assertIn("ModuleNotFoundError: No module named 'no_such_module_here'", r.stderr)
        self.assertIn("ERROR: test_crash (its worker exited with 3)", r.stderr)
        self.assertIn("ERROR: test_crash_zero (its worker exited with 0 before its result)", r.stderr)
        self.assertIn("ERROR: test_exit_at_import (its worker exited with 0 before its result)", r.stderr)

    def run_ci(self):
        """bin/ci in a repo of its own whose bin/test runs the runner on self.dir."""
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(repo, "bin"))
        shutil.copy2(os.path.join(ROOT, "bin", "ci"), os.path.join(repo, "bin", "ci"))
        with open(os.path.join(repo, "bin", "test"), "w") as f:
            f.write('#!/bin/sh\nexec "%s" -s "%s" -j 2 "$@"\n' % (BIN_TEST, self.dir))
        os.chmod(os.path.join(repo, "bin", "test"), 0o755)
        env = dict(self.env, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        subprocess.run(["git", "init", "-q", repo], env=env, check=True)
        return subprocess.run(["bin/ci"], cwd=repo, env=env, capture_output=True, text=True, timeout=60)

    def test_bin_ci_names_every_failing_test_of_a_parallel_run(self):
        """bin/ci's stage() reads the runner's output: its summary line counts the run, and names each test."""
        self.modules(test_pass=PASS, test_fail=FAIL, test_error=ERROR, test_crash=CRASH)
        r = self.run_ci()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        lines = r.stdout.splitlines()
        self.assertEqual(lines[0], "suite: 7 FAILED (failures=1, errors=2, skipped=1)")
        self.assertEqual(sorted(lines[1:4]), ["  ERROR: test_crash (its worker exited with 3)",
                                              "  ERROR: test_raises (test_error.E.test_raises)",
                                              "  FAIL: test_wrong (test_fail.F.test_wrong)"])
        self.assertTrue(lines[4].startswith("  log: "), r.stdout)

    def test_the_three_slowest_modules_end_the_run_and_bin_ci_shows_them(self):
        """A test that slows the suite shows up in the push that adds it: bin/ci's green line names the slowest."""
        # 1 s apart: on a loaded GitHub runner a module that does nothing took 1 s
        nap = lambda s: MARK + "import time\ntime.sleep(%s)\n" % s + PASS
        self.modules(test_one=nap(3), test_two=nap(2), test_three=nap(1), test_four=PASS)
        r = self.run_test("-j", "4")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stderr.splitlines()
        slowest = [l for l in lines if l.startswith("Slowest modules: ")]
        self.assertEqual(len(slowest), 1, r.stderr)
        self.assertEqual([x.split()[0] for x in slowest[0][len("Slowest modules: "):].split(", ")],
                         ["test_one", "test_two", "test_three"])
        self.assertLess(lines.index(slowest[0]), [i for i, l in enumerate(lines) if l.startswith("Ran ")][-1])
        self.modules(test_one=PASS, test_two=PASS, test_three=PASS, test_four=PASS)
        ci = self.run_ci()  # whichever modules its run found the slowest: bin/ci repeats the runner's line, in its log
        self.assertEqual(ci.returncode, 0, ci.stdout + ci.stderr)
        with open(os.path.join(self.tmp, "repo", ".git", "ci", "suite.log")) as f:
            said = [l[len("Slowest modules: "):-1] for l in f if l.startswith("Slowest modules: ")]
        self.assertRegex(said[0], r"^test_\w+ [0-9.]+s, test_\w+ [0-9.]+s, test_\w+ [0-9.]+s$")
        self.assertEqual(ci.stdout, f"suite: 12 OK (skipped=4) (slowest: {said[0]})\n")

    def test_a_module_past_its_time_limit_is_killed_and_fails_the_run(self):
        """A hung test (an ffmpeg waiting on input) must not hold the run, nor git push, forever: --timeout kills its
        worker and the ffmpeg it started, and the run goes on, failing with the module named."""
        pids = os.path.join(self.tmp, "pids")
        os.mkdir(pids)
        self.modules(test_hang=HANG, test_pass=PASS)
        t0 = time.time()
        r = subprocess.run([BIN_TEST, "-s", self.dir, "-j", "2", "--timeout", "2"], env=dict(self.env, PIDS=pids),
                           capture_output=True, text=True, timeout=30)
        self.assertLess(time.time() - t0, 15, "the hung module held the run")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertEqual(self.summary(r), ("Ran 4 tests", "FAILED (errors=1, skipped=1)"))
        self.assertIn("ERROR: test_hang (its worker passed the 2 s limit (--timeout))", r.stderr)
        started = [int(x) for name in os.listdir(pids) for x in name.split("-")]
        self.assertEqual(len(started), 2, "the hanging test never started")
        deadline = time.time() + 5
        while any(alive(pid) for pid in started) and time.time() < deadline: time.sleep(0.05)
        self.assertEqual([pid for pid in started if alive(pid)], [])

    def test_every_run_but_an_asked_for_serial_one_has_the_time_limit(self):
        """On a 2-core machine half the cores is one worker: that default run keeps the limit, only -j 1 asked for
        (or modules) is unittest itself, and refuses --timeout rather than ignore it."""
        runner = load_runner()
        with mock.patch.object(runner.os, "cpu_count", return_value=2):
            a = runner.parse([])
        self.assertEqual((a.j, a.serial, a.timeout), (1, False, 180))
        self.assertEqual(runner.parse(["--timeout", "0"]).timeout, 0)
        self.assertTrue(runner.parse(["-j", "1"]).serial)
        self.assertTrue(runner.parse(["tests.test_x"]).serial)
        for args in (["-j", "1", "--timeout", "30"], ["tests.test_x", "--timeout", "30"]):
            with self.subTest(args=args), mock.patch("sys.stderr"), self.assertRaises(SystemExit) as e:
                runner.parse(args)
            self.assertEqual(e.exception.code, 2)

    def test_unittest_options_reach_every_module(self):
        self.modules(test_one=PASS, test_two=FAIL)
        r = self.run_test("-j", "2", "-v", "-k", "test_a", "-k", "test_ok")
        self.assertEqual((r.returncode, self.summary(r)), (0, ("Ran 2 tests", "OK")), r.stderr)
        self.assertIn("test_a (test_one.P.test_a) ... ok", r.stderr)
        self.assertIn("test_ok (test_two.F.test_ok) ... ok", r.stderr)

    def test_failfast_stops_the_failing_module_and_starts_no_new_one(self):
        """-f: the failing module stops at its first failure, a module already running ends, none starts after."""
        times = self.git_repo()
        # the timings hand out test_fail first, with test_slow beside it (-j 2): test_last waits for a free worker
        with open(times, "w") as f: json.dump({"test_fail": 30, "test_slow": 20, "test_last": 10}, f)
        self.modules(test_fail=MARK + FAIL_TWICE, test_slow=MARK + "import time\ntime.sleep(1)\n" + PASS,
                     test_last=MARK + PASS)
        r = self.run_test("-j", "2", "-f", timeout=30)
        self.assertEqual(r.returncode, 1, r.stderr)
        # test_fail 1 of its 2 (the worker's own -f), test_slow all 3: it was running already
        self.assertEqual(self.summary(r), ("Ran 4 tests", "FAILED (failures=1, skipped=1)"))
        self.assertIn("the first failure", r.stderr)
        self.assertNotIn("the second failure", r.stderr)
        self.assertEqual(sorted(name for name, _ in self.started()), ["test_fail", "test_slow"])

    def test_a_corrupt_timings_file_is_ignored_and_replaced(self):
        times = self.git_repo()
        self.modules(test_one=PASS)
        for text in ("[1, 2]", "not json {", "null", '"a string"', '{"test_one": null}', '{"test_one": "x"}'):
            with self.subTest(text=text):
                with open(times, "w") as f: f.write(text)
                r = self.run_test("-j", "2")
                self.assertEqual((r.returncode, self.summary(r)), (0, ("Ran 3 tests", "OK (skipped=1)")), r.stderr)
                with open(times) as f: self.assertEqual(list(json.load(f)), ["test_one"])

    def test_no_timings_file_without_git(self):
        runner = load_runner()
        empty = os.path.join(self.tmp, "no-git-here")
        os.mkdir(empty)
        with mock.patch.dict(os.environ, {"PATH": empty}):
            self.assertIsNone(runner.times_file(self.dir))

    def test_durations_come_as_one_list(self):
        self.modules(test_one=PASS, test_two=PASS)
        r = self.run_test("-j", "2", "--durations", "3", "-v")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr.count("Slowest test durations"), 1)
        block = r.stderr.split("Slowest test durations\n")[1].split("\n\n")[0].splitlines()[1:]
        self.assertEqual(len(block), 3, r.stderr)

    def test_no_test_matched_is_not_a_pass(self):
        self.modules(test_one=PASS)
        r = self.run_test("-j", "2", "-k", "nothing_matches")
        self.assertEqual((r.returncode, self.summary(r)), (5, ("Ran 0 tests", "NO TESTS RAN")), r.stderr)

    def test_module_arguments_run_as_one_serial_run(self):
        """bin/test tests.<module>: unittest itself, in one process, as before the runner."""
        r = subprocess.run([BIN_TEST, "tests.test_runner.Runner.test_no_test_matched_is_not_a_pass", "-j", "4"],
                           env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual((r.returncode, self.summary(r)), (0, ("Ran 1 test", "OK")), r.stderr)

    def test_a_wrong_option_is_refused(self):
        for args in (["-j", "0"], ["-j", "x"], ["-p", "x*.py"], ["--timeout", "-1"]):
            r = self.run_test(*args)
            self.assertEqual(r.returncode, 2, args)
            self.assertIn("usage: bin/test", r.stderr)

    def test_ctrl_c_and_sigterm_stop_every_worker_and_its_children(self):
        for sig, code in ((signal.SIGINT, 130), (signal.SIGTERM, 143)):
            with self.subTest(sig=sig.name):
                pids = os.path.join(self.tmp, "pids-" + sig.name)
                os.mkdir(pids)
                self.modules(test_one=HANG, test_two=HANG, test_pass=PASS)
                p = subprocess.Popen([BIN_TEST, "-s", self.dir, "-j", "3"], env=dict(self.env, PIDS=pids),
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                     start_new_session=True)
                deadline = time.time() + 30
                while len(os.listdir(pids)) < 2 and time.time() < deadline and p.poll() is None: time.sleep(0.05)
                started = [int(x) for name in os.listdir(pids) for x in name.split("-")]
                self.assertEqual(len(started), 4, "the hanging tests never started")
                # Ctrl-C sends SIGINT to the foreground group: the runner's, the workers run in their own. bin/ci's
                # trap sends SIGTERM to the runner alone: it must reach the workers itself
                if sig == signal.SIGINT: os.killpg(p.pid, sig)
                else: os.kill(p.pid, sig)
                out, err = p.communicate(timeout=30)
                self.assertEqual(p.returncode, code, err)
                deadline = time.time() + 5
                while any(alive(pid) for pid in started) and time.time() < deadline: time.sleep(0.05)
                self.assertEqual([pid for pid in started if alive(pid)], [])
                self.assertIn("interrupted", err)

    def test_the_slowest_module_of_the_last_run_starts_first(self):
        """The runner keeps each module's time in the git dir; the next run hands out the slowest first. -j 2 runs
        two of the three at once: the third starts when one of them ends."""
        self.git_repo()
        # with no timings, the largest file goes first: the slow module is the smallest
        self.modules(test_aaa=MARK + PASS + "#" * 2000, test_bbb=MARK + PASS + "#" * 1000,
                     test_zzz=MARK + "import time\ntime.sleep(1)\n" + PASS)
        started = lambda: [name for name, _ in self.started()]
        r = self.run_test("-j", "2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(started()[2], "test_zzz")   # no timings yet: by size, last
        r = self.run_test("-j", "2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("test_zzz", started()[:2])


if __name__ == "__main__":
    unittest.main()
