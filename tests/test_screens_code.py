"""The `code` and `terminal` variants of the illustration style `screens`, without a browser: tests/screens_code.mjs
runs their plans (src/code-plan.ts, src/terminal-plan.ts), the editor's motion, the tokenizer and the colours in Node.
Content that would be lost or shrunk on screen is refused with what to change; what style.md says fits, fits. How it
looks once drawn is the opt-in tests/test_styles_lint.py's.

    bin/test tests.test_screens_code
"""
import json, os, random, re, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import screens_node
from screens_node import NEEDS, VERTICAL, WIDE, node_reads_types
from vtk import brand

THERE = -1000


def run(cases):
    return screens_node.run("screens_code.mjs", cases)


def plans(variant, contents, box=VERTICAL):
    return run([{"variant": variant, "content": js, "box": box} for js in contents])


def code(*steps, **fields):
    return "window.CONTENT = " + json.dumps({"file": "a.ts", "code": "one = 1;\ntwo = 2;\nthree = 3;", "steps": steps, **fields})


def term(*lines, **fields):
    return "window.CONTENT = " + json.dumps({"title": "shell", "lines": lines, **fields})


def rows(n, text="x"):
    return "\n".join(f"{text}{i}" for i in range(n))


CODE_REFUSED = [
    # what is wrong, content.js, what the message has to say
    ("unknown key", code(nope=1), 'unknown key "nope"'),
    ("no file name", code(file=" "), '"file" must be a text'),
    ("nothing at all", code(code=None), '"code" must be a text'),
    ("steps not a list", code(steps=3), '"steps" must be a list'),
    ("first line 0", code(firstLine=0), '"firstLine" must be a line number'),
    ("a misspelt name", "window.CONTENT = { file: 'a.ts', steps: [], code: window.kode };", '"code" is undefined'),
    ("nothing to do", code({"at": 2}), 'step 1: needs one of "type", "mark"'),
    ("two things at once", code({"at": 2, "mark": "one", "type": "x"}), "step 1: needs one of"),
    ("unknown step key", code({"at": 2, "highlight": "one"}), 'unknown key "highlight"'),
    ("time as a text", code({"at": "2", "mark": "one"}), 'step 1: "at" must be a number of seconds'),
    ("no such line", code({"at": 2, "mark": "four"}), 'step 1: no line has "four" at that point'),
    ("two such lines", code({"at": 2, "mark": "= "}), 'step 1: "=" is in 3 lines: write more of the one it means, or add which one it is from the top, "nth: 2" for the second'),
    ("more than there are", code({"at": 2, "mark": "=", "nth": 4}), '"nth" is 4, and 3 lines have "=" at that point'),
    ("the second of one", code({"at": 2, "mark": "two", "nth": 2}), '"nth" is 2, and only one line has "two"'),
    ("nth as a text", code({"at": 2, "mark": "=", "nth": "2"}), 'step 1: "nth" must be 1 or more'),
    ("nth of nothing", code({"at": 5, "type": "x", "nth": 2}), 'step 1: "nth" goes with "mark", "remove", "after" or "before"'),
    ("no such tone", code({"at": 2, "mark": "two", "tone": "red"}), 'step 1: "tone" must be "bad" or "good"'),
    ("a tone on a change", code({"at": 2, "remove": "two", "tone": "bad"}), 'step 1: "tone" goes with "mark"'),
    ("a line already removed", code({"at": 2, "remove": "two"}, {"at": 4, "mark": "two"}), 'step 2: no line has "two"'),
    ("a line not there yet", code({"at": 2, "mark": "four"}, {"at": 5, "type": "four = 4;"}), 'step 1: no line has "four"'),
    ("through goes up", code({"at": 2, "mark": "two", "through": "one"}), 'step 1: no line from "two = 2;" on has "one" at that point'),
    ("after with a mark", code({"at": 2, "mark": "two", "after": "one"}), '"after" says where'),
    ("after with a change", code({"at": 2, "remove": "two", "add": "x", "after": "one"}), '"after" says where'),
    ("before with a mark", code({"at": 2, "mark": "two", "before": "one"}), '"before" says where'),
    ("before and after", code({"at": 5, "type": "x", "before": "one", "after": "one"}), 'step 1: "after" or "before", not both'),
    ("before no line", code({"at": 5, "type": "x", "before": "four"}), 'step 1: no line has "four"'),
    ("through with typing", code({"at": 5, "type": "x", "through": "one"}), '"through" goes with'),
    ("empty text", code({"at": 5, "type": " \n "}), 'step 1: "type" must be a text'),
    ("too close to the start", code({"at": .1, "type": "four = 4;"}), 'step 1: "at" 0.1 is too close to what comes before it: 0.47 at the earliest'),
    ("28 characters typed faster than can be followed", code({"at": .5, "type": "x" * 28}), "0.6 at the earliest"),
    ("too close to the step above", code({"at": 2, "add": "a"}, {"at": 2.3, "mark": "two"}), 'step 2: "at" 2.3 is too close to what comes before it: 2.5 at the earliest'),
    ("a highlight gone at once", code({"at": 2, "mark": "one"}, {"at": 2.9, "mark": "two"}), 'step 2: "at" 2.9 is too close to the highlight before it, which stays 1 s at least: 3 at the earliest, or one highlight over both, with "through"'),
    ("a highlight gone for the typing", code({"at": 2, "mark": "one"}, {"at": 3.4, "type": "x"}), "which stays 1 s at least: 3.47 at the earliest"),
    ("during the entrance", code({"at": 2.3, "mark": "one"}, enter=2), "too close to what comes before it: 2.4 at the earliest"),
    ("lines on close words", code({"at": 17.9, "add": "a\nb\nc\nd"}, {"at": 18.7, "add": "e"}), 'steps 1 to 2 take 2.34 s to read one after another (5 lines), with 2.1 s left before the illustration ends (20 s): move steps 1 to 2 0.24 s earlier, or fewer lines'),
    ("three steps in the queue", code({"at": 5, "add": rows(6)}, {"at": 5.8, "add": "a"}, {"at": 6.6, "add": "b"}, code="one", leave=8),
     'steps 1 to 3 take 3.34 s to read one after another (8 lines), with 3 s left before "leave" (8): move steps 1 to 3 0.34 s earlier, or fewer lines, or a later "leave"'),
    ("no room to move the queue", code({"at": .5, "add": rows(6)}, {"at": 1.3, "add": "a"}, code="one", leave=3),
     'with 2.5 s left before "leave" (3): fewer lines, or a later "leave"'),
    ("the code there at enter", code(code=rows(11), enter=5, leave=6.1),
     'the code already there takes 4.34 s to read (11 lines), with 1.1 s left before "leave" (6.1): "enter" at 1.76 at the latest, or fewer lines, or a later "leave"'),
    ("the code there from the start", code(code=rows(11), leave=4.3), 'with 4.3 s left before "leave" (4.3): fewer lines, or a later "leave"'),
    ("a step over code still being read", code({"at": 2, "add": "a"}, code=rows(10), leave=4.2),
     'the code already there and step 1 take 4.34 s to read one after another (11 lines), with 4.2 s left before "leave" (4.2): fewer lines'),
    ("a step after leave", code({"at": 6, "mark": "one"}, leave=5), 'step 1: "at" 6 is not before "leave" (5)'),
    ("a step that can go nowhere", code({"at": .4, "add": "a"}, code="one", leave=1.2), 'too late to be read: a later "leave"'),
    ("no time at all", code(leave=.5), '"enter" 0 is less than 1 s before "leave" (0.5), too late to be read: a later "leave"'),
    ("a backtick of its own", "window.CONTENT = { file: 'a.ts', steps: [], code: `a = `b`; ${c}` };", "an unescaped backtick or ${ in the code"),
    ("a template's name", "window.CONTENT = { file: 'a.ts', steps: [], code: `a ${user}` };", "write \\` and \\${"),
    ("out of order", code({"at": 5, "mark": "one"}, {"at": 2, "mark": "two"}), "too close to the highlight before it"),
    ("past the end", code({"at": 21, "mark": "one"}), "past the illustration's end (20 s)"),
    ("no time to read it", code({"at": 19.5, "mark": "one"}), "less than 1 s before the illustration ends (20 s), too late to be read: 19 at the latest"),
    ("no time to read three lines", code({"at": 18.9, "type": "a\nb\nc"}), "less than 1.67 s before the illustration ends (20 s), too late to be read: 18.33 at the latest"),
    ("gone with the window", code({"at": 5, "mark": "one"}, leave=5.5), '4.5 at the latest, or a later "leave"'),
    ("a line too wide", code(code="x" * 29), "is 29 characters wide with its indent, 28 fit: break it in two"),
    ("a typed line too wide", code({"at": 9, "type": "  " + "x" * 27}), "is 29 characters wide with its indent, 28 fit"),
    ("too wide with two digits", code(code="x" * 28, firstLine=10), "28 characters wide with its indent, 27 fit"),
    ("too many lines", code(code=rows(12)), "12 lines, counting the ones the steps add and remove, and 11 fit"),
    ("too many with a step", code({"at": 9, "remove": "x3", "add": "y"}, code=rows(11)), "12 lines, counting"),
    ("a name too wide", code(file="src/components/session/session.ts"), '"file" ("src/components/session/session.ts")'),
]
TERM_REFUSED = [
    ("unknown key", term({"at": 2, "run": "ls"}, nope=1), 'unknown key "nope"'),
    ("no line", term(), '"lines" needs at least one line'),
    ("nothing to show", term({"at": 2}), 'line 1: needs one of "run", "print", "ok", "error"'),
    ("two things at once", term({"at": 2, "ok": "a", "error": "b"}), "line 1: needs one of"),
    ("empty text", term({"at": 2, "print": " "}), 'line 1: "print" must be a text'),
    ("empty title", term({"at": 2, "print": "a"}, title=""), '"title" must be a text'),
    ("empty prompt", term({"at": 2, "print": "a"}, prompt=" "), '"prompt" must be a text'),
    ("two commands in one", term({"at": 5, "run": "ls\npwd"}), "line 1: one command each"),
    ("a mark and no text", term({"at": 5, "ok": "✓ "}), 'line 1: "ok" must be a text'),
    ("typed too fast", term({"at": .1, "run": "npm test"}), 'line 1: "at" 0.1 is too close to what comes before it: 0.2 at the earliest'),
    ("typed before the prompt is back", term({"at": 2, "print": "a"}, {"at": 2.3, "run": "ls"}), 'line 2: "at" 2.3 is too close to what comes before it: 2.6 at the earliest'),
    ("out of order", term({"at": 5, "print": "a"}, {"at": 4, "print": "b"}), "is before the line above it"),
    ("there, after one that isn't", term({"at": 5, "print": "a"}, {"at": 1, "print": "b"}, enter=2), "is before the line above it"),
    ("during the entrance", term({"at": 2.1, "print": "a"}, enter=2), 'too close to "enter": 2.4 at the earliest'),
    ("past the end", term({"at": 21, "print": "a"}), "past the illustration's end (20 s)"),
    ("no time to read it", term({"at": 19.5, "print": "a"}), "too late to be read: 19 at the latest"),
    ("gone with the window", term({"at": 5, "print": "a"}, leave=5.5), '4.5 at the latest, or a later "leave"'),
    ("no time to read two rows", term({"at": 18.8, "print": "a\nb"}), "less than 1.34 s before the illustration ends (20 s), too late to be read: 18.66 at the latest"),
    ("no time to read nine lines", term(*[{"at": 19, "print": "a"}] * 9), "lines 1 to 9 take 3.67 s to read one after another (9 rows), with 1 s left before the illustration ends (20 s): move lines 1 to 9 2.67 s earlier, or fewer rows"),
    ("nine lines with no time for them", term(*[{"at": 3, "print": "a"}] * 9, leave=3.5), 'with 0.5 s left before "leave" (3.5): fewer rows, or a later "leave"'),
    ("a line after leave", term({"at": 1, "print": "a"}, {"at": 6, "print": "b"}, leave=5), 'line 2: "at" 6 is not before "leave" (5)'),
    ("there on the word that opens it", term(*[{"at": 18, "print": "a"}] * 9, enter=18), 'move "enter" and lines 1 to 9 1.67 s earlier'),
    ("lines on close words", term({"at": 18, "print": "a\nb\nc"}, {"at": 18.4, "print": "d"}, {"at": 18.8, "ok": "e"}, {"at": 19, "ok": "f"}), "lines 1 to 4 take 2.67 s to read one after another (6 rows), with 2 s left"),
    ("too much there at once", term(*[{"at": 0, "print": "a"}] * 9, enter=18), '"enter" at 16.33 at the latest'),
    ("over two rows", term({"at": 5, "print": "word " * 14}), "takes 3 rows, 2 at most (28 characters each)"),
    ("a word too wide", term({"at": 5, "print": "ok"}, {"at": 6, "print": "  see " + "x" * 27}), 'line 2: "' + "x" * 27 + '" is 27 characters in one word, 26 fit: shorten it'),
    ("too many rows", term({"at": 5, "print": rows(12)}), "12 rows, 11 fit"),
    ("a prompt too wide", term({"at": 5, "run": "ls"}, prompt="~/projects/login-service $"), '"prompt"'),
    ("a title too wide", term({"at": 5, "run": "ls"}, title="the login service of the shop"), '"title"'),
]


