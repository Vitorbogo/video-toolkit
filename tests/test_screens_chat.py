"""The `chat` variant of the illustration style `screens`, without a browser: tests/screens_chat.mjs runs its plan
(src/chat-plan.ts) and motion (src/cinetic/thread.ts) in Node. Content that would be lost on screen is refused with what
to change; a sent message stays readable on its way, and no message rests cut. How it looks once drawn is the opt-in
tests/test_styles_lint.py's.

    bin/test tests.test_screens_chat
"""
import json, os, re, shutil, subprocess, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLE = os.path.join(ROOT, "presets", "illustration", "styles", "screens", "content", "chat.js")
VERTICAL = {"w": 882, "h": 850, "margin": 30, "duration": 20}
WIDE = {"w": 1392, "h": 1080, "margin": 48, "duration": 20}


def node_reads_types():
    """Node 22.18 is the first to run a .ts file as it is. On GitHub these tests run or fail, never skip."""
    if os.environ.get("GITHUB_ACTIONS"):
        return True
    if not shutil.which("node"):
        return False
    major, minor = map(int, re.match(r"v(\d+)\.(\d+)", subprocess.run(
        ["node", "--version"], capture_output=True, text=True).stdout).groups())
    return (major, minor) >= (22, 18)


def run(cases):
    r = subprocess.run(["node", "--disable-warning=ExperimentalWarning", os.path.join(ROOT, "tests", "screens_chat.mjs")],
                       input=json.dumps(cases), capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


def them(at, text="All good"):
    return {"at": at, "from": "them", "text": text}


def me(at, text="Thank you"):
    return {"at": at, "from": "me", "text": text}


def content(*messages, **fields):
    return "window.CONTENT = " + json.dumps({"person": "Ana", "placeholder": "Message", "messages": messages, **fields})


THREE_LINES = "Send me the report before the meeting, with the numbers"  # as a "me" on the vertical panel
REFUSED = [
    # what is wrong, content.js, what the message has to say
    ("unknown key", content(them(1), nope=1), 'unknown key "nope"'),
    ("syntax error", 'window.CONTENT = { person: "Ana" placeholder: "Message" };', "did not load: look for an unescaped quote"),
    ("not an object", "window.CONTENT = 3;", "CONTENT must be an object"),
    ("no message", content(), "at least one message"),
    ("empty text", content(them(1, "  ")), 'message 1: "text" must be a text'),
    ("from someone else", content({"at": 1, "from": "you", "text": "Hi"}), '"from" must be "me" or "them"'),
    ("time as a text", content({"at": "1", "from": "me", "text": "Hi"}), '"at" must be a number of seconds'),
    ("time before the start", content(me(-1)), '"at" must be a number of seconds, 0 or more'),
    ("over three lines", content(me(9, THREE_LINES + " " + THREE_LINES)), "3 at most: shorten it"),
    ("word too wide", content(me(9, "x" * 40)), "a word wider than its line"),
    ("name too wide", content(them(1), person="Maria Aparecida dos Santos Oliveira"), '"person"'),
    ("day too wide", content(them(1), day="Wednesday, the 23rd of December"), '"day"'),
    ("past the end", content(them(1), them(21)), "past the illustration's end (20 s)"),
    ("too close", content(them(5), them(5.3)), "message 2: \"at\" 5.3 is too close to what comes before it: 5.67 at the earliest"),
    ("out of order", content(them(5), me(2)), "too close to what comes before it"),
    ("there, after one that isn't", content(them(5), them(1), enter=2), "is before the message above it"),
    # lost on screen, though nothing in the content is wrong by itself
    ("lands on the last frame", content(them(1), them(20)), 'message 2: "at" 20 is less than 1 s before the illustration ends (20 s), too late to be read: 19 at the latest'),
    ("lands just before the end", content(them(1), me(19.95)), "19 at the latest"),
    ("the window never shows", content(them(1), enter=30), '"enter" 30 is less than 1 s before the illustration ends'),
    ("the window shows at the end", content(them(1), enter=19.99), '"enter" 19.99 is less than 1 s'),
    ("the window leaves at once", content(them(1), them(5), leave=5.02), 'message 2: "at" 5 is less than 1 s before "leave" (5.02), too late to be read: 4.02 at the latest, or a later "leave"'),
    ("leave after the end", content(them(1), leave=20), '"leave" 20 is not before the illustration\'s end'),
    ("read cut by leave", content(them(1), me(5), read="Read", leave=6.5), '"read" shows 0.66 s after message 2, too late to be read before "leave" (6.5): take it out, or move the message to 4.83 at the latest'),
    ("read cut by the end", content(them(1), me(18.9), read="Read"), "too late to be read before the illustration ends"),
    ("read under theirs", content(me(1), them(5), read="Read"), '"read" goes under the last message'),
    ("typing without status", content(them(2), typing="typing..."), '"typing" shows in the place of "status"'),
    ("typing with nobody typing", content(them(0), me(5), status="online", typing="typing..."), "none arrives after"),
    ("scrolled away before it shows", content(*[them(0)] * 14), "messages 1 to 14 are there when the window shows, and they don't all fit"),
]


@unittest.skipUnless(node_reads_types(), "needs Node 22.18+ (README: Requirements)")
class Refused(unittest.TestCase):
    def test_content_that_would_be_lost_says_what_to_change(self):
        out = run([{"content": js, "box": VERTICAL} for _, js, _ in REFUSED])
        for (name, _, message), r in zip(REFUSED, out, strict=True):
            with self.subTest(name):
                self.assertIn(message, r.get("refused", "(accepted)"))

    def test_the_latest_times_it_names_are_accepted(self):
        ok = [content(them(1), them(19)), content(them(1), enter=19), content(them(5), them(5.67)),
              content(them(1), them(4.02), leave=5.02), content(me(4.83), read="Read", leave=6.5), content(*[them(0)] * 4)]
        for js, r in zip(ok, run([{"content": js, "box": VERTICAL} for js in ok]), strict=True):
            self.assertNotIn("refused", r, js)

    def test_text_too_small_for_a_phone(self):
        big, small = {"text": "Ana", "size": 44}, {"text": "online", "size": 39}
        ok, bad = run([{"sizes": [big, {"text": "online", "size": 40}]}, {"sizes": [big, small]}])
        self.assertNotIn("refused", ok)
        self.assertEqual(bad["refused"], 'screens: "online" is 39 px at 1 s, under the 40 px a phone needs')

    def test_a_line_break_in_a_text_is_a_space(self):
        r, = run([{"content": content(me(3, "One\n  two ")), "box": VERTICAL}])
        self.assertEqual(r["plan"]["msgs"][0]["text"], "One two")


@unittest.skipUnless(node_reads_types(), "needs Node 22.18+ (README: Requirements)")
class Motion(unittest.TestCase):
    """Frame by frame, over a thread that scrolls: the example's content, and one with a 3-line message each way."""
    @classmethod
    def setUpClass(cls):
        with open(EXAMPLE, encoding="utf-8") as f:
            example = f.read()
        long = content(them(0, "Hello! How can I help you today?"), me(3, THREE_LINES), me(4.5, "Is that fine?"),
                       them(6, "It went down this morning and is running again now"), me(8, "Great"),
                       them(9.5, "It is back"), them(11, "Shall I send a report at six?"), me(13, "Yes, please!"),
                       day="Today", read="Read")
        cases = [(js, box) for js in (example, long) for box in (VERTICAL, WIDE)]
        cls.runs = run([{"content": js, "box": box} for js, box in cases])
        for r in cls.runs:
            assert "plan" in r, r
        lines = {(m["me"], len(m["lines"])) for m in cls.runs[2]["plan"]["msgs"]}
        assert {(True, 1), (True, 3), (False, 3)} <= lines, lines  # the fixture is what its description says

    def each(self, kind):
        """(plan, message, its frames as (frames since it was sent or arrived, box))."""
        seen = 0
        for r in self.runs:
            for i, msg in enumerate(r["plan"]["msgs"]):
                boxes = [(fr["f"] - msg["f"], b) for fr in r["frames"] for b in fr[kind] if b["i"] == i]
                if boxes:
                    seen += 1
                    yield r["plan"], i, msg, boxes
        self.assertGreater(seen, 4)

    def test_at_rest_no_message_is_cut_or_dimmed(self):
        scrolled = 0
        for r in self.runs:
            p = r["plan"]
            parts = list(zip(p["tops"], p["foots"]))
            if p.get("day"):
                parts.insert(0, (p["m"]["pad"] * 0.8, p["m"]["pad"] * 0.8 + p["m"]["smallH"]))
            moving = {f for b in p["born"] for f in range(int(b), int(b) + 16)}
            for fr in r["frames"]:
                if fr["f"] in moving or not fr["scroll"]:
                    continue
                scrolled += 1
                top = fr["scroll"]
                self.assertEqual([x for x in parts if x[0] < top - 0.01 and x[1] > top + 0.01], [], fr["f"])
                first = min(t for t, _ in parts if t >= top - 0.01)
                self.assertLessEqual(fr["fade"], first - top + 0.01, fr["f"])
        self.assertGreater(scrolled, 100)

    def test_the_last_message_is_whole_above_the_composer(self):
        for r in self.runs:
            p = r["plan"]
            for i, foot in enumerate(p["foots"]):
                self.assertLessEqual(foot - p["scrolls"][i], p["viewH"] - 10)

    def test_the_scroll_has_no_jump(self):
        for r in self.runs:
            y = [fr["scroll"] for fr in r["frames"]]
            steps = [b - a for a, b in zip(y, y[1:])]
            p = r["plan"]
            most = max(b - a for a, b in zip(p["scrolls"], p["scrolls"][1:]))
            self.assertGreater(most, 0)
            self.assertLess(max(steps), most * 0.25)  # it took half of it in one frame
            self.assertGreaterEqual(min(steps), 0)

    def test_a_sent_bubble_grows_from_one_line_and_cuts_none(self):
        for p, _, msg, boxes in self.each("sent"):
            line, pad = p["m"]["lineH"], p["m"]["padY"]
            self.assertAlmostEqual(boxes[0][1]["height"], line + 2 * pad)
            self.assertEqual(boxes[0][1]["lines"], 1)
            for k, b in boxes:
                self.assertGreaterEqual(b["lines"], 1)
                self.assertLessEqual(pad + b["lines"] * line, b["height"] + 0.1)
                if k >= 5:
                    self.assertEqual(b["lines"], len(msg["lines"]))

    def test_a_sent_bubble_lands_on_the_composers_right_margin(self):
        for p, _, _, boxes in self.each("sent"):
            k, b = boxes[-1]
            self.assertEqual(k, 14)
            self.assertAlmostEqual(b["left"] + b["width"], p["m"]["w"] - 4 - p["m"]["pad"])  # the window's borders: 2 + 2

    def test_the_placeholder_waits_for_the_bubble_to_clear_the_field(self):
        for p, i, msg, boxes in self.each("sent"):
            field = p["viewH"] + (p["m"]["compH"] - p["m"]["fieldH"]) / 2
            wait = p["cleared"][i] - msg["f"]
            self.assertGreater(wait, 0)
            self.assertLess(wait, 12)
            for k, b in boxes:
                if k >= wait:
                    self.assertLessEqual(b["top"] + b["height"], field + 0.01)

    def test_a_received_bubble_cuts_no_letter_while_it_widens(self):
        for p, _, msg, boxes in self.each("received"):
            line, pad, side = p["m"]["lineH"], p["m"]["padY"], p["m"]["padX"]
            for k, b in boxes:
                for n, shown in enumerate(b["shown"]):
                    if shown > 0:
                        self.assertLessEqual(side + shown, b["width"] + 0.01, k)
                        self.assertLessEqual(pad + (n + 1) * line, b["height"], k)
            self.assertTrue(all(x - b["fade"] >= msg["width"] - 0.01 for x in b["shown"]))  # all of it, half a second in

    def test_a_tall_window_lines_up_with_the_camera(self):
        p = self.runs[-1]["plan"]
        self.assertEqual((p["y"], p["y"] + p["h"]), (48, 1032))  # youtube-horizontal's camera ends at 762 + 270

    def test_the_caret_stops_clear_of_the_send_button(self):
        for r in self.runs:
            self.assertGreaterEqual(r["plan"]["m"]["fieldGap"], 24)


if __name__ == "__main__":
    unittest.main()
