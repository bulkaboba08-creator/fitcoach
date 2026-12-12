import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path


class Sessions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "fitcoach"
        src = Path(__file__).resolve().parents[1]
        for folder in ("scripts", "assets", "widgets"):
            shutil.copytree(src / folder, self.root / folder)
        self.profile = dict(
            goal="Набрать мышечную массу",
            sex="Мужской",
            age=19,
            height=180,
            weight=72.4,
            day="В основном сижу: учёба, компьютер",
            group="Основная",
            types=["Силовые"],
            freq="3",
            dur="60",
            exclude=["Ем всё"],
            meals="4",
        )
        self.call("save", dict(mode="test", kind="profile", data=self.profile))

    def call(self, action, obj=None, *args, mode="test", fail=False):
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                str(self.root / "scripts/coach.py"),
                action,
                "--mode",
                mode,
                *args,
            ],
            input=json.dumps(obj),
            text=True,
            capture_output=True,
        )
        if fail:
            self.assertNotEqual(result.returncode, 0)
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_multiple_choices(self):
        self.profile.update(types=["Силовые", "Бег"], exclude=["Рыбу", "Орехи"])
        packet = dict(mode="test", kind="profile", data=self.profile)
        self.call("save", packet)
        self.assertEqual(self.call("start")["profile"], self.profile)
        self.profile["types"].append("Без тренировок, только питание и шаги")
        self.call("save", packet, fail=True)

    def test_calendar(self):
        for i in range(30):
            entry = dict(
                weight=72.4 if i >= 7 else 72.2,
                rules="Да",
                sleep=8,
                quality="4",
                well="4",
                mood="5",
                food="Да",
                type="Силовые",
                minutes=50,
            )
            if i == 3:
                entry.update(weight=83, rules="Нет")
            self.call(
                "save",
                dict(
                    mode="test",
                    kind="diary",
                    date=str(date.today() - timedelta(days=i)),
                    data=entry,
                ),
            )
        summary = self.call("start")
        self.assertEqual(summary["due"], ["week", "month"])
        self.assertEqual(summary["delta_kg"], -0.2)
        self.assertEqual(summary["month"]["measurements"], 29)
        for period in summary["due"]:
            self.call(
                "review", dict(period=period, summary="Уточнить соблюдение плана.")
            )
        self.assertEqual(self.call("start")["due"], [])
        self.assertEqual(self.call("start", mode="personal")["profile"], {})
        self.assertEqual(self.call("start", mode="personal")["month"]["days"], 0)

    def test_consent(self):
        plan = dict(meals=["Завтрак"], training=["Отдых"], recovery="Сон")
        token = self.call("propose", plan)["proposed"]
        self.assertIsNone(self.call("start")["plan"])
        self.call("approve", None, "--id", "invalid", fail=True)
        self.call("approve", None, "--id", token)
        self.assertEqual(self.call("start")["plan"], plan)
        self.call("approve", None, "--id", token, fail=True)
        self.call("note", "Предпочитаю занятия вечером")
        self.assertEqual(len(self.call("start")["notes"]), 1)
        self.profile["group"] = "Освобождение"
        self.call("save", dict(mode="test", kind="profile", data=self.profile))
        self.assertNotIn("example_kcal", self.call("start")["estimates"])
        self.call(
            "save", dict(mode="personal", kind="profile", data=self.profile), fail=True
        )


if __name__ == "__main__":
    unittest.main()