@unittest.skipUnless(node_reads_types(), NEEDS)
class Refused(unittest.TestCase):
    def table(self, variant, table):
        for (name, _, message), r in zip(table, plans(variant, [js for _, js, _ in table]), strict=True):
            with self.subTest(name):
                self.assertIn(message, r.get("refused", "(accepted)"))

    def accepted(self, variant, contents, box=VERTICAL):
        out = plans(variant, contents, box)
        for js, r in zip(contents, out, strict=True):
            self.assertNotIn("refused", r, js)
        return [r["plan"] for r in out]

    def test_code_that_would_be_lost_says_what_to_change(self):
        self.table("code", CODE_REFUSED)

    def test_output_that_would_be_lost_says_what_to_change(self):
        self.table("terminal", TERM_REFUSED)

    def test_the_times_it_names_are_accepted(self):
        self.accepted("code", [
            code({"at": .47, "type": "four = 4;"}), code({"at": 2, "add": "a"}, {"at": 2.5, "mark": "two"}),
            code({"at": 2, "mark": "one"}, {"at": 3, "mark": "two"}, {"at": 4.47, "type": "x"}), code({"at": .6, "type": "x" * 28}),
            code({"at": 2.4, "mark": "one"}, enter=2), code({"at": 17.5, "add": "a\nb\nc\nd"}, {"at": 18, "mark": "one"}),
            code({"at": 19, "mark": "one"}), code({"at": 18.33, "type": "a\nb\nc"}), code({"at": 4.5, "mark": "one"}, leave=5.5)])
        self.accepted("terminal", [
            term({"at": .2, "run": "npm test"}), term({"at": 2, "print": "a"}, {"at": 2.6, "run": "ls"}),
            term({"at": 2.4, "print": "a"}, enter=2), term({"at": 19, "print": "a"}), term({"at": 4.5, "print": "a"}, leave=5.5),
            term(*[{"at": 16.33, "print": "a"}] * 9), term(*[{"at": 0, "print": "a"}] * 9, enter=16.33),
            term({"at": 1, "run": "ls"}, {"at": 1.57, "print": "a"}, {"at": 2.17, "run": "ls"})])

    def test_ordinary_talk_over_code_that_stays_is_accepted(self):
        self.accepted("code", [
            code({"at": 1, "mark": "x1", "through": "x9"}, code=rows(11), leave=4.34),
            code({"at": .5, "mark": "x1"}, {"at": 2, "mark": "x5"}, {"at": 3.4, "mark": "x9"}, code=rows(11), leave=4.4),
            code({"at": 2, "remove": "x3", "add": "y"}, code=rows(10), leave=4.4)])

    def test_the_moves_it_names_are_accepted(self):
        """Any time or move named for what is read too late, over contents made at random, works as it is written."""
        rnd, cases = random.Random(175), []
        for n in range(3000):
            variant = ("code", "terminal")[n % 2]
            enter = rnd.choice([0, 0, round(rnd.uniform(.1, 4), 2)])
            t, items = enter + rnd.choice([0, .4, .7, 1.5]), []
            for _ in range(rnd.randint(0 if variant == "code" else 1, 4)):
                k = rnd.choice(["mark", "add", "type"] if variant == "code" else ["run", "print", "ok"])
                text = "one" if k == "mark" else "ls" if k == "run" else rows(rnd.randint(1, 3), "y")
                items.append({"at": round(t, 2), k: text})
                t += rnd.uniform(0, 1.6)
            c = {"enter": enter} if enter else {}
            if rnd.random() < .5:
                c["leave"] = round(max(enter + 1, t + rnd.uniform(-.5, 1.5)), 2)
            c.update({"file": "a.ts", "code": "one\n" + rows(rnd.randint(1, 9)), "steps": items} if variant == "code"
                     else {"title": "shell", "lines": items})
            cases.append((variant, c, round(max(enter + 1, c.get("leave", 0), t) + rnd.uniform(.1, 1.5), 2)))
        # tall enough for every line: only the times can be wrong
        ask = lambda cases: run([{"variant": v, "content": "window.CONTENT = " + json.dumps(c), "box": {**VERTICAL, "h": 2000, "duration": d},
                                  "check": True} for v, c, d in cases])
        moved, kinds = [], {"steps": 0, "latest": 0, "enter": 0, "both": 0, "none": 0}
        for (v, c, d), r in zip(cases, ask(cases), strict=True):
            why = r.get("refused", "")
            self.assertNotRegex(why, r"(^|\s)-\d")
            if not re.search("to read|to be read", why):
                self.assertRegex(why, "^$|too close|is not before")
                continue
            items = c["steps" if v == "code" else "lines"]
            group = re.search(r'move ("enter" and )?(?:step|line)s? (\d+)(?: to (\d+))? ([\d.]+) s earlier', why)
            latest = re.search(r'("enter" at )?([\d.]+) at the latest', why)
            if group:
                first, last, by = int(group[2]), int(group[3] or group[2]), float(group[4])
                items = [{**x, "at": round(x["at"] - by, 2)} if first <= i <= last else x for i, x in enumerate(items, 1)]
                c = {**c, **({"enter": round(c["enter"] - by, 2)} if group[1] else {})}
                kinds["both" if group[1] else "steps"] += 1
            elif latest and latest[1]:
                c = {**c, "enter": float(latest[2])}
                kinds["enter"] += 1
            elif latest:
                items = items[:-1] + [{**items[-1], "at": float(latest[2])}]
                kinds["latest"] += 1
            else:
                self.assertRegex(why, 'fewer|a longer illustration|a later "leave"')
                kinds["none"] += 1
                continue
            moved.append((v, {**c, "steps" if v == "code" else "lines": items}, d, why))
        self.assertGreater(min(kinds.values()), 20, kinds)
        for (v, c, d, why), r in zip(moved, ask([m[:3] for m in moved]), strict=True):
            self.assertNotIn("refused", r, (why, c, d))

    def test_what_style_md_says_fits_does_and_not_one_more(self):
        with open(os.path.join(screens_node.STYLE, "style.md"), encoding="utf-8") as f:
            table = {k: [int(x) for x in re.findall(r"\d+", line)]
                     for k, line in re.findall(r"(?m)^ *\| `(code|terminal)` (\|.*)$", f.read())}
        r1, c1, r2, c2 = table["code"]
        for box, n, w in ((VERTICAL, r1, c1), (WIDE, r2, c2)):
            full = "\n".join(["x" * w] + [f"y{i}" for i in range(n - 1)])
            narrow = "\n".join(["x" * (w - 1)] + [f"y{i}" for i in range(n - 1)])
            few = "\n".join(["x" * w] + [f"y{i}" for i in range(8)])
            ok, more, wide = plans("code", [code(code=narrow), code(code=narrow + "\nz"), code(code=full)], box)
            self.assertEqual(ok["plan"]["m"]["s"], 40)
            self.assertIn(f"{n + 1} lines", more["refused"])
            self.assertIn(f"{w - 1} fit", wide["refused"])
            self.accepted("code", [code(code=few)], box)
        r1, c1, cmd1, r2, c2, cmd2 = table["terminal"]
        for box, n, w, cmd in ((VERTICAL, r1, c1, cmd1), (WIDE, r2, c2, cmd2)):
            out = "\n".join(["x" * w] * n)
            ok, more, wide = plans("terminal", [term({"at": 5, "print": t}) for t in (out, out + "\nz", "x" * (w + 1))], box)
            self.assertEqual(ok["plan"]["m"]["s"], 40)
            self.assertIn(f"{n + 1} rows", more["refused"])
            self.assertIn(f"{w} fit", wide["refused"])
            ok, wide = plans("terminal", [term({"at": 9, "run": "x" * k}) for k in (cmd, cmd + 1)], box)
            self.assertEqual(len(ok["plan"]["lines"][0]["rows"]), 1)
            self.assertIn("refused", wide)

    def test_a_line_is_named_by_a_whole_line_before_a_part_of_one(self):
        p, = self.accepted("code", [code({"at": 2, "mark": "}"}, code="if (a) { b }\n}")])
        self.assertEqual(p["marks"][0]["from"], 1)

    def test_one_of_several_lines_alike(self):
        """A name every line shares: "nth" counts from the top what is still in the file, "through" goes down."""
        two = "function a() {\n  save();\n}\nfunction b() {\n  save();\n}"
        p, q = self.accepted("code", [
            code({"at": 2, "mark": "function b", "through": "}"}, {"at": 4, "mark": "function a", "through": "}"},
                 {"at": 6, "mark": "save();", "nth": 2}, code=two),
            code({"at": 2, "remove": "save();", "nth": 1}, {"at": 4, "mark": "save();"}, {"at": 9, "type": "// end", "after": "}", "nth": 2}, code=two)])
        self.assertEqual([(k["from"], k["to"]) for k in p["marks"]], [(3, 5), (0, 2), (4, 4)])
        self.assertEqual([(k["from"], k["to"]) for k in q["marks"]], [(4, 4)])
        self.assertEqual(q["rows"][6]["text"], "// end")

    def test_a_line_goes_above_the_first_one(self):
        two = "save();\nsave();"
        p, q, r = self.accepted("code", [
            code({"at": 5, "type": "import a;", "before": "one"}), code({"at": 5, "add": "x", "before": "save();", "nth": 2}, code=two),
            code({"at": 2, "remove": "one"}, {"at": 5, "add": "x", "before": "two"})])
        self.assertEqual([x["text"] for x in p["rows"]], ["import a;", "one = 1;", "two = 2;", "three = 3;"])
        self.assertEqual([x["text"] for x in q["rows"]], ["save();", "x", "save();"])
        self.assertEqual([x["text"] for x in r["rows"]], ["one = 1;", "x", "two = 2;", "three = 3;"])

    def test_the_gutter_is_as_wide_as_the_highest_number(self):
        """Nine lines and a change: ten rows, and no number over 9."""
        p, q = self.accepted("code", [code({"at": 5, "remove": "x3", "add": "y"}, code=rows(9)), code({"at": 5, "add": "y"}, code=rows(9))])
        self.assertEqual((p["digits"], q["digits"]), (1, 2))

    def test_the_text_starts_on_the_headers_margin_and_the_sign_is_the_numbers(self):
        for box in (VERTICAL, WIDE):
            (c,), (t,) = self.accepted("code", [code()], box), self.accepted("terminal", [term({"at": 5, "print": "a"})], box)
            self.assertEqual([c["m"]["pad"], t["m"]["pad"]], [c["win"]["headPad"]] * 2)
            m = c["m"]
            before, after = m["signX"] - m["pad"] - c["digits"] * m["cell"], m["codeX"] - m["signX"] - m["cell"]
            self.assertGreater(before, 0)
            self.assertLess(before, after)

    def test_line_breaks_around_a_backtick_block_are_not_lines(self):
        p, q = self.accepted("code", [code({"at": 9, "type": "\na\n\n  b\n"}, code="\none\n"), code({"at": 9, "type": "\na"}, code="one")])
        self.assertEqual([r["text"] for r in p["rows"]], ["one", "a", "", "  b"])
        self.assertEqual([r["text"] for r in q["rows"]], ["one", "", "a"])  # one on purpose

    def test_a_tab_is_two_spaces(self):
        p, = self.accepted("code", [code({"at": 9, "type": "\tb"}, code="a\n\tc")])
        self.assertEqual([r["text"] for r in p["rows"]], ["a", "  c", "  b"])
        p, = self.accepted("terminal", [term({"at": 5, "print": "a\n\tb"})])
        self.assertEqual(p["lines"][0]["rows"], ["a", "  b"])

    def test_a_long_line_fills_its_row_and_keeps_its_indent(self):
        """28 characters a row, a command 27: every row takes the words that fit, as a terminal does."""
        p, = self.accepted("terminal", [term(
            {"at": 5, "run": "deploy --env production --region south"}, {"at": 7, "print": "  expected 8 hours and got a quarter"})])
        self.assertEqual([x["rows"] for x in p["lines"]],
                         [["deploy --env production", "--region south"], ["  expected 8 hours and got a", "  quarter"]])

    def test_the_prompt_comes_back_only_with_a_row_for_it(self):
        p, *full = self.accepted("terminal", [term({"at": 5, "print": rows(n)}) for n in (8, 9, 11)])
        self.assertEqual(p["back"], {"row": 8, "f": 158})
        for q in [p] + full:
            self.assertLessEqual(q["h"], VERTICAL["h"] - 2 * VERTICAL["margin"])
        for q in full:
            self.assertNotIn("back", q)

    def test_a_long_output_line_takes_a_second_row(self):
        p, = self.accepted("terminal", [term({"at": 5, "print": "expected 8 hours and got a quarter of one"}, {"at": 7, "ok": "✓ done"})])
        self.assertEqual([len(x["rows"]) for x in p["lines"]], [2, 1])
        self.assertEqual([x["row"] for x in p["lines"]], [0, 2])
        self.assertEqual(p["lines"][1]["rows"], ["done"])  # the window draws the mark


