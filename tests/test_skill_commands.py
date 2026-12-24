"""The commands and edit.json examples an agent copies from the skills and the docs, checked against the code.

- They run the toolkit through `bin/py src/vtk/...` (the suite: `bin/test`), the one spelling: never the system
  `python3`, which lacks the packages, nor a venv's python by path (in `.venv/bin/`), which a git worktree does not
  have. So do the tools' own usage (`--help`) and messages, and the tests' run lines (`bin/test tests.<module>`):
  every docstring and string literal of src/vtk/ and tests/ (comments are not read), but for the samples a test
  feeds a check (FIXTURES).
- The skills name a profile file in the video's author's folder, `profile/<author>/...`.
- Every `--flag` the docs give a `src/vtk/<x>.py` is one of its options, read off its `--help`:
  - in a command (a code span, which may wrap across the lines of its paragraph, or a code-block line with its `\\`
    continuations): an option of that script and subcommand; a misspelled subcommand fails, and a flag that needs
    another one (COMPANIONS) has it in the same command;
  - in a trailing `#` comment, the indented `#` lines under a code-block command, or a `#` line naming a script: an
    option of the script or any of its subcommands (the words after the name are prose);
  - in a code span of flags alone (`--lut`): an option of the last command named before it in its paragraph, whose
    flags count for COMPANIONS; with no command before it, of any script. A CSS variable of the illustrations
    (`--ink`) is not a flag, and a flag after another tool's script (`x.py` outside src/vtk/) is that tool's.
  A paragraph's backticks pair up. This checks that each cited flag exists, not that the docs list every flag: it is
  not CODING_STANDARDS rule 5's copy test, and it does not make a copied option list fine.
- Every edit.json example (`"key": value` in a code span, a code-block line or a whole ```json block) passes the
  check cuts.py runs on that key (VALIDATORS); placeholders (`t`, `<recording s>`, `...`) stand for sample values.
  An example after another .json file's name on its line (a ```json block: in the paragraph or heading before it) is
  that file's, and only has to parse.
- Every pinned HyperFrames version is `illustration.HF`'s.
- Every SKILL.md's `name` and `description` are values a strict YAML parser reads (frontmatter_problems): Claude Code's
  own is lenient, and a parser that is not drops the description, which is what makes a skill trigger (#179).

    bin/test tests.test_skill_commands
"""
import ast, collections, glob, json, math, os, re, subprocess, sys, unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import (authors, brand, captions, chapters, cuts, derived, hook, illustration, lang, levels, palette, preset, punch,
                 shots)

SRC = os.path.join(ROOT, "src", "vtk")
TESTS = os.path.join(ROOT, "tests")
SKILLS = sorted(glob.glob(os.path.join(ROOT, ".claude", "skills", "**", "*.md"), recursive=True))
# the orchestrator's guide and the briefs it sends (docs/agents/swarm.md), filled in and run as they are
AGENT_DOCS = sorted(glob.glob(os.path.join(ROOT, "docs", "agents", "*.md")))
# commands an agent copies: the skills, the README, CLAUDE.md, the profile template, the illustration styles and the
# agent docs
DOCS = SKILLS + [os.path.join(ROOT, f) for f in ("README.md", "CLAUDE.md", "profile.example/README.md")] + sorted(
    glob.glob(os.path.join(ROOT, "presets", "illustration", "styles", "*", "style.md"))) + AGENT_DOCS
