"""src/vtk/models.py: where models/ and .cache/ are. A git worktree of the repo (an agent's, under .claude/worktrees/) has no
models/ of its own (ignored by git, 644 MB) and uses the main checkout's.

    bin/test tests.test_models
"""
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from vtk import models


class Folder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.main = os.path.join(self.tmp.name, "main")
        os.makedirs(os.path.join(self.main, ".git", "worktrees", "agent-x"))
        self.wt = os.path.join(self.main, ".claude", "worktrees", "agent-x")
        os.makedirs(self.wt)
        self.checkout(self.main)
        with open(os.path.join(self.wt, ".git"), "w") as f:
            f.write(f"gitdir: {os.path.join(self.main, '.git', 'worktrees', 'agent-x')}\n")

    def checkout(self, root):
        """A file every checkout of this repo has."""
        os.makedirs(os.path.join(root, "src", "vtk"))
        open(os.path.join(root, "src", "vtk", "models.py"), "w").close()

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_main_checkout_uses_its_own(self):
        self.assertEqual(models.folder(self.main), os.path.join(self.main, "models"))

    def test_a_worktree_without_models_uses_the_main_checkouts(self):
        os.makedirs(os.path.join(self.main, "models"))
        self.assertEqual(models.folder(self.wt), os.path.join(self.main, "models"))

    def test_a_worktree_with_its_own_models_keeps_them(self):
        os.makedirs(os.path.join(self.main, "models"))
        os.makedirs(os.path.join(self.wt, "models"))
        self.assertEqual(models.folder(self.wt), os.path.join(self.wt, "models"))

    def test_a_relative_gitdir_resolves_from_the_worktree(self):
        os.makedirs(os.path.join(self.main, "models"))
        with open(os.path.join(self.wt, ".git"), "w") as f:
            f.write("gitdir: ../../../.git/worktrees/agent-x\n")
        self.assertEqual(os.path.realpath(models.folder(self.wt)), os.path.realpath(os.path.join(self.main, "models")))

    def test_nothing_anywhere_names_its_own_folder(self):
        # the error message then points at the place to download into
        self.assertEqual(models.folder(self.wt), os.path.join(self.wt, "models"))

    def test_no_git_at_all(self):
        bare = os.path.join(self.tmp.name, "unzipped")
        os.makedirs(bare)
        self.assertEqual(models.folder(bare), os.path.join(bare, "models"))
        self.assertEqual(models.cache(bare), os.path.join(bare, ".cache"))

    def test_every_worktree_shares_the_main_checkouts_cache(self):
        os.makedirs(os.path.join(self.wt, ".cache"))
        for root in (self.main, self.wt):
            self.assertEqual(models.cache(root), os.path.join(self.main, ".cache"))

    def test_a_gitdir_that_leads_to_no_checkout_of_this_repo_keeps_its_own_cache(self):
        other = os.path.join(self.tmp.name, "other")
        os.makedirs(os.path.join(other, ".git", "modules", "toolkit"))
        os.makedirs(os.path.join(self.tmp.name, "toolkit.git", "worktrees", "agent-x"))
        for name, gitdir in (("a submodule", os.path.join(other, ".git", "modules", "toolkit")),
                             ("a bare repo's worktree", os.path.join(self.tmp.name, "toolkit.git", "worktrees", "agent-x")),
                             ("the main checkout moved", os.path.join(self.tmp.name, "gone", ".git", "worktrees", "agent-x"))):
            with self.subTest(name):
                with open(os.path.join(self.wt, ".git"), "w") as f:
                    f.write(f"gitdir: {gitdir}\n")
                self.assertEqual(models.cache(self.wt), os.path.join(self.wt, ".cache"))


if __name__ == "__main__":
    unittest.main()
