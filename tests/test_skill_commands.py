"""The commands and edit.json examples an agent copies from the skills and the docs, checked against the code.

- They run the toolkit through `bin/py src/vtk/...` (the suite: `bin/test`), the one spelling: never the system
  `python3`, which lacks the packages, nor `.venv/bin/python`, which a git worktree does not have.
- The skills name a profile file in the video's author's folder, `profile/<author>/...`.
- Every `--flag` named after a `src/vtk/<x>.py` (a code span, or a line of a code block and the indented `#` lines
  under it) is an option of that script (and subcommand), read off its `--help`; a flag that needs another one
  (COMPANIONS) has it in the same command.
- Every edit.json example (`"key": value` in a code span or block) passes the check cuts.py runs on that key
  (VALIDATORS); placeholders (`t`, `<recording s>`, `...`) stand for sample values.
- Every pinned HyperFrames version is `illustration.HF`'s.

    bin/test tests.test_skill_commands
"""
import glob, json, math, os, re, subprocess, sys, unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import authors, captions, chapters, cuts, hook, illustration, lang, levels, preset, punch, shots

SRC = os.path.join(ROOT, "src", "vtk")
SKILLS = sorted(glob.glob(os.path.join(ROOT, ".claude", "skills", "**", "*.md"), recursive=True))
# commands an agent copies: the skills, the README, CLAUDE.md, the profile template and the illustration styles
DOCS = SKILLS + [os.path.join(ROOT, f) for f in ("README.md", "CLAUDE.md", "profile.example/README.md")] + sorted(
    glob.glob(os.path.join(ROOT, "presets", "illustration", "styles", "*", "style.md")))
# any python (python3.12, /usr/bin/python3, interpreter flags first) running a toolkit script, a test, a module or
# code; `python3 -m venv` (creating .venv) is allowed
BARE = re.compile(r"(?<![\w/.~-])(?:[\w.~-]*/)*python[\d.]*\s+(?:-\S+\s+)*(?:\./)?(?:src/|tests/|-[mc]\s+(?!venv\b))")
# a venv's python by path, whichever venv (.venv/, venv/, another checkout's)
VENV = re.compile(r"bin/python")
# a file or folder under profile/ that skips the author's folder (src/vtk/authors.py)
OLD_PROFILE = re.compile(r"(?<![\w.-])profile/(?!<author>/)[\w.-]")

# --- commands: a script of src/vtk/ named bare (`layout.py --force`) or by path, then its words and flags
SCRIPT = re.compile(r"(?:(?<=src/vtk/)|(?<![\w./-]))(\w+)\.py\b")
END = re.compile(r"\s#|&&|\|\||;|\s\|\s")  # where a command stops: a comment, another command, a pipe
FLAG = re.compile(r"(?<![\w-])--[a-z][\w-]*")
WORDS = re.compile(r"(?:\s+[a-z][\w-]*)*")  # a subcommand (`sfx.py marks`), or prose after the name
FENCE = re.compile(r"\s*```(\w*)")
# (script, flag) -> the flag it needs in the same command, and why
COMPANIONS = {
    ("layout", "--force"): ("--format", "without --format it only prints the proposal and writes nothing"),
    ("layout", "--camera-only"): ("--format", "it exits with \"--camera-only needs --format\""),
}

# --- edit.json examples: "key": value, in the form the cuts.py docstring uses
LONG = preset.load(os.path.join(ROOT, "presets", "youtube-horizontal.json"))  # has views, takes "resolution"
BIG = (10 ** 5, 10 ** 5)  # a recording larger than any preset.RESOLUTIONS size
# edit.json key -> the check cuts.py (or the script that reads the key) runs on its value
VALIDATORS = {
    "punch": punch.check,
    "shots": lambda v: shots.check(v, math.inf, shots.views(LONG), LONG),
    "chapters": chapters.parse,
    "hook": lambda v: hook.check(v, math.inf),
    "level": lambda v: levels.of({"level": v}),
    "resolution": lambda v: preset.output_scale(LONG, v, BIG),
    "burn_captions": lambda v: captions.burned(LONG, {"burn_captions": v}),
    "lang": lambda v: lang.resolve({"lang": v}, {}),
    "author": authors.check_slug,
    "max_duration": cuts.check_max_duration,
}
# keys no function checks on its own (the engine or cuts.decide reads them as they come): an example of one only has
# to parse. A key that gets a check moves to VALIDATORS
NO_VALIDATOR = {"cut", "keep", "replace", "trim", "zoom", "blur", "intro", "outro", "jcut", "lcut", "pause",
                "fillers", "extra_fillers", "retake_cues", "soft_retake_cues", "style", "pauses", "stutters",
                "retakes", "voiced_gaps"}
