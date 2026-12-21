"""bin/py runs the project's Python from any checkout (a git worktree has no .venv/ of its own) and never the system
python3; bin/test runs the suite through it. Each case copies bin/ into a temp repo whose .venv/ holds a stub python
that prints where it lives and its arguments.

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
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.main = os.path.join(self.tmp, "main")
        shutil.copytree(os.path.join(ROOT, "bin"), os.path.join(self.main, "bin"))
        # the system python, should bin/py ever fall back to it: leaves a mark
        self.mark = os.path.join(self.tmp, "system-python-ran")
        sysbin = os.path.join(self.tmp, "sysbin")
        for name in ("python", "python3"):
            write(os.path.join(sysbin, name), f'#!/bin/sh\ntouch "{self.mark}"\n')
        # no GIT_* from an enclosing git (a hook running the suite): the temp repo is its own
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env["PATH"] = sysbin + os.pathsep + self.env["PATH"]

    def git(self, *args, cwd=None):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd or self.main,
                       env=self.env, check=True, capture_output=True)

    def repo_with_worktree(self):
        self.git("init", "-q")
        self.git("add", "bin")
        self.git("commit", "-qm", "bin")
        tree = os.path.join(self.tmp, "tree")
        self.git("worktree", "add", "-q", tree)
        return tree

    def run_in(self, cwd, *cmd):
        return subprocess.run(list(cmd), cwd=cwd, env=self.env, capture_output=True, text=True)

    def test_a_worktree_runs_the_main_checkouts_venv(self):
        write(os.path.join(self.main, ".venv", "bin", "python"), STUB.format(tag="main"))
        tree = self.repo_with_worktree()
        r = self.run_in(tree, "bin/py", "src/vtk/x.py", "--name", "a b")
        self.assertEqual((r.returncode, r.stdout), (0, "main src/vtk/x.py --name a b\n"), r.stderr)
        r = self.run_in(os.path.join(tree, "bin"), "./py", "-V")   # from another folder of the checkout
        self.assertEqual(r.stdout, "main -V\n")

    def test_a_worktrees_own_venv_comes_first(self):
        write(os.path.join(self.main, ".venv", "bin", "python"), STUB.format(tag="main"))
        tree = self.repo_with_worktree()
        write(os.path.join(tree, ".venv", "bin", "python"), STUB.format(tag="own"))
        self.assertEqual(self.run_in(tree, "bin/py", "-V").stdout, "own -V\n")

    def test_an_exported_cdpath_does_not_move_the_checkout(self):
        """With CDPATH set, `cd bin/..` may land in a CDPATH folder that has a bin/ and print its path."""
        write(os.path.join(self.main, ".venv", "bin", "python"), STUB.format(tag="main"))
        tree = self.repo_with_worktree()
        decoy = os.path.join(self.tmp, "decoy")
        os.makedirs(os.path.join(decoy, "bin"))
        self.env["CDPATH"] = decoy
        self.assertEqual(self.run_in(tree, "bin/py", "-V").stdout, "main -V\n")
        self.assertEqual(self.run_in(tree, "bin/test").stdout, "main -m unittest discover tests\n")

    def test_outside_git_its_own_venv(self):
        write(os.path.join(self.main, ".venv", "bin", "python"), STUB.format(tag="own"))
        self.assertEqual(self.run_in(self.main, "bin/py", "-V").stdout, "own -V\n")

    def test_no_venv_anywhere_refuses_with_the_install_line(self):
        tree = self.repo_with_worktree()
        r = self.run_in(tree, "bin/py", "-V")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "")
        self.assertIn("python3 -m venv .venv && .venv/bin/pip install -r requirements.txt", r.stderr)
        self.assertFalse(os.path.exists(self.mark), "the system python ran")

    def test_bin_test_discovers_or_runs_the_modules_given(self):
        write(os.path.join(self.main, ".venv", "bin", "python"), STUB.format(tag="py"))
        tree = self.repo_with_worktree()
        os.makedirs(os.path.join(tree, "src"))
        run = lambda *a: self.run_in(os.path.join(tree, "src"), "../bin/test", *a).stdout
        self.assertEqual(run(), "py -m unittest discover tests\n")
        self.assertEqual(run("-v", "-k", "caption"), "py -m unittest discover tests -v -k caption\n")
        self.assertEqual(run("tests.test_render", "-v"), "py -m unittest tests.test_render -v\n")


if __name__ == "__main__":
    unittest.main()