@unittest.skipUnless(node_reads_types(), NEEDS)
class Motion(unittest.TestCase):
    """Frame by frame: the examples, and code with every kind of step."""
    @classmethod
    def setUpClass(cls):
        every = code({"at": 2, "mark": "one", "through": "two"}, {"at": 4, "remove": "one", "through": "two", "add": "1\n2\n3"},
                     {"at": 8, "type": "  four\nfive", "after": "2"}, {"at": 10, "remove": "2"}, {"at": 12, "add": "six"},
                     {"at": 14, "mark": "six"}, firstLine=8)
        cases = [(js, box) for js in (screens_node.example("code"), every) for box in (VERTICAL, WIDE)]
        cls.runs = run([{"variant": "code", "content": js, "box": box} for js, box in cases])
        cls.terms = run([{"variant": "terminal", "content": screens_node.example("terminal"), "box": b} for b in (VERTICAL, WIDE)])
        for r in cls.runs + cls.terms:
            assert "plan" in r, r

    def test_the_window_is_whole_and_holds_every_line(self):
        for r in self.runs + self.terms:
            p, m = r["plan"], r["plan"]["m"]
            self.assertGreaterEqual(p["y"], p["win"]["boxH"] / 2 - p["win"]["maxH"] / 2)
            self.assertGreaterEqual(m["s"], 40)
        for r in self.runs:
            m = r["plan"]["m"]
            floor = r["plan"]["h"] - r["plan"]["win"]["headH"] - 4 - m["padY"]
            for fr in r["frames"]:
                self.assertLessEqual(fr["rows"][-1]["top"] + fr["rows"][-1]["height"], floor + .01)

    def test_a_line_shows_only_with_its_slot_open(self):
        """No text over another line: the slot is all but open when the text starts, and full on its frame."""
        for r in self.runs:
            lineH = r["plan"]["m"]["lineH"]
            for fr in r["frames"]:
                for i, (row, at) in enumerate(zip(r["plan"]["rows"], fr["rows"])):
                    if at["typed"] and at["opacity"] and fr["f"] >= row["open"]:
                        self.assertGreater(at["height"], lineH * .85, (fr["f"], i))
                    if fr["f"] >= max(row["begun"], row.get("added", THERE)):
                        self.assertAlmostEqual(at["height"], lineH, msg=(fr["f"], i))

    def test_everything_of_a_step_is_there_on_its_frame(self):
        seen = {"typed": 0, "added": 0, "removed": 0}
        for r in self.runs:
            for i, row in enumerate(r["plan"]["rows"]):
                if "times" in row and row["times"]:
                    f = -(-row["times"][-1] // 1)
                    seen["typed"] += 1
                    self.assertEqual(r["frames"][int(f)]["rows"][i]["typed"], len(row["text"]))
                for k in ("added", "removed"):
                    if k in row:
                        seen[k] += 1
                        at = r["frames"][row[k]]["rows"][i]
                        self.assertEqual(at["opacity" if k == "added" else "removed"], 1)
        self.assertTrue(all(seen.values()), seen)
        p = self.runs[0]["plan"]  # the example types a line for 9.6 s
        typed = next(x for x in p["rows"] if "times" in x)
        self.assertLessEqual(typed["times"][-1], 9.6 * 30)

    def test_the_numbers_are_the_files(self):
        """At rest, what counts is numbered from firstLine on with no gap; a removed line keeps the one it had."""
        for r in self.runs:
            p, last = r["plan"], r["frames"][-1]["rows"]
            now = [at["number"] for row, at in zip(p["rows"], last) if "removed" not in row]
            self.assertEqual(now, list(range(p["first"], p["first"] + len(now))))

    def test_a_removed_line_keeps_its_number_through_every_change(self):
        """Counted by hand: the numbers on screen 1 s after each step, None before a line is there."""
        seven = "\n".join(f"l{i}" for i in range(1, 8))
        cases = [
            # change line 6, then replace 3 to 6 by two lines, then remove line 1
            (code({"at": 2, "remove": "l6", "add": "new6"}, {"at": 4, "remove": "l3", "through": "new6", "add": "a\nb"},
                  {"at": 6, "remove": "l1"}, code=seven),
             ["l1", "l2", "l3", "l4", "l5", "l6", "new6", "a", "b", "l7"],
             [[1, 2, 3, 4, 5, 6, 6, None, None, 7], [1, 2, 3, 4, 5, 6, 6, 3, 4, 5], [1, 1, 3, 4, 5, 6, 6, 2, 3, 4]]),
            # change line 2, remove line 1, then type a line on top of what was line 3
            (code({"at": 2, "remove": "l2", "add": "new2"}, {"at": 4, "remove": "l1"}, {"at": 7, "type": "x", "after": "new2"},
                  code="l1\nl2\nl3"),
             ["l1", "l2", "new2", "x", "l3"],
             [[1, 2, 2, None, 3], [1, 2, 1, None, 2], [1, 2, 1, 2, 3]]),
        ]
        for (js, texts, want), r in zip(cases, run([{"variant": "code", "content": js, "box": VERTICAL} for js, _, _ in cases]), strict=True):
            self.assertEqual([x["text"] for x in r["plan"]["rows"]], texts)
            at = [step["at"] for step in json.loads(js.split(" = ", 1)[1])["steps"]]
            self.assertEqual([[x.get("number") for x in r["frames"][(t + 1) * 30]["rows"]] for t in at], want)

    def test_a_highlight_leaves_the_diff_its_colors(self):
        """Over a plain line, a removed one, an added one and a plain one: it fills the first and the last."""
        r, = run([{"variant": "code", "box": VERTICAL, "content": code(
            {"at": 2, "remove": "two", "add": "2"}, {"at": 4, "mark": "one", "through": "three"}, {"at": 6, "mark": "2"},
            {"at": 8, "mark": "three"}, {"at": 10, "remove": "three"})}])
        lineH, frames = r["plan"]["m"]["lineH"], r["frames"]
        fills = lambda t, k: [(b["top"], b["height"], b["opacity"]) for b in frames[round(t * 30)]["marks"][k]["fills"]]
        self.assertEqual(fills(5, 0), [(0, lineH, 1), (3 * lineH, lineH, 1)])
        self.assertEqual(fills(7, 1), [])
        self.assertEqual(frames[210]["marks"][1]["width"], 1)  # the bar is there
        self.assertEqual(fills(9, 2), [(3 * lineH, lineH, 1)])
        self.assertEqual(fills(10, 2), [])  # removed while still lit: the red takes over
        plain, = run([{"variant": "code", "box": VERTICAL, "content": code({"at": 2, "mark": "one", "through": "three"})}])
        self.assertEqual([b["height"] for b in plain["frames"][90]["marks"][0]["fills"]], [3 * lineH])  # one block, no seam

    def test_a_wrong_line_is_red_until_it_is_removed(self):
        """The highlight's red, then the removed line's: at every frame one of them is whole."""
        one, two = run([{"variant": "code", "box": VERTICAL, "content": code(
            {"at": 2, "mark": "two", "tone": "bad", **more}, {"at": 4, "remove": "two", "add": "2"})} for more in ({}, {"through": "three"})])
        self.assertEqual([k["tone"] for k in one["plan"]["marks"]], ["bad"])
        for fr in one["frames"][70:]:
            mark, row = fr["marks"][0], fr["rows"][1]
            fill = sum(b["opacity"] for b in mark["fills"]) * mark["opacity"]
            self.assertEqual(max(fill, row["removed"]), 1, fr["f"])
        self.assertLess(two["plan"]["marks"][0]["until"], 120)  # it is over a line that stays, too: it goes as any other

    def test_a_highlight_is_over_its_line_on_its_frame_and_goes_with_the_next_step(self):
        n = 0
        for r in self.runs:
            # what each later step changes first: a line's slot opening, a line removed, another highlight
            starts = [f for x in r["plan"]["rows"] for f in (x["open"], x.get("removed", THERE))] + [k["f"] for k in r["plan"]["marks"]]
            for i, k in enumerate(r["plan"]["marks"]):
                n += 1
                on = r["frames"][k["f"]]["marks"][i]
                self.assertGreater(on["width"], .85)
                self.assertEqual(on["opacity"], 1)
                self.assertEqual(r["frames"][k["f"] - 3]["marks"][i]["width"], 0)
                self.assertGreaterEqual(min(k["until"], 600) - k["f"], 30)
                gone = [fr["f"] for fr in r["frames"] if fr["marks"][i]["opacity"] == 0]
                later = [f for f in starts if f > k["f"]]
                self.assertEqual(bool(gone), bool(later))  # the last step's stays
                if later:
                    self.assertLessEqual(gone[0], (k["until"] if k.get("tone") == "bad" else min(later)) + 6)
        self.assertGreater(n, 4)

    def test_typing_after_a_highlight_goes_faster_rather_than_cut_it(self):
        slow, fast = run([{"variant": "code", "box": VERTICAL, "content": code({"at": 2, "mark": "one"}, {"at": t, "type": "x" * 20})}
                          for t in (9, 3.8)])
        self.assertEqual(fast["plan"]["marks"][0]["until"], 90)
        took = [r["plan"]["rows"][-1]["times"][-1] - r["plan"]["rows"][-1]["begun"] for r in (slow, fast)]
        self.assertGreater(took[0], took[1] + 5)

    def test_a_window_at_rest_carries_no_transform(self):
        """Even one of 0 px made text a shade off by the frames drawn before (tests/test_styles_lint.py, order)."""
        still, never, moving = run([{"window": {"enter": 30, "leave": 90, "frames": [42, 60, 90]}},
                                    {"window": {"frames": [0, 60]}}, {"window": {"enter": 30, "leave": 90, "frames": [31, 95]}}])
        self.assertEqual(still + never, [{}] * 5)
        for style in moving:
            self.assertIn("translateY", style["transform"])

    def test_the_caret_is_at_the_line_being_typed(self):
        for r in self.runs:
            for fr in r["frames"]:
                typing = [i for i, x in enumerate(r["plan"]["rows"]) if x.get("times") and x["begun"] <= fr["f"] < x["times"][-1]]
                if typing:
                    self.assertEqual(fr["caret"], typing[-1])
            # the next step takes it away
        self.assertEqual(self.runs[2]["frames"][-1]["caret"], -1)

    def test_a_command_is_typed_after_its_prompt_and_all_there_when_entered(self):
        n = 0
        for r in self.terms:
            lines = r["plan"]["lines"]
            for prev, x in zip([None] + lines, lines):
                if x["kind"] != "run":
                    continue
                n += 1
                self.assertGreaterEqual(x["times"][0][0], x["shows"] + 4)
                self.assertLess(x["times"][-1][-1], x["f"])
                if prev:
                    self.assertGreater(x["shows"], prev["f"])
            self.assertEqual(r["plan"]["back"]["row"], sum(len(x["rows"]) for x in lines))
        self.assertEqual(n, 4)


    def test_an_output_shows_from_its_command_on(self):
        """On its command's own `at` too: nothing is printed while the command is still being typed."""
        r, = run([{"variant": "terminal", "box": VERTICAL, "content": term(
            {"at": 2, "run": "ls"}, {"at": 2, "print": "a"}, {"at": 2.05, "print": "b"}, {"at": 5, "ok": "c"})}])
        self.assertEqual([x["shows"] for x in r["plan"]["lines"][1:]], [60, 60, 146])
        self.assertLess(r["plan"]["lines"][0]["times"][-1][-1], 60)


@unittest.skipUnless(node_reads_types(), NEEDS)
class Syntax(unittest.TestCase):
    def tokens(self, *cases):
        return run([{"file": f, "lines": lines} for f, lines in cases])

    def kinds(self, file, line):
        (toks,), = self.tokens((file, [line]))
        return {t["text"].strip(): t["kind"] for t in toks}

    def test_the_lines_come_back_whole(self):
        lines = ["", "  const a = `x ${b}`; // ção 🙂", "/* open", "still */ let c = 'it\\'s';", "'never closed", "\\", "x = \"a\\", "🙂é≤ 0x1F 1_000.5e3"]
        files = ["a.ts", "a.py", "a.json", "a.sql", "a.sh", "a.rs", "Makefile"]
        for file, out in zip(files, self.tokens(*[(f, lines) for f in files])):
            self.assertEqual(["".join(t["text"] for t in toks) for toks in out], lines, file)

    def test_each_language(self):
        for file, line, want in (
            ("a.ts", "const n = 0.25; // x", {"const": "keyword", "n": "name", "0.25": "number", "// x": "comment"}),
            ("a.TSX", "return 'a // b'", {"return": "keyword", "'a // b'": "string"}),
            ("a.py", "def f(): return None # x", {"def": "keyword", "None": "number", "# x": "comment"}),
            ("a.json", '{"a": "b", "c": true}', {'"b"': "string", "true": "number", '"a"': "name"}),
            ("a.sql", "SELECT id FROM t -- x", {"SELECT": "keyword", "id": "name", "FROM": "keyword", "-- x": "comment"}),
            ("a.js", "[...new Set(x)]", {"new": "keyword", "Set": "name"}),
            ("a.sh", "if true; then echo a#b # x", {"if": "keyword", "true": "number", "# x": "comment"}),
        ):
            got = self.kinds(file, line)
            self.assertEqual({k: got.get(k) for k in want}, want, got)

    def test_a_property_named_like_a_keyword_is_a_name(self):
        self.assertNotIn("keyword", self.kinds("a.ts", "a.delete({ type: 1 })").values())

    def test_an_escaped_quote_does_not_end_its_string(self):
        self.assertEqual(self.kinds("a.ts", r"f('it\'s', if)")[r"'it\'s'"], "string")

    def test_a_comment_and_a_string_over_several_lines(self):
        js, py = self.tokens(("a.js", ["/* a", "const b", "*/ const c"]), ("a.py", ['"""a', "def b", '"""', "def c"]))
        self.assertEqual([js[1][0]["kind"], js[2][0]["kind"], js[2][1]["kind"]], ["comment", "comment", "keyword"])
        self.assertEqual([py[1][0]["kind"], py[3][0]["kind"]], ["string", "keyword"])

    def test_another_language_is_plain_text(self):
        for f in ("a.rs", "Makefile", "notes.txt"):
            (toks,), = self.tokens((f, ["let x = 'a'; // b"]))
            self.assertEqual([t["kind"] for t in toks], ["name"], f)

    def test_style_md_names_every_language(self):
        with open(os.path.join(screens_node.STYLE, "style.md"), encoding="utf-8") as f:
            said = f.read().split("Syntax colors", 1)[1].split("plain text", 1)[0]
        with open(os.path.join(screens_node.STYLE, "src", "tokens.ts"), encoding="utf-8") as f:
            table = re.search(r"(?s)LANGUAGES: Record[^{]*\{(.*?)\n\}", f.read()).group(1)
        have = set(re.findall(r"(\w+)(?=:|,)", re.sub(r": \w+", ":", table)))
        self.assertEqual(have, set(re.findall(r"`(\w+)`", said)) - {"file"})

    def test_every_color_reads_on_every_ground(self):
        dark = {k: brand.load(None)["colors"][k] for k in ("surface", "ink", "muted", "accent", "success", "danger")}
        light = {"surface": "#FFFFFF", "ink": "#1B1F2A", "muted": "#8A90A0", "accent": "#F5A623", "success": "#34C759", "danger": "#FF3B30"}
        dark, light = ({**{k: v for k, v in b.items() if k != "accent"}, "accentText": b["accent"]} for b in (dark, light))
        for b, out in zip((dark, light), run([{"brand": b} for b in (dark, light)])):
            self.assertEqual({k: v for k, v in out.items() if v < 4.5}, {}, b)
            self.assertGreater(len(out), 30)

    def test_what_is_written_in_the_accent_starts_from_its_text_color(self):
        """The keywords, the numbers and the prompt (the keywords' color): --accent-text, never the raw accent."""
        with open(os.path.join(screens_node.STYLE, "src", "colors.ts"), encoding="utf-8") as f: src = f.read()
        self.assertNotRegex(src, r"L\.accent\b")
        with open(os.path.join(screens_node.STYLE, "src", "look.ts"), encoding="utf-8") as f:
            self.assertIn("accentText: slot('accent-text')", f.read())


if __name__ == "__main__":
    unittest.main()
