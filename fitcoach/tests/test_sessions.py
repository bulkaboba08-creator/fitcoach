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

    def test_age_boundary(self):
        def check(**changes):
            packet = dict(
                mode="test", kind="profile", data=dict(self.profile, **changes)
            )
            self.call("save", packet)
            return self.call("start")["estimates"]

        for age, rest in [(18, 1764), (19, 1759)]:
            adult = check(age=age)
            self.assertEqual(adult["rest_kcal"], rest)
            self.assertIn("example_kcal", adult)
        teen = check(age=17, total_activity="Минимальная активность")
        self.assertEqual(teen["daily_kcal"], 2929)
        self.assertNotIn("example_kcal", teen)
        self.assertNotIn("protein_g", teen)
        younger = check(
            age=14,
            sex="Женский",
            total_activity="Очень высокая активность",
            goal="Похудеть",
            special="Да",
        )
        self.assertEqual(younger["daily_kcal"], 3310)
        self.assertIn("врача", younger["clarify"])
        self.assertNotIn("example_kcal", younger)
        for args in [{}, {"total_activity": "Не знаю"}]:
            unknown = check(age=16, **args)
            self.assertNotIn("daily_kcal", unknown)
            self.assertEqual(len(unknown["by_activity_kcal"]), 4)

    def test_multiple_choices(self):
        self.profile.update(types=["Силовые", "Бег"], exclude=["Рыбу", "Орехи"])
        packet = dict(mode="test", kind="profile", data=self.profile)
        self.call("save", packet)
        self.assertEqual(self.call("start")["profile"], self.profile)
        self.profile["types"].append("Без тренировок, только питание и шаги")
        self.call("save", packet, fail=True)

    def test_profile_change(self):
        plan = dict(meals=["Обед"], training=["Зал"], recovery="Сон")
        token = self.call("propose", plan)["proposed"]
        self.call("approve", None, "--id", token)
        stale = self.call("propose", plan)["proposed"]
        updated = dict(self.profile, group="Освобождение")
        self.call("save", dict(mode="test", kind="profile", data=updated))
        state = self.call("start")
        self.assertTrue(state["plan_needs_review"])
        self.assertIsNone(state["pending"])
        self.assertIsNone(state["plan"])
        self.assertIn(plan, self.call("history")["plans"].values())
        self.call("approve", None, "--id", stale, fail=True)
        self.call("plan", plan, "--confirmed", fail=True)
        revised = dict(plan, training=["Уточнить ограничения"])
        new = self.call("propose", revised)["proposed"]
        self.call("approve", None, "--id", new)
        self.assertEqual(self.call("start")["plan"], revised)

    def test_mixed_minutes(self):
        profile = dict(self.profile, types=["Бег", "Силовые"], running=60, strength=120)
        packet = dict(mode="test", kind="profile", data=profile)
        self.assertEqual(self.call("save", packet)["estimates"]["daily_kcal"], 2266)
        del profile["running"]
        self.assertIn("clarify", self.call("save", packet)["estimates"])
        profile["types"] = ["Силовые", "Силовые"]
        self.call("save", packet, fail=True)
        profile["types"] = []
        self.call("save", packet, fail=True)

    def test_diary_validation(self):
        row = dict(
            rules="Без замера",
            quality="5",
            well="4",
            mood="5",
            food="Да",
            type="Силовые",
            sleep=8,
        )
        packet = dict(mode="test", kind="diary", date=str(date.today()), data=row)
        self.call("save", packet, fail=True)
        row.update(weight=72.4, minutes=50)
        self.call("save", packet, fail=True)
        row["rules"] = "Да"
        self.assertEqual(self.call("save", packet)["data"]["kcal"], 240)
        row.update(minutes=60)
        self.assertEqual(self.call("save", packet)["data"]["kcal"], 290)
        self.assertEqual(self.call("start")["week"]["days"], 1)
        packet["date"] = str(date.today() + timedelta(days=1))
        self.call("save", packet, fail=True)

    def test_no_training(self):
        profile = dict(self.profile, types=["Без тренировок, только питание и шаги"])
        del profile["freq"], profile["dur"]
        packet = dict(mode="test", kind="profile", data=profile)
        self.assertEqual(self.call("save", packet)["estimates"]["daily_kcal"], 2111)
        entry = dict(
            rules="Без замера", sleep=7, quality="4", mood="5", well="2", food="Нет"
        )
        self.call(
            "save", dict(mode="test", kind="diary", date=str(date.today()), data=entry)
        )
        state = self.call("start")
        self.assertEqual(state["week"]["workouts"], 0)
        self.assertIn("самочувствие", " ".join(state["prompts"]))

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