# what a brief pasted from a session would carry from one machine: a home folder, an e-mail address
PERSONAL = re.compile(r"/Users/|/home/|[\w.+-]+@[\w-]+\.\w")
# any python (python3.12, /usr/bin/python3, interpreter flags first) running a toolkit script, a test, a module or
# code; `python3 -m venv` (creating .venv) is allowed
BARE = re.compile(r"(?<![\w/.~-])(?:[\w.~-]*/)*python[\d.]*\s+(?:-\S+\s+)*(?:\./)?(?:src/|tests/|-[mc]\s+(?!venv\b))")
# a venv's python by path, whichever venv (.venv/, venv/, another checkout's)
VENV = re.compile(r"bin/python")
# strings of tests/ written with python3 or a venv's python on purpose, the samples a test feeds a check: by file, the
# defs, classes and assignments that hold them (test_every_fixture_holds_a_sample keeps the list to those)
FIXTURES = {
    "test_skill_commands.py": {  # this check's own patterns, samples and messages
        "VENV", "test_python_runs_through_bin_py", "test_the_python_check_catches_both_spellings",
        "test_the_tools_print_bin_py", "test_the_tools_check_reads_strings_not_comments",
        "test_the_tests_check_skips_only_the_fixtures"},
    "test_guard.py": {"ALLOWED"},  # commands as an agent types them, which the hook lets through
}
# a file or folder under profile/ that skips the author's folder (src/vtk/authors.py)
OLD_PROFILE = re.compile(r"(?<![\w.-])profile/(?!<author>/)[\w.-]")

# --- commands: a script of src/vtk/ named bare (`layout.py --force`) or by path, then its words and flags
SCRIPT = re.compile(r"(?:(?<=src/vtk/)|(?<![\w./-]))(\w+)\.py\b")
END = re.compile(r"\s#|&&|\|\||;|\s\|\s")  # where a command stops: a comment, another command, a pipe
FLAG = re.compile(r"(?<![\w-])--[a-z][\w-]*\*?")  # `--content-*` names every --content-... option
WORDS = re.compile(r"(?:\s+[a-z][\w-]*)*")  # a subcommand (`sfx.py marks`), or prose after the name
FLAG_ONLY = re.compile(r"\[?--[a-z]")  # a code span of flags alone: `--lut`, `[--author <slug>]`
INDENTED = re.compile(r"\s*#\s{2,}")  # a comment line under a code-block command (a `# 2.` heading has one space)
FENCE = re.compile(r"\s*```(\w*)")
SPAN = re.compile(r"`([^`]+)`")


def source(script):
    with open(os.path.join(SRC, script + ".py"), encoding="utf-8") as f: return f.read()


# the scripts with a command line, whose options a flag-only span with no command before it may name
CLI = sorted(s for s in (os.path.basename(p)[:-3] for p in glob.glob(os.path.join(SRC, "*.py")))
             if "argparse" in source(s))
# (script, flag) -> the flag it needs in the same command, and why
COMPANIONS = {
    ("layout", "--force"): ("--format", "without --format it only prints the proposal and writes nothing"),
    ("layout", "--camera-only"): ("--format", "it exits with \"--camera-only needs --format\""),
}
Cmd = collections.namedtuple("Cmd", "line script words flags strict given alone")
FOREIGN = "foreign"  # named[paragraph] after another tool's script


def css_vars():
    """The CSS custom properties of an illustration (brand.css and the styles): `--ink` in a doc is one, not a flag."""
    with open(os.path.join(ROOT, brand.DEFAULT), encoding="utf-8") as f: names = set(json.load(f)["colors"])
    names |= {"ground"} | set(illustration.Panel(1, 1, (0, 0, 1, 1)).css_vars())
    for path in glob.glob(os.path.join(ROOT, illustration.STYLES_DIR, "*", "example.html")):
        with open(path, encoding="utf-8") as f: names |= set(re.findall(r"var\(--([\w-]+)", f.read()))
    return {"--" + n for n in names}


CSS_VARS = css_vars()

# --- edit.json examples: "key": value, in the form the cuts.py docstring uses
LONG = preset.load(os.path.join(ROOT, "presets", "youtube-horizontal.json"))  # has views, takes "resolution"
BIG = (10 ** 5, 10 ** 5)  # a recording larger than any preset.RESOLUTIONS size
# edit.json key -> the check cuts.py (or the script that reads the key) runs on its value
def shipped_palette(name):
    """palette.load without a profile/: the docs name the palettes in presets/palettes/."""
    with mock.patch.object(authors, "PROFILES", os.path.join(ROOT, "no-profile")): return palette.load(name)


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
    "palette": lambda v: shipped_palette(v),
    "max_duration": cuts.check_max_duration,
    "derived": lambda v: derived.parse({"derived": v}),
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
JSON_FILE = re.compile(r"[\w<>.-]+\.json\b")
HF_PIN = re.compile(r"hyperframes[@ ]v?(\d[\w.-]*\w)", re.I)

