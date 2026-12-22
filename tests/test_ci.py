"""bin/ci (the local CI: the suite on the checkout, or --merged once on HEAD merged with origin/main, then --e2e)
and the pre-push hook that runs it (.githooks/pre-push). Each case builds a temp repo with a bare "origin", the real
bin/ci and hook, and a stub bin/test that fails when the checkout holds a file named "red", or both "a" and "b" (two
changes green apart, red together), and logs where it ran, with what and at which niceness.

    bin/test tests.test_ci
"""
import os, shutil, signal, subprocess, tempfile, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STUB = r"""#!/bin/sh
cd "$(dirname "$0")/.." || exit 1
echo "$PWD|$VTK_E2E|$*|$(ls | tr '\n' ' ')|$(ps -o nice= -p $$ | tr -d ' ')" >> "$CI_CALLS"
if [ -f a ] && [ -f b ] && [ -n "$CI_HANG" ]; then touch "$CI_HANG"; sleep 60; fi
if [ -f red ] || { [ -f a ] && [ -f b ]; }; then
  printf 'FAIL: test_x (tests.test_x.X)\n----\nRan 3 tests in 0.001s\n\nFAILED (failures=1)\n' >&2; exit 1
fi
printf 'Ran 3 tests in 0.001s\n\nOK (skipped=1)\n' >&2
"""
# git, wrapped for wrap_git(): logs each call and its niceness, and can signal its parent (bin/ci) from the cleanup's
# `git worktree remove`, as a Ctrl-C reaching bin/ci a moment late would
GIT = r"""#!/bin/sh
echo "$*|$(ps -o nice= -p $$ | tr -d ' ')" >> "$CI_GIT_CALLS"
if [ "$1 $2" = "worktree remove" ] && [ -n "$CI_GIT_SIGNAL" ]; then kill -"$CI_GIT_SIGNAL" $PPID; fi
exec %s "$@"
"""


