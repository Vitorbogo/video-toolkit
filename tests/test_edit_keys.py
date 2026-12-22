"""edit.json's keys are documented (CODING_STANDARDS rule 3): every key in cuts.EDIT_KEYS has a line in the cuts.py
docstring and in the edit-video skill, and cuts.py and the engine read no edit.json key missing from that list. Step 4's
key list in the skill is a copy of EDIT_KEYS that this test keeps in step both ways (rule 5).

    bin/test tests.test_edit_keys
"""
import os, re, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from vtk import cuts

# the edit-video skill: SKILL.md and the references it points a long video and a derived Short to, where a key only
# they use says when
SKILL = [os.path.join(ROOT, ".claude", "skills", "edit-video", f)
         for f in ("SKILL.md", "long-form.md", "shorts-from-long.md")]
# keys the engine reads from its spec that never come from edit.json: cuts.decide sets "short_words" from the
# language preset, and zoom_plan gets its own {"style", "punch_in"} (from --zoom)
NOT_EDIT = {"short_words", "punch_in"}
PAUSES_KEYS = ("max",)  # the keys inside "pauses" (engine.plan_spans reads only "max")
# EDIT_KEYS keys step 4 doesn't list because the agent doesn't write them there: "author" (with "level", step 1's
# answers), "derived" (src/vtk/derive.py writes it)
NOT_IN_STEP4 = {"author", "derived"}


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


def step4_keys(skill_md):
    """The keys step 4 ("**Cuts.**") of SKILL.md lists: the backticked names between "manual decisions:" and "(keys and
    format"; None when that sentence isn't found."""
    m = re.search(r'^4\. \*\*Cuts\.\*\*.*?manual decisions:(.*?)\(keys and format', skill_md, re.M | re.S)
    return re.findall(r'`(\w+)`', m.group(1)) if m else None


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
                         "edit.json key missing from the cuts.py docstring or the edit-video skill ("
                         "SKILL.md, long-form.md, shorts-from-long.md)")

    def test_step4_lists_exactly_the_edit_keys(self):
        with open(SKILL[0], encoding="utf-8") as f: listed = step4_keys(f.read())
        self.assertIsNotNone(listed, "step 4's key list not found in SKILL.md: update step4_keys()")
        self.assertEqual(sorted(set(listed) - set(cuts.EDIT_KEYS)), [],
                         "step 4 of the edit-video skill names a key cuts.EDIT_KEYS lacks: remove it from the list")
        self.assertEqual(sorted(set(cuts.EDIT_KEYS) - set(listed) - NOT_IN_STEP4), [],
                         "key in cuts.EDIT_KEYS missing from step 4's list in the edit-video skill: add it there")

    def test_the_checks_catch_a_new_key(self):
        self.assertEqual(read_keys('x = spec.get("tempo", 1)\nif "beat" in spec: y = edit["swing"]\n'
                                   "if 'bar' not in edit: spec.setdefault('meter', 4)"),
                         {"tempo", "beat", "swing", "bar", "meter"})
        self.assertEqual(undocumented(["cut", "tempo"], '"cut": [[a, b]]', "`cut` and tempo"), ["tempo"])
        self.assertEqual(step4_keys("4. **Cuts.** Put them in edit.json, the single source of manual decisions: "
                                    "`replace` (caption fixes), `cut`, and the engine's `style` (keys and format)."),
                         ["replace", "cut", "style"])


if __name__ == "__main__":
    unittest.main()