# --- a skill's frontmatter: `key: value` with the indented lines that continue the value
FIELD = r"^%s:[ \t]+(.*(?:\n[ \t]+.*)*)"
QUOTED = {'"': re.compile(r'"(?:[^"\\]|\\[ "/\\0abefnrtv])*"'), "'": re.compile(r"'(?:[^']|'')*'")}
# what YAML does not read as text in an unquoted value: a first character with a meaning of its own, a `: `, a ` #`
NOT_PLAIN = re.compile(r"[\[\]{},#&*!|>%@`]|[-?:](?:\s|$)|.*(?::(?:\s|$)|\s#)")


def rel(path):
    return os.path.relpath(path, ROOT)


def chunks(lines):
    """(language, first line number, lines) per prose paragraph (language None) and code block (the fence's, "" when
    bare). A blank line, a fence or a heading (a paragraph of its own) ends a paragraph."""
    lang, start, buf = None, 1, []
    for n, line in enumerate(lines, 1):
        fence = FENCE.match(line)
        if lang is not None:
            if fence: yield lang, start, buf; lang, buf = None, []
            else: buf.append(line)
        elif fence or not line.strip() or line.startswith("#"):
            if buf: yield None, start, buf
            if line.startswith("#"): yield None, n, [line]
            lang, start, buf = (fence.group(1) if fence else None), n + 1, []
        else:
            if not buf: start = n
            buf.append(line)
    if buf: yield lang, start, buf


Piece = collections.namedtuple("Piece", "line text block para before whole")


def pieces(lines):
    """A Piece per code span, code-block line (mermaid aside) and ```json block. text keeps its line breaks (line is
    where it starts): a span is paired across its paragraph's lines, a block line takes its `\\` continuation lines.
    para numbers the paragraph or block; before is the text before the piece on its line (a ```json block's: the
    paragraph before it)."""
    prose = ""  # the last paragraph
    for para, (lang, start, buf) in enumerate(chunks(lines)):
        text = "".join(buf)
        if lang is None:
            for m in SPAN.finditer(text):
                yield Piece(start + text.count("\n", 0, m.start()), m.group(1), False, para,
                            text[:m.start()].rsplit("\n", 1)[-1], False)
            prose = text
        elif lang == "json":
            yield Piece(start, text, True, para, prose, True)
        elif lang != "mermaid":
            i = 0
            while i < len(buf):
                j = i
                while j + 1 < len(buf) and buf[j].rstrip().endswith("\\"): j += 1
                joined = "\n".join(l.rstrip()[:-1] if k < j else l.rstrip("\n") for k, l in enumerate(buf[i:j + 1], i))
                yield Piece(start + i, joined, True, para, "", False)
                i = j + 1


def line_of(piece, i):
    """The line of the piece's text[i]."""
    return piece.line + piece.text.count("\n", 0, i)


def has_subcommands(script):
    return "add_subparsers" in source(script)