KEYS = "|".join(sorted(cuts.EDIT_KEYS, key=len, reverse=True))
EXAMPLE = re.compile(r'"(%s)"\s*:\s*' % KEYS)
# the README's old form, `punch [{"at": ...}]`: one form in every file, the docstring's
OLD_FORM = re.compile(r'^(?:\s*#\s+)?(%s)\s+[\[{"\d]' % KEYS)
PLACEHOLDER = re.compile(r'"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|<[^>]*>|\.{2,}|…|[A-Za-z_]\w*|.', re.S)
HF_PIN = re.compile(r"hyperframes[@ ]v?(\d[\w.-]*\w)", re.I)


def rel(path):
    return os.path.relpath(path, ROOT)


def pieces(lines):
    """(line number, text, in a code block) for each code-block line (mermaid aside) and each code span."""
    fence = None
    for n, line in enumerate(lines, 1):
        m = FENCE.match(line)
        if m:
            fence = None if fence is not None else m.group(1)
            continue
        if fence is not None:
            if fence != "mermaid": yield n, line.rstrip("\n"), True
        else:
            for s in re.findall(r"`([^`]+)`", line): yield n, s, False


def has_subcommands(script):
    with open(os.path.join(SRC, script + ".py"), encoding="utf-8") as f: return "add_subparsers" in f.read()


def commands(lines):
    """(line, script, words, flags, strict) per command in the code. strict: the command itself, where COMPANIONS
    apply; not strict: the flags of its trailing comment, or of the indented `#` lines under a code-block command."""
    last = None  # the code-block script the next indented comment lines describe
    for n, text, block in pieces(lines):
        found = [m for m in SCRIPT.finditer(text) if os.path.exists(os.path.join(SRC, m.group(1) + ".py"))]
        comment = block and re.match(r"\s*#", text)
        if block and not found:
            if comment and re.match(r"\s*#\s{2,}", text) and last and FLAG.search(text):
                yield n, last[0], last[1], FLAG.findall(text), False
            elif not comment or not re.match(r"\s*#\s{2,}", text):
                last = None  # a blank line, other code or a `# 2.` heading ends the command
            continue
        for i, m in enumerate(found):
            script, seg = m.group(1), text[m.end():found[i + 1].start() if i + 1 < len(found) else len(text)]
            stop = END.search(seg)
            cmd, rest = (seg[:stop.start()], seg[stop.start():]) if stop else (seg, "")
            words = WORDS.match(cmd).group(0).split() if has_subcommands(script) else []
            yield n, script, words, FLAG.findall(cmd), True
            if block and rest.lstrip().startswith("#") and FLAG.search(rest):
                yield n, script, words, FLAG.findall(rest), False
            if block and not comment: last = (script, words)


HELP = {}  # (script, *subcommands) -> (options, subcommands), or the error of its --help


def help_of(key):
    r = subprocess.run([sys.executable, os.path.join(SRC, key[0] + ".py"), *key[1:], "--help"], cwd=ROOT,
                       capture_output=True, text=True, timeout=60)
    if r.returncode:
        return f"`{key[0]}.py {' '.join(key[1:] + ('--help',))}` exits {r.returncode}: " + (
            r.stderr.strip().splitlines() or ["(no output)"])[-1]
    invocations = " ".join(re.findall(r"^  (-\S.*?)(?:[ \t]{2,}|$)", r.stdout, re.M))
    subs = re.search(r"^  \{([\w,-]+)\}", r.stdout, re.M)
    return set(FLAG.findall(invocations)), set(subs.group(1).split(",")) if subs else set()


