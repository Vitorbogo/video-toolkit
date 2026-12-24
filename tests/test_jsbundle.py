"""The style bundler (src/vtk/jsbundle.py). With npm and Node faked: the pinned packages installed once with install
scripts off, nothing left behind by a failure, no npm once cached. The pins themselves, read off the lock. With the
packages cached (after the first `illustration.py init` of a bundled style): each bundled style really built offline.

    bin/test tests.test_jsbundle
"""
import contextlib, io, json, os, re, shutil, sys, tempfile, time, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from unittest import mock
from vtk import illustration, jsbundle

CACHED = jsbundle.complete(jsbundle.cache_dir()) and shutil.which("node")


def install(folder, needs=jsbundle.NEEDS):
    for p in needs:
        p = os.path.join(folder, "node_modules", p)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").close()


class Install(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.parent = os.path.join(self.tmp.name, ".cache")
        self.cache = os.path.join(self.parent, "js-x")
        self.calls = []
        self.npm = lambda cwd: install(cwd)
        p = mock.patch.object(jsbundle.subprocess, "run", self.fake_run); p.start(); self.addCleanup(p.stop)
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def fake_run(self, cmd, cwd, env=None, **kw):
        self.calls.append((cmd, env))
        if cmd[0] == "npm":
            self.assertEqual(sorted(os.listdir(cwd)), ["package-lock.json", "package.json"])
            self.npm(cwd)

    def test_installs_the_lock_once_without_install_scripts(self):
        self.assertEqual(jsbundle.ensure(self.cache), self.cache)
        (cmd, _), = self.calls
        self.assertEqual(cmd[:2], ["npm", "ci"])  # ci: the lock exactly, or a failure
        self.assertIn("--ignore-scripts", cmd)
        self.assertIn("--include=dev", cmd)  # NODE_ENV=production leaves esbuild out
        self.assertEqual(os.listdir(self.parent), ["js-x"])
        jsbundle.ensure(self.cache)
        self.assertEqual(len(self.calls), 1)

    def test_a_failed_install_leaves_nothing(self):
        def half(cwd):
            install(cwd, jsbundle.NEEDS[:1])
            raise jsbundle.subprocess.CalledProcessError(1, "npm")
        self.npm = half
        with self.assertRaises(SystemExit) as c:
            jsbundle.ensure(self.cache)
        self.assertIn("internet", str(c.exception))
        self.assertEqual(os.listdir(self.parent), [])

    def test_a_package_missing_after_the_install_is_an_error(self):
        self.npm = lambda cwd: install(cwd, jsbundle.NEEDS[:1])
        with self.assertRaises(SystemExit):
            jsbundle.ensure(self.cache)
        self.assertEqual(os.listdir(self.parent), [])

    def test_an_install_finished_meanwhile_by_another_run_is_used(self):
        def slower(cwd):
            install(cwd)
            install(self.cache)
        self.npm = slower
        self.assertEqual(jsbundle.ensure(self.cache), self.cache)
        self.assertEqual(os.listdir(self.parent), ["js-x"])

    def test_what_a_killed_install_left_goes_with_the_next_one(self):
        for name, age in ((".js-killed", 2 * jsbundle.STALE), (".js-running", 60), (".lucide-x", 2 * jsbundle.STALE)):
            os.makedirs(os.path.join(self.parent, name, "node_modules"))
            os.utime(os.path.join(self.parent, name), (time.time() - age,) * 2)
        jsbundle.ensure(self.cache)
        self.assertEqual(sorted(os.listdir(self.parent)), [".js-running", ".lucide-x", "js-x"])

    def test_another_install_finishing_during_the_clean_up_is_no_error(self):
        os.makedirs(os.path.join(self.parent, ".js-running"))
        getmtime = os.path.getmtime

        def finished(d):
            os.rename(d, os.path.join(self.parent, "js-other"))
            return getmtime(d)
        with mock.patch.object(jsbundle.os.path, "getmtime", finished):
            jsbundle.ensure(self.cache)
        self.assertEqual(sorted(os.listdir(self.parent)), ["js-other", "js-x"])

    def test_an_incomplete_cache_is_rebuilt(self):
        install(self.cache, jsbundle.NEEDS[:1])
        jsbundle.ensure(self.cache)
        self.assertTrue(jsbundle.complete(self.cache))

    def test_no_node(self):
        with mock.patch.object(jsbundle.subprocess, "run", side_effect=FileNotFoundError):
            with self.assertRaises(SystemExit) as c:
                jsbundle.ensure(self.cache)
        self.assertIn("Node 22+", str(c.exception))

    def test_bundling_from_the_cache_runs_only_node(self):
        install(self.cache)
        jsbundle.bundle("a/page.tsx", "b/page.js", self.cache)
        (cmd, env), = self.calls
        self.assertEqual(cmd[:2], ["node", os.path.join(self.cache, "node_modules", "esbuild", "bin", "esbuild")])
        self.assertEqual(env["NODE_PATH"], os.path.join(self.cache, "node_modules"))


class Pins(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(jsbundle.PINS, name), encoding="utf-8") as f:
            return json.load(f)

    def test_exact_versions_with_integrity_from_the_npm_registry(self):
        p, lock = self.read("package.json"), self.read("package-lock.json")["packages"]
        for name, version in {**p["dependencies"], **p["devDependencies"]}.items():
            self.assertRegex(version, r"^\d+\.\d+\.\d+$", name)
            self.assertEqual(lock[f"node_modules/{name}"]["version"], version)
        for path, d in lock.items():
            if path:
                self.assertTrue(d["integrity"].startswith("sha512-"), path)
                self.assertTrue(d["resolved"].startswith("https://registry.npmjs.org/"), path)

    def test_no_remotion_package(self):
        """Its licence is paid for companies above 3 people (#175): neither it nor one of its @remotion/ parts."""
        self.assertNotIn("remotion", json.dumps([self.read("package.json"), self.read("package-lock.json")]).lower())


@unittest.skipUnless(CACHED, "needs Node and the packages in .cache/ (illustration.py init of a bundled style installs them)")
class Built(unittest.TestCase):
    def test_every_bundled_style_builds_offline_without_remotion(self):
        entries = [e for e in map(illustration.page_source, illustration.styles()) if e]
        self.assertTrue(entries)
        dead = {k: "http://127.0.0.1:9" for k in ("http_proxy", "https_proxy", "npm_config_registry")}
        for entry in entries:
            with self.subTest(entry=entry), tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, dead):
                out = jsbundle.bundle(entry, os.path.join(d, "page.js"))
                with open(out, encoding="utf-8") as f:
                    js = f.read()
                self.assertIn("hf-seek", js)
                self.assertNotIn("remotion", js.lower())
                # what esbuild's --define does not reach: window.Math.random(), Math["random"], {random} = Math
                self.assertEqual(re.findall(r"""Math\??\.random|Math\[["'`]random|\brandom\b[^{};]*\}\s*=\s*[\w.]*Math\b""", js), [])
                self.assertIn("@license React", js)  # React's MIT notice travels with the copy in the project


if __name__ == "__main__":
    unittest.main()