def commands(lines):
    """A Cmd per command the code names. strict: the command itself (a code span, a code-block line), whose words are
    its subcommands and where COMPANIONS apply (given: the flags present). Not strict, its flags only (any option of
    the script or its subcommands): a trailing comment, the indented `#` lines under a code-block command, a `#` line
    that names a script, and a flag-only code span (alone). The span is read as the last command named before it in
    its paragraph, whose flags count for COMPANIONS, or with none as any script's (script None)."""
    last = None  # the code-block command the next indented comment lines describe
    named = {}  # paragraph -> (script, words, flags) of the last command named in it so far
    for p in pieces(lines):
        named_py = list(SCRIPT.finditer(p.text))
        found = [m for m in named_py if os.path.exists(os.path.join(SRC, m.group(1) + ".py"))]
        comment = p.block and re.match(r"\s*#", p.text)
        if p.block and not found:
            if comment and INDENTED.match(p.text) and last:
                if FLAG.search(p.text): yield Cmd(p.line, *last, FLAG.findall(p.text), False, None, False)
            else:
                last = None  # a blank line, other code or a `# 2.` heading ends the command
        elif not named_py and FLAG_ONLY.match(p.text):
            flags, ctx = FLAG.findall(p.text), named.get(p.para)
            if ctx is None: yield Cmd(p.line, None, [], flags, False, None, True)
            elif ctx != FOREIGN: yield Cmd(p.line, ctx[0], ctx[1], flags, False, flags + ctx[2], True)
        for i, m in enumerate(found):
            script, seg = m.group(1), p.text[m.end():found[i + 1].start() if i + 1 < len(found) else len(p.text)]
            stop = END.search(seg)
            cmd, rest = (seg[:stop.start()], seg[stop.start():]) if stop else (seg, "")
            words = WORDS.match(cmd).group(0).split() if has_subcommands(script) else []
            flags, n = FLAG.findall(cmd), line_of(p, m.start())
            yield Cmd(n, script, words, flags, not comment, flags, False)
            if p.block and rest.lstrip().startswith("#") and FLAG.search(rest):
                yield Cmd(n, script, words, FLAG.findall(rest), False, None, False)
            if not comment: named[p.para] = (script, words, flags)
            if p.block and not comment: last = (script, words)
        if not p.block and named_py and named_py[-1] not in found:
            named[p.para] = FOREIGN  # another tool's script, not src/vtk/'s: a flag alone after it is that tool's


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


def node(script, words):
    """The longest (script, sub, ...) the words name, and the first word that names no subcommand (None: all do).
    Stops early at a key whose --help is not run yet."""
    key = (script,)
    for w in words:
        if key not in HELP: return key, None
        if isinstance(HELP[key], str) or w not in HELP[key][1]: return key, w
        key += (w,)
    return key, None


def under(key):
    """The keys of key's subcommands at any depth, key first, and the ones whose --help is not run yet."""
    if key not in HELP: return [], {key}
    keys, todo = [key], set()
    for s in sorted(HELP[key][1]) if not isinstance(HELP[key], str) else ():
        k, t = under(key + (s,))
        keys += k; todo |= t
    return keys, todo


def scope(c):
    """The keys whose options the command may name, and the --help runs still needed to know them."""
    if c.script is None:
        keys, todo = [], set()
        for s in CLI:
            k, t = under((s,))
            keys += k; todo |= t
        return keys, todo
    key, _ = node(c.script, c.words)
    if key not in HELP: return [], {key}
    return ([key], set()) if c.strict else under(key)


def load_help(cmds):
    """Runs every --help the commands need, in parallel, level by level (a subcommand's after its script's)."""
    while True:
        need = set().union(*(scope(c)[1] for c in cmds if c.flags or c.words))
        if not need: return
        with ThreadPoolExecutor(8) as pool:
            for key, out in zip(need, pool.map(help_of, need)): HELP[key] = out


def known(flag, names):
    return any(n.startswith(flag[:-1]) for n in names) if flag.endswith("*") else flag in names


def command_problems(name, lines):
    cmds = list(commands(lines))
    load_help(cmds)
    bad = []
    for c in cmds:
        if not c.flags and not c.words: continue
        keys, _ = scope(c)
        flags = [f for f in c.flags if not (c.alone and known(f, CSS_VARS))]
        if c.script is None:
            options = set().union(*(HELP[k][0] for k in keys if not isinstance(HELP[k], str)))
            bad += [f"{name}:{c.line}: `{f}` is no script's option (a flag alone, with no command before it in its "
                    f"paragraph; another tool's flag goes with its command)" for f in flags if not known(f, options)]
            continue
        key, stray = node(c.script, c.words)
        where = f"{name}:{c.line}: `{' '.join((c.script + '.py',) + key[1:])}`"
        failed = [HELP[k] for k in keys if isinstance(HELP[k], str)]
        if failed:
            bad.append(f"{where}: {failed[0]}"); continue
        if c.strict and stray:
            bad.append(f"{where} has no subcommand `{stray}` (it has {', '.join(sorted(HELP[key][1]))})"); continue
        options = set().union(*(HELP[k][0] for k in keys))
        why = " (the last command named before this flag in its paragraph)" if c.alone else ""
        bad += [f"{where} has no option `{f}`{why}" for f in flags if not known(f, options)]
        for f in flags if c.given is not None else ():
            need, reason = COMPANIONS.get((c.script, f), (None, ""))
            if need and need not in c.given: bad.append(f"{where}: `{f}` without `{need}`{why}: {reason}")
    return bad