def path_of(script, words):
    """The longest (script, sub, ...) whose --help is known, and whether it is complete (None: a --help to run)."""
    key = (script,)
    for w in words:
        if key not in HELP: return key, None
        if isinstance(HELP[key], str) or w not in HELP[key][1]: return key, True
        key += (w,)
    return key, (key in HELP) or None


def load_help(cmds):
    """Runs every --help the commands need, in parallel, level by level (a subcommand's after its script's)."""
    while True:
        need = {path_of(s, w)[0] for _, s, w, flags, _ in cmds if (flags or w) and path_of(s, w)[1] is None}
        if not need: return
        with ThreadPoolExecutor(8) as pool:
            for key, out in zip(need, pool.map(help_of, need)): HELP[key] = out


def command_problems(name, lines):
    cmds = list(commands(lines))
    load_help(cmds)
    bad = []
    for n, script, words, flags, strict in cmds:
        if not flags and not words: continue
        key, _ = path_of(script, words)
        where = f"{name}:{n}: `{' '.join((script + '.py',) + key[1:])}`"
        if isinstance(HELP[key], str):
            bad.append(f"{where}: {HELP[key]}"); continue
        options, subs = HELP[key]
        if subs and len(key) <= len(words) and strict:
            bad.append(f"{where} has no subcommand `{words[len(key) - 1]}` (it has {', '.join(sorted(subs))})")
            continue
        bad += [f"{where} has no option `{f}`" for f in flags if f not in options]
        for f in flags if strict else ():
            need, why = COMPANIONS.get((script, f), (None, ""))
            if need and need not in flags: bad.append(f"{where}: `{f}` without `{need}`: {why}")
    return bad


def value_end(s, i):
    """Where the JSON-ish value starting at s[i] ends, or None when it is not closed."""
    if s[i:i + 1] in ("[", "{"):
        depth, j = 0, i
        while j < len(s):
            c = s[j]
            if c == '"':
                m = re.compile(r'"(?:[^"\\]|\\.)*"').match(s, j)
                if not m: return None
                j = m.end(); continue
            depth += c in "[{"
            depth -= c in "]}"
            j += 1
            if depth == 0: return j
        return None
    m = re.compile(r'"(?:[^"\\]|\\.)*"|<[^>]*>|[^\s,;:}\])]+').match(s, i)
    return m.end() if m else None


def concrete(value):
    """The example with its placeholders filled: a name, `<...>` or `..` becomes a number (one per name, in order), a
    string that is only `<...>` becomes "x", and a trailing `, ...` in a list goes."""
    names, out = {}, []
    for tok in PLACEHOLDER.findall(re.sub(r",\s*(?:\.{2,}|…)", "", value)):
        if tok.startswith('"'): out.append('"x"' if re.fullmatch(r'"<[^"]*>"', tok) else tok)
        elif tok in ("true", "false", "null") or not (tok[0] in "<.…_" or tok[0].isalpha()): out.append(tok)
        else: out.append(str(names.setdefault(tok, len(names) + 1)))
    return "".join(out)


def example_problems(name, lines):
    bad = []
    for n, text, block in pieces(lines):
        old = OLD_FORM.match(text)
        if old:
            bad.append(f"{name}:{n}: write the edit.json key as `\"{old.group(1)}\": value` (the cuts.py docstring's "
                       f"form), not `{text.strip()[:60]}`")
        done = 0
        for m in EXAMPLE.finditer(text):
            if m.start() < done: continue  # a key inside the value before it (a "punch" item's own "punch")
            key, end = m.group(1), value_end(text, m.end())
            if end is None:
                bad.append(f"{name}:{n}: `\"{key}\": ...` has no value, or one that does not close"); continue
            done, value = end, text[m.end():end]
            try: parsed = json.loads(concrete(value))
            except ValueError as e:
                bad.append(f"{name}:{n}: `\"{key}\": {value}` is not JSON ({e})"); continue
            if key in VALIDATORS:
                try: VALIDATORS[key](parsed)
                except (ValueError, SystemExit) as e:
                    bad.append(f"{name}:{n}: `\"{key}\": {value}` is refused: {e}")
    return bad


