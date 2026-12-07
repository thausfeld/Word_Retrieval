import random
import tempfile
import unittest
from pathlib import Path

from wordgame import rules
from wordgame.games import GAMES
from wordgame.service import GameService
from wordgame.storage import Storage


class RuleTests(unittest.TestCase):
    def test_variants_count_once(self):
        for a, b in [("dog", "dogs"), ("box", "boxes"), ("berry", "berries"),
                     ("run", "running"), ("bake", "baking"), ("eat", "eating"),
                     ("mouse", "mice"), ("bus", "buses"), ("horse", "horses"),
                     ("fall", "falling")]:
            self.assertTrue(rules.same_word(a, b), (a, b))

    def test_different_words_stay_different(self):
        for a, b in [("car", "caring"), ("r", "ring"), ("bat", "bath"),
                     ("pan", "pant"), ("bus", "bush")]:
            self.assertFalse(rules.same_word(a, b), (a, b))


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "test.db"
        self.storage = Storage(self.path)
        self.service = GameService(self.storage, random.Random(1))

    def tearDown(self):
        self.storage.close()
        self.folder.cleanup()

    def play(self, words, duration=60, rejected=()):
        heard = [(w, float(i * 2)) for i, w in enumerate(words)]
        round_id = self.service.save_round("letter", "B", duration, "speech", heard)
        self.service.confirm_round(round_id, rejected)
        return round_id

    def test_only_valid_confirmed_unique_words_count(self):
        report = self.service.report(
            self.play(["ball", "balls", "cat", "b", "bat", "bog"], rejected=[5]))
        self.assertEqual(report["words"], ["ball", "bat"])
        self.assertEqual(report["per_minute"], 2)
        self.assertEqual(report["longest_pause"], 8)
        self.assertEqual(report["pauses"], [("ball", "bat", 8.0)])

    def test_comparison_with_earlier_rounds(self):
        first = self.service.report(self.play(["ball", "bat"]))
        self.assertIsNone(first["repeat_rate"])
        second = self.service.report(self.play(["balls", "book"], duration=30))
        self.assertEqual(second["new_words"], ["book"])
        self.assertEqual(second["repeat_rate"], 0.5)
        self.assertEqual(second["lifetime_total"], 3)
        self.assertEqual(second["repeated_words"], [("balls", 1)])
        self.play(["ball"])
        self.assertEqual(
            self.service.report(self.play(["bee"]))["go_to_words"], ["ball"])

    def test_metrics_are_stored_for_queries(self):
        self.play(["ball", "bat"])
        second = self.play(["ball", "cat", "book"])
        row = self.storage.db.execute(
            "SELECT word_count, new_count, repeat_rate, average_pause"
            " FROM progress WHERE round_id = ?", (second,)).fetchone()
        self.assertEqual(row, (2, 1, 0.5, 4.0))
        flags = self.storage.db.execute(
            "SELECT counted, is_new FROM words WHERE round_id = ?"
            " ORDER BY position", (second,)).fetchall()
        self.assertEqual(flags, [(1, 0), (0, 0), (1, 1)])
        self.service.recalculate()
        self.assertEqual(self.storage.db.execute(
            "SELECT COUNT(*) FROM round_stats").fetchone()[0], 2)

    def test_backup_and_restore(self):
        self.play(["ball"])
        backup = self.service.export_backup()
        self.play(["bat"])
        self.assertEqual(self.service.import_backup(backup), 1)
        self.assertEqual(len(self.service.history("letter", 60, "speech")), 1)
        with self.assertRaises(ValueError):
            self.service.import_backup(b"not a database" * 100)
        self.assertEqual(len(self.service.history("letter", 60, "speech")), 1)
        self.play(["book"])  # still writable after a restore

    def test_category_rounds(self):
        round_id = self.service.save_round(
            "category", "animals", 60, "typed",
            [("Dog", 1), ("dogs", 2), ("polar bear", 5), ("chair", 6)])
        self.service.confirm_round(round_id, [3])
        self.assertEqual(self.service.report(round_id)["words"],
                         ["dog", "polar bear"])
        self.assertEqual(self.service.history("letter", 60, "typed"), [])

    def test_pause_trend_over_rounds(self):
        for _ in range(7):
            self.play(["ball", "bat"])
        group = self.service.trends("letter")[0]
        self.assertEqual(group["pause_trend"], (2.0, 2.0, 2))

    def test_trend(self):
        from wordgame import metrics
        self.assertIsNone(metrics.trend([1, 2, 3, 4, 5]))
        self.assertEqual(metrics.trend([2, 4, 10, 10, 10, 10, 10]), (10, 3, 2))

    def test_insights_data(self):
        self.play(["ball", "bat"])
        self.play(["ball", "book", "bee"])
        self.play(["balls", "bat"])
        self.play(["ball"], duration=30)
        repeated = self.service.repeated_words("letter")
        self.assertEqual(repeated[0], ("ball", "B", 4, 4))
        self.assertEqual(repeated[1], ("bat", "B", 2, 4))
        self.assertEqual(len(repeated), 2)
        groups = self.service.trends("letter")
        self.assertEqual([(g["duration_s"], len(g["rounds"])) for g in groups],
                         [(30, 1), (60, 3)])
        self.assertEqual(groups[1]["prompts"][0][:3], ("B", 3, 7 / 3))

    def test_history_keeps_durations_apart(self):
        self.play(["ball"], 30)
        self.play(["bat"], 60)
        self.assertEqual(len(self.service.history("letter", 30, "speech")), 1)

    def test_report_needs_review_and_data_survives_reopen(self):
        round_id = self.service.save_round("letter", "B", 60, "speech", [("ball", 1)])
        with self.assertRaises(ValueError):
            self.service.report(round_id)
        self.storage.close()
        self.storage = Storage(self.path)
        self.assertEqual(len(self.storage.words(round_id)), 1)

    def test_bad_duration_and_recent_prompts(self):
        with self.assertRaises(ValueError):
            self.service.save_round("letter", "B", 45, "speech", [])
        self.play(["ball"])
        picks = {self.service.pick_prompt("letter") for _ in range(200)}
        self.assertNotIn("B", picks)
        self.assertTrue(picks <= set(GAMES["letter"].prompts))


if __name__ == "__main__":
    unittest.main()
