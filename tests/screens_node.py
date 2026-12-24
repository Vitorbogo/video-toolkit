"""What the `screens` tests that run in Node share (tests/test_screens_chat.py, tests/test_screens_code.py): whether
this Node can, the two content boxes, and the call. Imports nothing outside the standard library."""
import json, os, subprocess

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
STYLE = os.path.join(ROOT, "presets", "illustration", "styles", "screens")
VERTICAL = {"w": 882, "h": 850, "margin": 30, "duration": 20}
WIDE = {"w": 1392, "h": 1080, "margin": 48, "duration": 20}
NODE = "22.18"  # the first of the 22 line to run a .ts file as it is (of the 23 line: 23.6)
NEEDS = f"needs a working Node {NODE}+ (README: Requirements)"


def node_reads_types():
    """Asked of Node itself. On GitHub these tests run or fail, never skip."""
    if os.environ.get("GITHUB_ACTIONS"):
        return True
    try:
        r = subprocess.run(["node", "-p", "process.features.typescript"], capture_output=True, text=True)
    except OSError:
        return False
    return r.returncode == 0 and r.stdout.strip() in ("strip", "transform")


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
