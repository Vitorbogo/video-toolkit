"""What the `screens` tests that run in Node share (tests/test_screens_chat.py, tests/test_screens_code.py): whether
this Node can, the two content boxes, and the call. Imports nothing outside the standard library."""
import json, os, re, shutil, subprocess

TESTS = os.path.dirname(os.path.abspath(__file__))
STYLE = os.path.join(os.path.dirname(TESTS), "presets", "illustration", "styles", "screens")
VERTICAL = {"w": 882, "h": 850, "margin": 30, "duration": 20}
WIDE = {"w": 1392, "h": 1080, "margin": 48, "duration": 20}
NEEDS = "needs Node 22.18+ (README: Requirements)"


def node_reads_types():
    """Node 22.18 is the first to run a .ts file as it is. On GitHub these tests run or fail, never skip."""
    if os.environ.get("GITHUB_ACTIONS"):
        return True
    if not shutil.which("node"):
        return False
    major, minor = map(int, re.match(r"v(\d+)\.(\d+)", subprocess.run(
        ["node", "--version"], capture_output=True, text=True).stdout).groups())
    return (major, minor) >= (22, 18)


def run(script, cases):
    """`cases` through tests/<script>: per case what it answers, or {"refused": the message}."""
    r = subprocess.run(["node", "--disable-warning=ExperimentalWarning", os.path.join(TESTS, script)],
                       input=json.dumps(cases), capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


def example(variant):
    with open(os.path.join(STYLE, "content", variant + ".js"), encoding="utf-8") as f:
        return f.read()
