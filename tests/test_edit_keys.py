"""edit.json's keys are documented (CODING_STANDARDS rule 3): every key in cuts.EDIT_KEYS has a line in the cuts.py
docstring and in the edit-video skill, and cuts.py and the engine read no edit.json key missing from that list.

    python3 -m unittest discover tests
"""
import os, re, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import cuts

# the edit-video skill: SKILL.md and the reference it points a long video to, where a long-only key says when
SKILL = [os.path.join(ROOT, ".claude", "skills", "edit-video", f) for f in ("SKILL.md", "long-form.md")]
# keys the engine reads from its spec that never come from edit.json: cuts.decide sets "short_words" from the
# language preset, and zoom_plan gets its own {"style", "punch_in"} (from --zoom)
NOT_EDIT = {"short_words", "punch_in"}
PAUSES_KEYS = ("max",)  # the keys inside "pauses" (engine.plan_spans reads only "max")


def source(name):
    with open(os.path.join(ROOT, "src", "vtk", name), encoding="utf-8") as f: return f.read()


def read_keys(code):
    """Top-level keys read off edit.json or the merged spec: spec.get("k" (or edit.), spec["k"], "k" (not) in spec,
    in either quotes."""
    q = r'["\'](\w+)["\']'
    return set(re.findall(rf'\b(?:spec|edit)\.(?:get|setdefault|pop)\({q}', code)
               + re.findall(rf'\b(?:spec|edit)\[{q}\]', code) + re.findall(rf'{q} (?:not )?in (?:spec|edit)\b', code))


def documented(key, text):
    """Is the key named in text as a key ("k" or `k`), not only as a word?"""
    return re.search(rf'["`]{re.escape(key)}["`]', text) is not None


def undocumented(keys, *texts):
    return sorted(k for k in keys if not all(documented(k, t) for t in texts))


class EditKeys(unittest.TestCase):
    def setUp(self):
        self.skill = ""
        for path in SKILL:
            with open(path, encoding="utf-8") as f: self.skill += f.read()

    def test_every_key_read_is_declared(self):
        read = read_keys(source("cuts.py")) | read_keys(source("engine.py")) | set(cuts.PRESET_LISTS)
        self.assertEqual(sorted(read - NOT_EDIT - set(cuts.EDIT_KEYS)), [],
                         "edit.json key read but not in cuts.EDIT_KEYS: add it there and document it (rule 3)")
        nested = set(re.findall(r'spec\.get\(["\']pauses["\'], \{\}\)\.get\(["\'](\w+)["\']', source("engine.py")))
        self.assertTrue(nested)  # the pattern still finds engine.plan_spans' read
        self.assertEqual(sorted(nested - set(PAUSES_KEYS)), [], "key inside \"pauses\" not in PAUSES_KEYS: add it and document it")

    def test_every_key_is_in_the_docstring_and_the_skill(self):
        self.assertEqual(undocumented(cuts.EDIT_KEYS + PAUSES_KEYS, cuts.__doc__, self.skill), [],
                         "edit.json key missing from the cuts.py docstring or the edit-video skill (SKILL.md, long-form.md)")

    def test_the_checks_catch_a_new_key(self):
        self.assertEqual(read_keys('x = spec.get("tempo", 1)\nif "beat" in spec: y = edit["swing"]\n'
                                   "if 'bar' not in edit: spec.setdefault('meter', 4)"),
                         {"tempo", "beat", "swing", "bar", "meter"})
        self.assertEqual(undocumented(["cut", "tempo"], '"cut": [[a, b]]', "`cut` and tempo"), ["tempo"])


if __name__ == "__main__":
    unittest.main()