@unittest.skipUnless(shutil.which("git"), "needs git")
class Ci(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.scratch = os.path.join(self.tmp, "scratch")   # bin/ci's TMPDIR: its worktree goes here
        os.mkdir(self.scratch)
        self.calls = os.path.join(self.tmp, "calls")
        # no GIT_* from an enclosing git (a hook running the suite), no user or system git config
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", TMPDIR=self.scratch,
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                        GIT_COMMITTER_EMAIL="t@t", CI_CALLS=self.calls)
        self.origin = os.path.join(self.tmp, "origin.git")
        self.git("init", "-q", "--bare", "-b", "main", self.origin, cwd=self.tmp)
        self.repo = os.path.join(self.tmp, "repo")
        self.git("init", "-q", "-b", "main", self.repo, cwd=self.tmp)
        os.makedirs(os.path.join(self.repo, "bin"))
        os.makedirs(os.path.join(self.repo, ".githooks"))
        shutil.copy2(os.path.join(ROOT, "bin", "ci"), os.path.join(self.repo, "bin", "ci"))
        shutil.copy2(os.path.join(ROOT, ".githooks", "pre-push"), os.path.join(self.repo, ".githooks", "pre-push"))
        self.write("bin/test", STUB, mode=0o755)
        self.commit("tooling", "bin", ".githooks")
        self.git("remote", "add", "origin", self.origin)
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin")
        self.git("checkout", "-q", "-b", "feature")

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.repo, env=self.env, check=True,
                              capture_output=True, text=True).stdout

    def write(self, rel, text="x\n", mode=None, repo=None):
        path = os.path.join(repo or self.repo, rel)
        with open(path, "w") as f: f.write(text)
        if mode: os.chmod(path, mode)

    def commit(self, msg, *paths, repo=None):
        self.git("add", *paths, cwd=repo)
        self.git("commit", "-qm", msg, cwd=repo)

    def advance_main(self, name, text="x\n"):
        """Another clone pushes a commit to origin's main: this repo's origin/main is stale until a fetch."""
        other = os.path.join(self.tmp, "other")
        if not os.path.isdir(other):
            self.git("clone", "-q", self.origin, other, cwd=self.tmp)
        self.git("pull", "-q", cwd=other)
        self.write(name, text, repo=other)
        self.commit("main: " + name, name, repo=other)
        self.git("push", "-q", "origin", "main", cwd=other)

    def ci(self, *args):
        return subprocess.run(["bin/ci", *args], cwd=self.repo, env=self.env, capture_output=True, text=True,
                              timeout=60)

    def wrap_git(self):
        """bin/ci's git goes through GIT; returns the file its calls go to."""
        wrapped = os.path.join(self.tmp, "wrapped")
        os.mkdir(wrapped)
        self.write("git", GIT % shutil.which("git"), mode=0o755, repo=wrapped)
        self.env.update(PATH=wrapped + os.pathsep + self.env["PATH"], CI_GIT_CALLS=os.path.join(self.tmp, "git"))
        return self.env["CI_GIT_CALLS"]

    def runs(self):
        """Each bin/test run: (the checkout it ran in, VTK_E2E, its arguments, its top-level files, its niceness)."""
        if not os.path.exists(self.calls): return []
        with open(self.calls) as f:
            return [tuple(line.rstrip("\n").split("|")) for line in f]

    def assertNothingLeft(self, branches=("feature", "main")):
        worktrees = [l for l in self.git("worktree", "list", "--porcelain").splitlines() if l.startswith("worktree ")]
        self.assertEqual(worktrees, ["worktree " + self.repo])
        self.assertEqual(sorted(self.git("branch", "--format=%(refname:short)").split()), sorted(branches))
        self.assertEqual(self.git("stash", "list"), "")
        self.assertEqual(os.listdir(self.scratch), [])
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD").strip(), "feature")

    # bin/ci

    def test_a_green_suite_passes_with_one_line(self):
        r = self.ci()
        self.assertEqual((r.returncode, r.stdout), (0, "suite: 3 OK (skipped=1)\n"), r.stderr)
        self.assertEqual([run[0] for run in self.runs()], [self.repo])

    def test_a_failing_test_fails_naming_the_stage_the_test_and_the_log(self):
        self.write("red")   # uncommitted: without --merged the suite tests the checkout as it is
        r = self.ci("--e2e")
        self.assertEqual(r.returncode, 1)
        lines = r.stdout.splitlines()
        self.assertEqual(lines[:2], ["suite: 3 FAILED (failures=1)", "  FAIL: test_x (tests.test_x.X)"])
        self.assertTrue(lines[2].startswith("  log: ") and os.path.isfile(lines[2][7:]), r.stdout)
        self.assertNotIn("e2e", r.stdout)   # stops at the first stage that fails
        self.assertEqual(len(self.runs()), 1)

    def test_the_suites_run_under_nice(self):
        own = os.getpriority(os.PRIO_PROCESS, 0)
        if own >= 19: self.skipTest("already at the lowest priority")
        self.write("a"); self.commit("feature: a", "a")
        self.advance_main("c")
        calls = self.wrap_git()
        for args in ((), ("--merged",), ("--e2e",)):
            self.ci(*args)
        self.assertEqual(len(self.runs()), 4)
        for run in self.runs():
            self.assertGreater(int(run[4]), own, run)
        with open(calls) as f: gits = [line.rstrip("\n").rsplit("|", 1) for line in f]
        self.assertTrue({"fetch", "merge"} <= {word for args, _ in gits for word in args.split()}, gits)
        for args, nice in gits:   # only the suites: the fetch and merge hold the push up
            self.assertEqual(int(nice), own, args)

    def test_merged_runs_the_suite_once_on_head_merged_with_the_fetched_main(self):
        self.write("a"); self.commit("feature: a", "a")
        self.advance_main("c")
        r = self.ci("--merged")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout, "merged with origin/main: 3 OK (skipped=1)\n")
        [merged] = self.runs()
        self.assertNotEqual(merged[0], self.repo)
        self.assertIn("a", merged[3].split()); self.assertIn("c", merged[3].split())   # both sides
        self.assertNothingLeft()

    def test_green_alone_red_once_merged_fails_the_merged_stage(self):
        self.write("a"); self.commit("feature: a", "a")
        self.advance_main("b")
        r = self.ci("--merged")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines()[:2], ["merged with origin/main: 3 FAILED (failures=1)",
                                                     "  FAIL: test_x (tests.test_x.X)"])
        self.assertEqual(len(self.runs()), 1)
        self.assertNothingLeft()

    def test_a_conflict_with_main_fails_the_merged_stage_and_names_the_file(self):
        self.write("f", "feature\n"); self.commit("feature: f", "f")
        self.advance_main("f", "main\n")
        r = self.ci("--merged")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines()[:2], ["merged with origin/main: FAILED (git merge failed)",
                                                     "  conflict: f"])
        self.assertEqual(self.runs(), [])
        self.assertNothingLeft()

    def test_head_already_on_main_and_nothing_uncommitted_runs_the_suite_once_in_the_checkout(self):
        main = self.git("rev-parse", "--short", "origin/main").strip()
        r = self.ci("--merged")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout, "suite (HEAD contains origin/main %s): 3 OK (skipped=1)\n" % main)
        self.assertEqual([run[0] for run in self.runs()], [self.repo])
        self.assertNothingLeft()

    def test_uncommitted_changes_are_not_tested_and_the_stage_says_so(self):
        """HEAD holds a failing file the checkout has deleted, and the checkout holds one HEAD lacks: the suite runs
        once, on the committed tree merged with main, and fails on the committed file only."""
        self.write("red"); self.commit("feature: red", "red")
        os.remove(os.path.join(self.repo, "red"))
        self.write("a"); self.write("b")   # red together, but never committed
        r = self.ci("--merged")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines()[0],
                         "merged with origin/main (uncommitted changes not tested): 3 FAILED (failures=1)")
        [merged] = self.runs()
        self.assertEqual((merged[0] != self.repo, sorted(merged[3].split())), (True, ["bin", "red"]))
        self.assertFalse(os.path.exists(os.path.join(self.repo, "red")))   # the checkout untouched
        self.assertNothingLeft()

    def test_uncommitted_changes_on_head_that_contains_main_still_go_to_a_clean_tree(self):
        self.write("red")   # uncommitted
        r = self.ci("--merged")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout, "merged with origin/main (uncommitted changes not tested): 3 OK (skipped=1)\n")
        [merged] = self.runs()
        self.assertNotEqual(merged[0], self.repo)
        self.assertNothingLeft()

    def test_ctrl_c_during_the_merged_suite_leaves_nothing_behind(self):
        hang = os.path.join(self.tmp, "hanging")
        self.env["CI_HANG"] = hang
        self.write("a"); self.commit("feature: a", "a")
        self.advance_main("b")
        p = subprocess.Popen(["bin/ci", "--merged"], cwd=self.repo, env=self.env, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, start_new_session=True)
        deadline = time.time() + 30
        while not os.path.exists(hang) and time.time() < deadline and p.poll() is None: time.sleep(0.05)
        self.assertTrue(os.path.exists(hang), "the merged suite never started")
        self.assertTrue(os.listdir(self.scratch))   # the temporary worktree exists while the suite runs
        os.killpg(p.pid, signal.SIGINT)   # what Ctrl-C does: SIGINT to the whole foreground group
        out, err = p.communicate(timeout=30)
        self.assertEqual(p.returncode, 130, out + err)
        self.assertNothingLeft()

    def test_a_signal_during_the_cleanup_waits_for_it(self):
        """Ctrl-C or TERM reaching bin/ci while it removes its worktree (after its suite, killed first, has failed the
        stage): the cleanup still ends, and the exit status says bin/ci was interrupted."""
        self.write("a"); self.commit("feature: a", "a")
        self.advance_main("c")
        self.wrap_git()
        for signame, status in (("INT", 130), ("TERM", 143)):
            self.env["CI_GIT_SIGNAL"] = signame
            r = self.ci("--merged")
            self.assertEqual(r.returncode, status, signame + ": " + r.stdout + r.stderr)
            self.assertNothingLeft()

    def test_a_worktree_left_by_a_killed_run_is_swept_by_the_next(self):
        """SIGKILL skips the EXIT trap. The next bin/ci removes that vtk-ci.* worktree, and only that one: not one
        whose bin/ci still runs, nor one with the same name outside its temp dir."""
        hang = os.path.join(self.tmp, "hanging")
        self.env["CI_HANG"] = hang
        self.write("a"); self.commit("feature: a", "a")
        self.advance_main("b")
        p = subprocess.Popen(["bin/ci", "--merged"], cwd=self.repo, env=self.env, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        deadline = time.time() + 30
        while not os.path.exists(hang) and time.time() < deadline and p.poll() is None: time.sleep(0.05)
        self.assertTrue(os.path.exists(hang), "the merged suite never started")
        # bin/ci first: killpg reaches the group one process at a time, and a bin/ci that outlives its killed suite
        # by a moment, under load, cleans up as after a failure
        os.kill(p.pid, signal.SIGKILL); p.wait(timeout=30)
        os.killpg(p.pid, signal.SIGKILL)   # its suite, still sleeping
        [stale] = os.listdir(self.scratch)
        alive = os.path.join(self.scratch, "vtk-ci.alive1")   # its bin/ci (this test's process) still runs
        elsewhere = os.path.join(self.tmp, "vtk-ci.other1")   # not in bin/ci's temp dir
        for d, pid in ((alive, os.getpid()), (elsewhere, 999999)):
            os.mkdir(d)
            self.write("pid", "%d\n" % pid, repo=d)
            self.git("worktree", "add", "-q", "--detach", os.path.join(d, "tree"), "main")
        del self.env["CI_HANG"]
        r = self.ci()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sorted(os.listdir(self.scratch)), ["vtk-ci.alive1"])
        listed = self.git("worktree", "list", "--porcelain")
        self.assertNotIn(stale, listed)
        self.assertIn(alive, listed); self.assertIn(elsewhere, listed)
        for d in (alive, elsewhere):
            self.git("worktree", "remove", "--force", os.path.join(d, "tree")); shutil.rmtree(d)
        self.assertNothingLeft()

    def test_e2e_runs_the_long_flow_after_the_suite(self):
        r = self.ci("--e2e")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout, "suite: 3 OK (skipped=1)\ne2e: 3 OK (skipped=1)\n")
        self.assertEqual([run[1:3] for run in self.runs()], [("", ""), ("1", "tests.test_e2e_long tests.test_e2e_derive")])

    def test_an_unknown_option_is_refused(self):
        r = self.ci("--merge")
        self.assertEqual((r.returncode, r.stdout), (2, ""))
        self.assertIn("usage: bin/ci", r.stderr)

    # the pre-push hook, enabled in the temp repo only

    def push(self, *args):
        self.git("config", "core.hooksPath", ".githooks")
        return subprocess.run(["git", "push", *args], cwd=self.repo, env=self.env, capture_output=True, text=True,
                              timeout=60)

    def remote_sha(self, branch):
        return self.git("ls-remote", self.origin, "refs/heads/" + branch).split("\t")[0]

    def test_the_hook_refuses_a_push_to_main(self):
        self.git("checkout", "-q", "main")
        self.write("c"); self.commit("main: c", "c")
        before = self.remote_sha("main")
        r = self.push("origin", "main")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no push to main", r.stderr)
        self.assertEqual(self.remote_sha("main"), before)
        self.assertEqual(self.runs(), [])
        r = self.push("origin", "HEAD:refs/heads/main")   # main under another spelling
        self.assertNotEqual(r.returncode, 0)

    def test_the_hook_refuses_a_push_with_a_failing_test(self):
        self.write("red"); self.commit("feature: red", "red")
        r = self.push("-u", "origin", "feature")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("suite (HEAD contains origin/main", r.stdout + r.stderr)
        self.assertIn("): 3 FAILED (failures=1)", r.stdout + r.stderr)
        self.assertEqual(self.remote_sha("feature"), "")

    def test_the_hook_refuses_a_branch_red_once_merged(self):
        self.write("a"); self.commit("feature: a", "a")
        self.advance_main("b")
        r = self.push("origin", "HEAD:feature")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("merged with origin/main: 3 FAILED", r.stdout + r.stderr)
        self.assertEqual(self.remote_sha("feature"), "")
        self.assertNothingLeft()

    def test_the_hook_refuses_a_branch_red_once_merged_pushed_from_a_linked_worktree(self):
        """git gives a hook run from a linked worktree GIT_DIR=<repo>/.git/worktrees/<name>: bin/ci must not let it
        point its merge at the pushing worktree (that merge is "Already up to date" and tests plain origin/main)."""
        wt = os.path.join(self.tmp, "wt")
        self.git("worktree", "add", "-q", "-b", "side", wt, "main")
        self.write("a", repo=wt); self.commit("side: a", "a", repo=wt)
        self.advance_main("b")
        self.git("config", "core.hooksPath", ".githooks")
        r = subprocess.run(["git", "push", "origin", "HEAD:side"], cwd=wt, env=self.env, capture_output=True,
                           text=True, timeout=60)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("merged with origin/main: 3 FAILED", r.stdout + r.stderr)
        self.assertEqual(self.remote_sha("side"), "")
        [run] = self.runs()
        merged = run[3].split()
        self.assertIn("a", merged); self.assertIn("b", merged)   # the merged tree had both sides
        self.git("worktree", "remove", wt)
        self.assertNothingLeft(branches=("feature", "main", "side"))

    def test_the_hook_lets_a_green_branch_through(self):
        self.write("a"); self.commit("feature: a", "a")
        self.advance_main("c")
        r = self.push("-u", "origin", "feature")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.remote_sha("feature"), self.git("rev-parse", "HEAD").strip())
        self.assertEqual(len(self.runs()), 1)   # once, on the merge
        self.assertNothingLeft()

    def test_the_hook_refuses_a_branch_that_is_not_head(self):
        self.git("branch", "other", "main")
        self.write("a"); self.commit("feature: a", "a")
        r = self.push("origin", "other")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not this checkout's HEAD", r.stderr)
        self.assertEqual(self.runs(), [])


if __name__ == "__main__":
    unittest.main()