def span_problems(name, lines):
    """A paragraph with an odd number of backticks pairs its code spans wrong: prose read as code, code as prose."""
    return [f"{name}:{start}: a paragraph with an unpaired ` (its code spans pair up wrong from there)"
            for lang, start, buf in chunks(lines) if lang is None and "".join(buf).count("`") % 2]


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


def of_edit_json(before):
    """Whether an example is edit.json's: the last .json file named before it on its line (a ```json block: in the
    paragraph before it) is edit.json, or none is. `preset.json`'s `"punch": {"scale": 1.15}` is the preset's: it only
    has to parse."""
    files = JSON_FILE.findall(before)
    return not files or os.path.basename(files[-1]) == "edit.json"


def example_problems(name, lines):
    bad = []
    for p in pieces(lines):
        old = OLD_FORM.match(p.text)
        if old and of_edit_json(p.before if p.whole else p.before + p.text[:old.start()]):
            bad.append(f"{name}:{p.line}: write the edit.json key as `\"{old.group(1)}\": value` (the cuts.py "
                       f"docstring's form), not `{p.text.strip()[:60]}`")
        done = 0
        for m in EXAMPLE.finditer(p.text):
            if m.start() < done: continue  # a key inside the value before it (a "punch" item's own "punch")
            key, end, n = m.group(1), value_end(p.text, m.end()), line_of(p, m.start())
            if end is None:
                bad.append(f"{name}:{n}: `\"{key}\": ...` has no value, or one that does not close on its line: write "
                           f"an example on one line, or as a whole ```json block"); continue
            done, value = end, p.text[m.end():end]
            try: parsed = json.loads(concrete(value))
            except ValueError as e:
                bad.append(f"{name}:{n}: `\"{key}\": {value}` is not JSON ({e})"); continue
            before = p.before if p.whole else (p.before + p.text[:m.start()]).rsplit("\n", 1)[-1]
            if key in VALIDATORS and of_edit_json(before):
                try: VALIDATORS[key](parsed)
                except (ValueError, SystemExit) as e:
                    hint = "" if JSON_FILE.search(before) else " (another file's: name that file before it on its line)"
                    bad.append(f"{name}:{n}: `\"{key}\": {value}` is refused: {e}{hint}")
    return bad


def frontmatter_problems(name, lines):
    """What a strict YAML parser refuses, or reads as other text, in a SKILL.md's name and description. Not a YAML
    parser: it takes the one form the skills use, a value on one line, plain or quoted."""
    m = re.match(r"---\n(.*?\n)---\n", "".join(lines), re.S)
    if not m: return [f"{name}:1: no frontmatter between two `---` lines"]
    bad = []
    for key in ("name", "description"):
        field = re.search(FIELD % key, m.group(1), re.M)
        value = field.group(1).strip() if field else ""
        if not value: bad.append(f"{name}:1: no `{key}: value` in the frontmatter"); continue
        n = 2 + m.group(1).count("\n", 0, field.start())
        if "\n" in value: bad.append(f"{name}:{n}: write the {key} on one line")
        elif value[0] in QUOTED:
            if not QUOTED[value[0]].fullmatch(value):
                bad.append(f"{name}:{n}: the {key}'s {value[0]} quotes do not hold the whole value: inside them write "
                           + ('\\" for " and \\\\ for \\' if value[0] == '"' else "'' for '"))
        elif NOT_PLAIN.match(value):
            bad.append(f"{name}:{n}: quote the {key}: unquoted, YAML does not read its `: `, ` #` or first character "
                       "as text")
    return bad


def read(path):
    with open(path, encoding="utf-8") as f: return f.readlines()


def names_of(node):
    """The names a def, class or assignment gives (to a bare name), none for any other node."""
    if isinstance(node, (ast.FunctionDef, ast.ClassDef)): return {node.name}
    if isinstance(node, ast.Assign): return {t.id for t in node.targets if isinstance(t, ast.Name)}
    return set()