def read(path):
    with open(path, encoding="utf-8") as f: return f.readlines()


class SkillCommands(unittest.TestCase):
    def test_skills_found(self):
        self.assertTrue(SKILLS)

    def test_python_runs_through_bin_py(self):
        bad = []
        for path in DOCS:
            with open(path, encoding="utf-8") as f:
                for n, line in enumerate(f, 1):
                    if BARE.search(line) or VENV.search(line):
                        bad.append(f"{os.path.relpath(path, ROOT)}:{n}: {line.strip()[:100]}")
        self.assertEqual(bad, [], "use bin/py (the suite: bin/test), not python3 or .venv/bin/python:\n" + "\n".join(bad))

    def test_the_python_check_catches_both_spellings(self):
        for line in ("python3 src/vtk/cuts.py", "python3 -m unittest discover tests", "`.venv/bin/python -c 'x'`",
                     "VTK_E2E=1 python -m unittest tests.test_e2e_long", ".venv/bin/python src/vtk/x.py",
                     "python3 -u src/vtk/render.py", "python3.12 src/vtk/cuts.py", "/usr/bin/python3 src/vtk/cuts.py",
                     "python3 ./src/vtk/cuts.py", "python3 -B -m unittest", "venv/bin/python src/vtk/x.py",
                     "~/.pyenv/shims/python3 tests/test_render.py", "python3 -m pip install -r requirements.txt"):
            self.assertTrue(BARE.search(line) or VENV.search(line), line)
        for line in ("python3 -m venv .venv && .venv/bin/pip install -r requirements.txt", "bin/py src/vtk/cuts.py",
                     "sudo apt install ffmpeg python3-venv", "bin/test tests.test_render", "python3 -B -m venv .venv",
                     "Python 3.11 or newer; Python tests/ live in tests/", "bin/py -u src/vtk/render.py"):
            self.assertFalse(BARE.search(line) or VENV.search(line), line)

    def test_authors_files_are_the_authors(self):
        """A skill names a profile file in the video's author's folder, profile/<author>/..., never profile/x."""
        bad = []
        for path in SKILLS:
            with open(path, encoding="utf-8") as f:
                for n, line in enumerate(f, 1):
                    if OLD_PROFILE.search(line): bad.append(f"{os.path.relpath(path, ROOT)}:{n}: {line.strip()[:100]}")
        self.assertEqual(bad, [], "write profile/<author>/<file> (src/vtk/authors.py):\n" + "\n".join(bad))

    def test_the_long_form_reference_is_checked_and_pointed_to(self):
        """edit-video's long-form.md is a skill file these checks read, and SKILL.md points a horizontal video to it."""
        ref = os.path.join(ROOT, ".claude", "skills", "edit-video", "long-form.md")
        self.assertIn(ref, SKILLS)
        with open(os.path.join(os.path.dirname(ref), "SKILL.md"), encoding="utf-8") as f: skill = f.read()
        self.assertRegex(skill, r"horizontal video .*read `long-form\.md`")

    def test_the_profile_check_catches_a_flat_path(self):
        self.assertTrue(OLD_PROFILE.search("read `profile/brand.md`"))
        self.assertFalse(OLD_PROFILE.search("read `profile/<author>/brand.md`; no `profile/` yet"))


