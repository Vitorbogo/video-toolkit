"""bin/py runs the project's Python from any checkout (a git worktree has no .venv/ of its own) and never the system
python3; bin/test runs the suite through it. The cases share a temp repo holding a copy of bin/ and a worktree of it;
each puts a stub python, which prints where it lives and its arguments, in the .venv/ it needs.

    bin/test tests.test_bin_py
"""
import os, shutil, subprocess, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STUB = '#!/bin/sh\necho "{tag} $*"\n'


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f: f.write(text)
    os.chmod(path, 0o755)


@unittest.skipUnless(shutil.which("git"), "needs git")
class BinPy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.tmp)
        cls.main = os.path.join(cls.tmp, "main")
        shutil.copytree(os.path.join(ROOT, "bin"), os.path.join(cls.main, "bin"))
        # the system python, should bin/py ever fall back to it: leaves a mark
        cls.mark = os.path.join(cls.tmp, "system-python-ran")
        sysbin = os.path.join(cls.tmp, "sysbin")
        for name in ("python", "python3"):
            write(os.path.join(sysbin, name), f'#!/bin/sh\ntouch "{cls.mark}"\n')
        # no GIT_* from an enclosing git (a hook running the suite): the temp repo is its own
        cls.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        cls.env["PATH"] = sysbin + os.pathsep + cls.env["PATH"]
        git = lambda *args: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cls.main,
                                           env=cls.env, check=True, capture_output=True)
        git("init", "-q")
        git("add", "bin")
        git("commit", "-qm", "bin")
        cls.tree = os.path.join(cls.tmp, "tree")
        git("worktree", "add", "-q", cls.tree)

    def setUp(self):
        self.env = dict(self.env)
        for d in (self.main, self.tree):  # what a case adds to the checkouts goes with it
            self.addCleanup(shutil.rmtree, os.path.join(d, ".venv"), ignore_errors=True)
        self.addCleanup(shutil.rmtree, os.path.join(self.tree, "src"), ignore_errors=True)
        self.addCleanup(lambda: os.path.exists(self.mark) and os.remove(self.mark))

    def run_in(self, cwd, *cmd):
        return subprocess.run(list(cmd), cwd=cwd, env=self.env, capture_output=True, text=True)

    def test_a_worktree_runs_the_main_checkouts_venv(self):
        write(os.path.join(self.main, ".venv", "bin", "python"), STUB.format(tag="main"))
        tree = self.tree
        r = self.run_in(tree, "bin/py", "src/vtk/x.py", "--name", "a b")
        self.assertEqual((r.returncode, r.stdout), (0, "main src/vtk/x.py --name a b\n"), r.stderr)
        r = self.run_in(os.path.join(tree, "bin"), "./py", "-V")   # from another folder of the checkout
        self.assertEqual(r.stdout, "main -V\n")

    def test_a_worktrees_own_venv_comes_first(self):
        write(os.path.join(self.main, ".venv", "bin", "python"), STUB.format(tag="main"))
        tree = self.tree
        write(os.path.join(tree, ".venv", "bin", "python"), STUB.format(tag="own"))
        self.assertEqual(self.run_in(tree, "bin/py", "-V").stdout, "own -V\n")

    def test_an_exported_cdpath_does_not_move_the_checkout(self):
        """With CDPATH set, `cd bin/..` may land in a CDPATH folder that has a bin/ and print its path."""
        write(os.path.join(self.main, ".venv", "bin", "python"), STUB.format(tag="main"))
        tree = self.tree
        decoy = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, decoy)
        os.makedirs(os.path.join(decoy, "bin"))
        self.env["CDPATH"] = decoy
        self.assertEqual(self.run_in(tree, "bin/py", "-V").stdout, "main -V\n")
        self.assertEqual(self.run_in(tree, "bin/test").stdout, "main tests/runner.py\n")

    def test_outside_git_its_own_venv(self):
        plain = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, plain)
        shutil.copytree(os.path.join(self.main, "bin"), os.path.join(plain, "bin"))
        write(os.path.join(plain, ".venv", "bin", "python"), STUB.format(tag="own"))
        self.assertEqual(self.run_in(plain, "bin/py", "-V").stdout, "own -V\n")

    def test_no_venv_anywhere_refuses_with_the_install_line(self):
        r = self.run_in(self.tree, "bin/py", "-V")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "")
        self.assertIn("python3 -m venv .venv && .venv/bin/pip install -r requirements.txt", r.stderr)
        self.assertFalse(os.path.exists(self.mark), "the system python ran")

    def test_bin_test_runs_the_runner_from_the_checkout_root(self):
        """What the runner does with its arguments: tests/test_runner.py."""
        write(os.path.join(self.main, ".venv", "bin", "python"), STUB.format(tag="py"))
        tree = self.tree
        os.makedirs(os.path.join(tree, "src"))
        run = lambda *a: self.run_in(os.path.join(tree, "src"), "../bin/test", *a).stdout
        self.assertEqual(run(), "py tests/runner.py\n")
        self.assertEqual(run("-j", "1", "-k", "a b"), "py tests/runner.py -j 1 -k a b\n")


if __name__ == "__main__":
    unittest.main()