def text_lines(source, fixtures=()):
    """(line number, line) of every docstring and string literal of a Python source (an f-string's literal parts
    too), in source order: what the tool prints, in its --help or a message. Comments are not strings. A string
    concatenated over several lines counts from its first. The strings inside the defs, classes and assignments named
    in fixtures are left out."""
    tree, fixtures = ast.parse(source), set(fixtures)
    skip = {id(n) for node in ast.walk(tree) if names_of(node) & fixtures for n in ast.walk(node)}
    return sorted((node.lineno + i, line) for node in ast.walk(tree)
                  if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip
                  for i, line in enumerate(node.value.splitlines()))


def pythons_in(source, fixtures=()):
    """(line number, line) of the strings of a Python source that run python3 or a venv's python, but for those
    inside the defs, classes and assignments named in fixtures."""
    return [(n, line) for n, line in text_lines(source, fixtures) if BARE.search(line) or VENV.search(line)]


def old_pythons(path, fixtures=()):
    """Where a script tells its reader to run python3 or a venv's python, "file:line: text"."""
    with open(path, encoding="utf-8") as f: source = f.read()
    return [f"{rel(path)}:{n}: {line.strip()[:100]}" for n, line in pythons_in(source, fixtures)]


class SkillCommands(unittest.TestCase):
    def test_skills_found(self):
        self.assertTrue(SKILLS)
        self.assertTrue(AGENT_DOCS)

    def test_the_agent_docs_are_generic(self):
        """The briefs came from a session's scratchpad: a path or address of the machine they ran on stays out."""
        bad = [f"{rel(path)}:{n}: {line.strip()[:100]}" for path in AGENT_DOCS
               for n, line in enumerate(read(path), 1) if PERSONAL.search(line)]
        self.assertEqual(bad, [], "no home folder or e-mail address in docs/agents/:\n" + "\n".join(bad))
        for line in ("bin/py /Users/someone/x", "cd /home/someone", "Co-Authored-By: A <a.b@example.com>"):
            self.assertTrue(PERSONAL.search(line), line)
        for line in ("uses: actions/checkout@abc123  # v5", "git push origin HEAD:{BRANCH}", "bin/ci --merged"):
            self.assertFalse(PERSONAL.search(line), line)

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

    def test_the_tools_print_bin_py(self):
        """An agent runs what a tool prints: its usage (--help) and its refusals ("run face.py first: ...")."""
        bad = [b for path in sorted(glob.glob(os.path.join(SRC, "*.py"))) for b in old_pythons(path)]
        self.assertEqual(bad, [], "a tool's docstring or message says bin/py src/vtk/..., not python3 or "
                                  ".venv/bin/python:\n" + "\n".join(bad))

    def test_the_tools_check_reads_strings_not_comments(self):
        source = ('"""Usage:\n  bin/py src/vtk/x.py\n  python3 src/vtk/x.py --name <name>\n"""\n'
                  '# python3 src/vtk/x.py: a comment, not read\n'
                  'run = "Convert it: " f"python3 src/vtk/clock.py --video {v}"\n'
                  'use = ".venv/bin/python src/vtk/authors.py which"\n')
        found = pythons_in(source)
        self.assertEqual([n for n, _ in found], [3, 6, 7], found)

    def test_the_tests_say_bin_test(self):
        """An agent runs one test module the way its docstring says."""
        bad = [b for path in sorted(glob.glob(os.path.join(TESTS, "*.py")))
               for b in old_pythons(path, FIXTURES.get(os.path.basename(path), ()))]
        self.assertEqual(bad, [], "a test module's run line says bin/test tests.<module> (or bin/py), not python3 or "
                                  "a venv's python:\n" + "\n".join(bad))

    def test_every_test_module_has_its_run_line(self):
        """A missing run line passes the check above: each tests/test_*.py docstring names its own (#165)."""
        missing = []
        for path in sorted(glob.glob(os.path.join(TESTS, "test_*.py"))):
            name = os.path.basename(path)[:-3]
            with open(path, encoding="utf-8") as f: doc = ast.get_docstring(ast.parse(f.read())) or ""
            if f"bin/test tests.{name}" not in doc: missing.append(name)
        self.assertEqual(missing, [], "these test modules' docstrings lack their `bin/test tests.<module>` line")

    def test_every_fixture_holds_a_sample(self):
        """FIXTURES names only what holds a sample, so it skips no run line."""
        for name, names in FIXTURES.items():
            with open(os.path.join(TESTS, name), encoding="utf-8") as f: source = f.read()
            for scope in sorted(names):
                self.assertNotEqual(pythons_in(source), pythons_in(source, {scope}), f"{name}: {scope}")

    def test_the_tests_check_skips_only_the_fixtures(self):
        source = ('"""Run it:\n\n    python3 -m unittest tests.test_x\n"""\n'
                  'SAMPLES = ["python3 src/vtk/x.py"]\n'
                  'class Check:\n'
                  '    def test_samples(self):\n        return ".venv/bin/python -c x"\n'
                  '    def test_run(self):\n        return "VTK_E2E=1 .venv/bin/python -m unittest tests.test_x"\n')
        self.assertEqual([n for n, _ in pythons_in(source, {"SAMPLES", "test_samples"})], [3, 10])
        self.assertEqual([n for n, _ in pythons_in(source)], [3, 5, 8, 10])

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
        bad = [p for path in DOCS for check in (span_problems, command_problems) for p in check(rel(path), read(path))]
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
        """A `#` line naming a script checks its flags only: the words after a script with subcommands are prose."""
        self.assertEqual(command_problems("x.md", ["```\n", "#    cuts.py refuses it; clock.py --name <name>\n",
                                                   "# sfx.py then writes the marks; --name is the video\n",
                                                   "# then illustration.py check --name <name>\n",
                                                   "```\n", "the `render.py` docstring, `sfx.py check`\n"]), [])
        self.assertEqual(command_problems("x.md", ["```\n", "# sfx.py then --nmae\n", "```\n"]),
                         ["x.md:2: `sfx.py` has no option `--nmae`"])

    def test_a_span_wrapped_across_lines_is_one_command(self):
        doc = ["`profile/<author>/` is the folder: `bin/py src/vtk/authors.py which\n",
               "--athor <slug>` prints it; with several profiles pass `--author <slug>`.\n"]
        self.assertEqual(command_problems("x.md", doc), ["x.md:1: `authors.py which` has no option `--athor`"])
        self.assertEqual(span_problems("x.md", ["one `span` and\n", "a ` stray\n", "\n", "fine `x`\n"]),
                         ["x.md:1: a paragraph with an unpaired ` (its code spans pair up wrong from there)"])

    def test_a_continued_line_is_one_command(self):
        doc = ["```bash\n", "bin/py src/vtk/layout.py --name <name> --force \\\n", "    --format vertical --nmae x\n",
               "```\n"]
        self.assertEqual(command_problems("x.md", doc), ["x.md:2: `layout.py` has no option `--nmae`"])

    def test_a_flag_alone_is_the_last_command_before_it(self):
        """A flag-only span is read as the last command named before it in its paragraph: its options, and its flags
        for COMPANIONS; with none, as any script's (a CSS variable of the illustrations aside)."""
        doc = ["Run `look.py --name <name>` (`--lutt` for each `.cube`, `--video` for the SDR copy).\n", "\n",
               "`layout.py --name <name> --video R.mov` proposes; redo it with `--force`.\n", "\n",
               "`layout.py --name <name> --format vertical` writes it; again with `--camera-only`.\n", "\n",
               "`--chapter N` and `--panle`, and `--content-*` / `--ink` in `brand.css`.\n", "\n",
               "another tool's `other_tool.py` with `--its-own-flag`\n"]
        self.assertEqual(command_problems("x.md", doc), [
            "x.md:1: `look.py` has no option `--lutt` (the last command named before this flag in its paragraph)",
            "x.md:3: `layout.py`: `--force` without `--format` (the last command named before this flag in its "
            "paragraph): " + COMPANIONS["layout", "--force"][1],
            "x.md:7: `--panle` is no script's option (a flag alone, with no command before it in its paragraph; "
            "another tool's flag goes with its command)"])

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

    def test_a_json_block_is_read_whole(self):
        doc = ["```json\n", "{\n", '  "level": 2,\n', '  "punch": [\n', '    {"at": 41.2, "punch": false},\n',
               '    {"at": 50.0, "scale": 1.0}\n', "  ]\n", "}\n", "```\n",
               "```bash\n", '#  "punch": [{"at": 41.2,\n', "```\n"]
        bad = example_problems("x.md", doc)
        self.assertEqual(bad[0].split(" is refused")[0], 'x.md:4: `"punch": [\n    {"at": 41.2, "punch": false},\n'
                         '    {"at": 50.0, "scale": 1.0}\n  ]`')
        self.assertRegex(bad[1], r"^x\.md:11: .* does not close on its line: write an example on one line, or as a "
                                 r"whole ```json block$")
        self.assertEqual(len(bad), 2)

    def test_another_files_key_is_not_edit_jsons(self):
        """An example after another .json file's name (the last one before it on its line) is that file's: it only has
        to parse. With no file named it is edit.json's, and a refusal says how to mark another file's."""
        self.assertEqual(example_problems("x.md", ['in `edit.json`, `"level": 2`; `preset.json` scales the punch, '
                                                   '`"punch": {"scale": 1.15}`\n']), [])
        self.assertEqual(example_problems("x.md", ['the preset scales the punch: `"punch": {"scale": 1.15}`\n']), [
            "x.md:1: `\"punch\": {\"scale\": 1.15}` is refused: \"punch\" in edit.json is false or a list of {\"at\", "
            "\"punch\": false}, not {'scale': 1.15} (another file's: name that file before it on its line)"])
        self.assertEqual(len(example_problems("x.md", ['`preset.json`, then `edit.json`: `"punch": {"x": 1}`\n'])), 1)
        self.assertEqual(len(example_problems("x.md", ['`preset.json`: `"punch": {"scale": 1.15,}`\n'])), 1)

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


