import unittest

from benchmarks import dialogue


class DialogueTests(unittest.TestCase):
    def setUp(self):
        self.cases = dialogue.cases()
        self.rows = [row for case in self.cases for row in dialogue.review_rows(case, dialogue.source(case))]

    def test_unreviewed_text_has_no_quality_score(self):
        result = dialogue.score(self.rows)
        self.assertEqual((10, 40, 40), (len(self.cases), result["lines"], result["han_flags"]))
        self.assertEqual(0, result["reviewed"])
        self.assertIsNone(result["error_lines"])
        self.assertIsNone(result["mean_naturalness"])

    def test_partial_review_counts_only_reviewed_lines(self):
        self.rows[0].update(errors=["meaning", "name"], naturalness=2)
        self.rows[1].update(errors=[], naturalness=5)
        result = dialogue.score(self.rows)
        self.assertEqual(2, result["reviewed"])
        self.assertEqual(1, result["error_lines"]["meaning"])
        self.assertEqual(1, result["error_lines"]["name"])
        self.assertEqual(0, result["error_lines"]["term"])
        self.assertEqual(3.5, result["mean_naturalness"])

    def test_invalid_review_or_reference_cannot_produce_a_score(self):
        for change in (dict(errors=["made-up"], naturalness=1), dict(errors=[], naturalness=True),
                       dict(errors=["term", "term"], naturalness=4), dict(errors=[], naturalness=0),
                       dict(errors=["meaning"]), dict(zh="changed"), dict(candidate=""),
                       dict(id=self.rows[1]["id"])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                dialogue.score([{**self.rows[0], **change}, *self.rows[1:]])
        with self.assertRaises(ValueError):
            dialogue.score(self.rows[:-1])

    def test_extra_missing_and_retimed_lines_cannot_shift_candidates(self):
        case = self.cases[0]
        cues = dialogue.source(case)
        changed = dialogue.engine.Cue(0.1, cues[0].end, cues[0].text)
        for invalid in (cues[1:], cues + [cues[0]], [changed, *cues[1:]]):
            with self.assertRaises(ValueError):
                dialogue.review_rows(case, invalid)


if __name__ == "__main__":
    unittest.main()
