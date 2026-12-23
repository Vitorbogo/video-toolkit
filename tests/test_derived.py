"""edit.json "derived" (src/vtk/derived.py): the form derive.py writes and cuts.py and publish.py read.

    bin/test tests.test_derived
"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from vtk import derived

GOOD = {"from": "long-talk", "range": [10, 30.5], "pieces": [[10, 14.2], [15, 22], [22, 30.5]],
        "words": [[3, 7], [9, 9]], "carried": {"lang": "en"}}


class Parse(unittest.TestCase):
    def test_absent_is_none_and_a_good_one_is_read(self):
        self.assertIsNone(derived.parse({"level": 2}))
        d = derived.parse({"derived": GOOD})
        self.assertEqual((d.source, d.range, d.pieces[0], len(d.pieces)), ("long-talk", (10.0, 30.5), (10.0, 14.2), 3))
        self.assertEqual([d.says(n) for n in (2, 3, 5, 7, 8, 9)],
                         [False, True, True, True, False, True])
        self.assertEqual(d.carried, {"lang": "en"})

    def test_every_bad_form_is_refused(self):
        bad = {"null": None, "a list": [], "a missing key": {k: v for k, v in GOOD.items() if k != "from"},
               "an unknown key": dict(GOOD, note="x"), "no name": dict(GOOD, **{"from": " "}),
               "a range backwards": dict(GOOD, range=[30, 10]), "a bool time": dict(GOOD, range=[True, 30.5]),
               "nan": dict(GOOD, range=[10, float("nan")]), "no pieces": dict(GOOD, pieces=[]),
               "an empty piece": dict(GOOD, pieces=[[12, 12]]), "a text time": dict(GOOD, pieces=[["12", 14]]),
               "overlapping pieces": dict(GOOD, pieces=[[10, 15], [14, 20]]),
               "pieces out of order": dict(GOOD, pieces=[[15, 20], [10, 14]]),
               "a piece before the range": dict(GOOD, pieces=[[9, 14]]),
               "a piece past the range": dict(GOOD, pieces=[[10, 31]]),
               "no words": dict(GOOD, words=[]), "words backwards": dict(GOOD, words=[[7, 3]]),
               "words that are not runs": dict(GOOD, words=[3]), "words by time": dict(GOOD, words=[[3.0, 7.5]]), "carried as a list": dict(GOOD, carried=[])}
        for name, d in bad.items():
            with self.subTest(name), self.assertRaises(derived.DerivedError) as e: derived.parse({"derived": d})
            self.assertIn("derive.py", str(e.exception))


if __name__ == "__main__":
    unittest.main()