class Frontmatter(unittest.TestCase):
    """Every skill's name and description are valid YAML (#179: five descriptions with an unquoted `(PT: `)."""

    def test_every_skill_is_valid(self):
        skills = [path for path in SKILLS if os.path.basename(path) == "SKILL.md"]
        self.assertTrue(skills)
        bad = [p for path in skills for p in frontmatter_problems(rel(path), read(path))]
        self.assertEqual(bad, [], "\n".join(bad))

    def problems(self, value):
        return frontmatter_problems("x.md", ["---\n", "name: x\n", f"description: {value}\n", "---\n", "# X\n"])

    def test_a_value_yaml_reads_otherwise_names_its_line(self):
        """Each of these fails, or loses text, in a strict parser (checked by hand with Ruby's, Psych)."""
        for value in ("Cuts a video (PT: cortar)", "Cuts a video:", "Cuts a video #1", "[draft] cuts", "- cuts",
                      "`cuts.py` runs", "@author's cuts", '"on screen" text', '"the "on screen" text"', '"open',
                      '"a \\d in it"', "'the author's cuts'", "'cuts' (PT: cortar)", "Cuts\n  a video (PT: cortar)"):
            bad = self.problems(value)
            self.assertEqual(len(bad), 1, value)
            self.assertRegex(bad[0], r"^x\.md:3: ", value)

    def test_a_value_yaml_reads_as_written_passes(self):
        for value in ("Cuts the author's video, \"on screen\" too", "ratio 16:9, C#, -14 LUFS",
                      "-14 LUFS", '"Cuts (PT: cortar) #1, the author\'s"', '"the \\"on screen\\" text"',
                      "'the \"on screen\" text (PT: x)'", "'the author''s cuts'"):
            self.assertEqual(self.problems(value), [], value)

    def test_a_missing_part_is_named(self):
        self.assertEqual(frontmatter_problems("x.md", ["# X\n"]), ["x.md:1: no frontmatter between two `---` lines"])
        self.assertEqual(frontmatter_problems("x.md", ["---\n", "name: x\n", "description:\n", "---\n"]),
                         ["x.md:1: no `description: value` in the frontmatter"])


if __name__ == "__main__":
    unittest.main()
