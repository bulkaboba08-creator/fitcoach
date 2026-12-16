import sqlite3
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from analytics import report
from calculations import lean_estimate, macro_budget, scale_portion
from database import put


class Nutrition(unittest.TestCase):
    def test_examples(self):
        self.assertEqual(lean_estimate(80, 25), {"lean_kg": 60, "rest_kcal": 1666})
        expected = {"protein_g": 150, "fat_g": 80, "carbs_g": 270}
        self.assertEqual(macro_budget(2400, 150, fat_pct=30), expected)
        self.assertEqual(macro_budget(2400, 150, fat_g=80), expected)
        self.assertEqual(
            scale_portion({"p": 10, "f": 4, "c": 8}, 150), {"p": 15, "f": 6, "c": 12}
        )
        self.assertEqual(scale_portion({"kcal": 1200}, 200, 800), {"kcal": 300})

    def test_incompatible_targets(self):
        with self.assertRaises(ValueError):
            macro_budget(2400, 150, fat_g=240)
        with self.assertRaises(ValueError):
            macro_budget(2400, 150, fat_g=80, fat_pct=30)
        with self.assertRaises(ValueError):
            scale_portion({"kcal": 1200}, 200, 0)

    def test_same_weights_different_goals(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE records(kind,day,payload,PRIMARY KEY(kind,day))")
        today = date.today()
        for i in range(14):
            row = dict(
                weight=72.4 if i >= 7 else 72.2,
                rules="Да",
                quality="4",
                well="4",
                food="Да",
            )
            if i == 2:
                row["intake"] = 2400
            put(db, "diary", str(today - timedelta(days=i)), row)
        for goal, topic in [
            ("Набрать мышечную массу", "порций"),
            ("Похудеть", "восстановление"),
            ("Держать форму", "колебаниями"),
        ]:
            put(db, "profile", "", {"goal": goal})
            result = report(db, today)
            self.assertEqual(result["delta_kg"], -0.2)
            self.assertIn(topic, result["prompts"][0])
            self.assertEqual(result["week"]["intake_days"], 1)
            self.assertEqual(result["week"]["intake_kcal"], 2400)
        for i in range(3):
            put(db, "diary", str(today - timedelta(days=i)), dict(row, food="Частично"))
        self.assertIn("Не менять калорийность", report(db, today)["prompts"][0])
        self.assertEqual(report(db, today)["week"]["food_partial"], 3)
        db.execute(
            "DELETE FROM records WHERE kind='diary' AND day>=?",
            (str(today - timedelta(days=4)),),
        )
        self.assertIsNone(report(db, today)["delta_kg"])


if __name__ == "__main__":
    unittest.main()