class Flags(unittest.TestCase):
    """Every flag the docs give a script is one of its options (#117: `layout.py --force` alone writes nothing)."""

    def test_every_flag_is_an_option(self):
        bad = [p for path in DOCS for p in command_problems(rel(path), read(path))]
        self.assertEqual(bad, [], "\n".join(bad))

    def test_a_misspelled_flag_or_subcommand_names_its_line(self):
        doc = ["Redo it with `layout.py --name <name> --video R.mov --formt vertical`.\n",
               "```bash\n", "bin/py src/vtk/sfx.py mraks --name <name>\n",
               "bin/py src/vtk/render.py --name <name> --video R.mov   # --previwe for the half-size one\n",
               "#    --jbos N clips at once\n", "```\n"]
        self.assertEqual(command_problems("x.md", doc), [
            "x.md:1: `layout.py` has no option `--formt`",
            "x.md:3: `sfx.py` has no subcommand `mraks` (it has check, generate, marks)",
            "x.md:4: `render.py` has no option `--previwe`",
            "x.md:5: `render.py` has no option `--jbos`"])

    def test_layout_force_alone_names_its_line(self):
        self.assertEqual(command_problems("x.md", ["redo it with `layout.py --force`\n"]),
                         ["x.md:1: `layout.py`: `--force` without `--format`: " + COMPANIONS["layout", "--force"][1]])
        self.assertEqual(command_problems("x.md", ["`layout.py --format vertical --force`\n"]), [])

    def test_prose_after_a_script_is_not_a_command(self):
        self.assertEqual(command_problems("x.md", ["```\n", "#    cuts.py refuses it; clock.py --name <name>\n",
                                                   "```\n", "the `render.py` docstring, `sfx.py check`\n"]), [])

    def test_a_script_whose_help_fails_is_named(self):
        self.assertRegex(help_of(("no_such_script",)), r"^`no_such_script\.py --help` exits \d+: ")
        with mock.patch.dict(HELP, {("cuts",): "`cuts.py --help` exits 1: needs a recording"}):
            self.assertEqual(command_problems("x.md", ["`cuts.py --name a`\n"]),
                             ["x.md:1: `cuts.py`: `cuts.py --help` exits 1: needs a recording"])


class EditExamples(unittest.TestCase):
    """Every edit.json example in the docs is one cuts.py accepts (#127: a `"scale"` punch item it refuses)."""

    def test_every_key_has_a_validator_or_is_listed_without_one(self):
        self.assertEqual(set(VALIDATORS) | NO_VALIDATOR, set(cuts.EDIT_KEYS))
        self.assertFalse(set(VALIDATORS) & NO_VALIDATOR)

    def test_every_example_passes_its_check(self):
        bad = [p for path in DOCS for p in example_problems(rel(path), read(path))]
        self.assertEqual(bad, [], "\n".join(bad))

    def test_a_refused_example_names_its_line(self):
        doc = ["```bash\n", '#      "punch": [{"at": 41.2, "punch": false}]  fine\n', "```\n",
               'one join: `"punch": [{"at": 41.2, "scale": 1.0}]`, and `"level": 7`\n',
               "```bash\n", '#      punch [{"at": 41.2, "punch": false}]  the old form\n', "```\n"]
        bad = example_problems("x.md", doc)
        self.assertEqual([b.split(" is refused")[0] for b in bad[:2]], [
            'x.md:4: `"punch": [{"at": 41.2, "scale": 1.0}]`', 'x.md:4: `"level": 7`'])
        self.assertRegex(bad[2], r'^x\.md:6: write the edit\.json key as `"punch": value`')
        self.assertEqual(len(bad), 3)

    def test_placeholders_become_sample_values(self):
        self.assertEqual(json.loads(concrete('[{"at": <recording s>, "punch": false}]')), [{"at": 1, "punch": False}])
        self.assertEqual(json.loads(concrete('[[t0, t1, x, "note"], [t0, 1.5]]')), [[1, 2, 3, "note"], [1, 1.5]])
        self.assertEqual(json.loads(concrete('[{"at": 0, "title": "..."}, ...]')), [{"at": 0, "title": "..."}])
        self.assertEqual(json.loads(concrete('"<slug>"')), "x")


class HyperFramesPin(unittest.TestCase):
    def test_every_pinned_version_is_illustrations(self):
        """The skills' HyperFrames commands run the version illustration.py runs, so they stay runnable."""
        want = illustration.HF[-1].split("@")[1]
        bad = [f"{rel(path)}:{n}: HyperFrames {v}, not {want} (illustration.HF)"
               for path in DOCS for n, line in enumerate(read(path), 1) for v in HF_PIN.findall(line) if v != want]
        self.assertEqual(bad, [], "\n".join(bad))
        self.assertTrue(any(HF_PIN.search(line) for path in SKILLS for line in read(path)))


if __name__ == "__main__":
    unittest.main()
