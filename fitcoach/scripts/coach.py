import argparse
import datetime as dt
import json
import secrets
import sys
from pathlib import Path

import analytics
import database
from calculations import MET, NO_TRAIN, WEEKLY_KEYS, net_energy, result

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
TODAY = dt.date.today()
PROFILE = json.loads((ASSETS / "questions.json").read_text())


# При смешанном графике одной длительности недостаточно.
for kind, key in WEEKLY_KEYS.items():
    PROFILE[4]["qs"].append(
        dict(
            key=key,
            type="num",
            min=1,
            max=10080,
            manyTypes=True,
            label=f"{kind} – минут за неделю",
            showIf=["types", kind],
        )
    )


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def diary(profile):
    types = [t for t in profile["types"] if t in MET]
    if "Другое" in profile["types"]:
        types.append(profile["typesText"])

    def options(key, label, values, **extra):
        return dict(key=key, label=label, opts=values, type="single", req=True, **extra)

    basic = [
        dict(
            key="weight",
            label="Утренний вес, кг (если измерял)",
            type="num",
            min=30,
            max=250,
            step=0.1,
        ),
        options(
            "rules",
            "Замер утром после туалета, до еды и воды?",
            ["Да", "Нет", "Без замера"],
        ),
        dict(
            key="sleep",
            label="Сон, часов",
            type="num",
            min=0,
            max=24,
            step=0.5,
            req=True,
        ),
    ]
    for key, label in [
        ("quality", "Качество сна"),
        ("well", "Самочувствие"),
        ("mood", "Настроение"),
    ]:
        basic.append(options(key, label, list("12345")))
    activity = [dict(key="steps", label="Шаги за день", type="num", min=0, max=100000)]
    if types:
        activity.extend(
            [
                options("type", "Тренировка", ["Нет"] + types),
                dict(
                    key="minutes",
                    label="Длительность, мин",
                    type="num",
                    min=1,
                    max=1440,
                    req=True,
                    hideIf=["type", "Нет"],
                ),
            ]
        )
    activity.append(options("food", "Питание по плану", ["Да", "Частично", "Нет"]))
    activity.extend(
        [
            dict(
                key="intake",
                label="Если считал калории за день, ккал",
                type="num",
                min=0,
                max=30000,
            ),
            dict(
                key="notes",
                label="Что ел, какие упражнения делал, что хотелось бы изменить",
                type="text",
            ),
        ]
    )
    return [
        dict(title="Вечерняя запись", note="1 – очень плохо, 5 – отлично", qs=basic),
        dict(title="Активность и питание", qs=activity),
    ]


def validate(steps, data):
    allowed = set()
    for section in steps:
        for q in section["qs"]:

            def matches(rule):
                key, val = rule
                answer = data.get(key)
                return val in answer if isinstance(answer, list) else val == answer

            if (
                "hideIf" in q
                and matches(q["hideIf"])
                or "showIf" in q
                and not matches(q["showIf"])
            ):
                continue
            if q.get("manyTypes") and len(data.get("types", [])) < 2:
                continue
            if "maxAge" in q and data["age"] > q["maxAge"]:
                continue
            key = q["key"]
            allowed.add(key)
            v = data.get(key)
            if v is None or (q["type"] == "multi" and v == []):
                if q.get("req"):
                    raise ValueError(key)
                continue
            if q["type"] == "text":
                if not isinstance(v, str) or len(v) > 600:
                    raise ValueError(key)
                continue
            if q["type"] == "num":
                if (
                    type(v) not in (int, float)
                    or not q["min"] <= v <= q["max"]
                    or abs(
                        round(v / float(q.get("step", 1))) - v / float(q.get("step", 1))
                    )
                    > 1e-6
                ):
                    raise ValueError(key)
                continue
            values = v if q["type"] == "multi" else [v]
            choices = q["opts"] + (["Другое"] if q.get("other") else [])
            if not isinstance(values, list) or any(t not in choices for t in values):
                raise ValueError(key)
            if len(set(values)) != len(values):
                raise ValueError(key)
            if len(values) > 1 and set(values) & {
                NO_TRAIN,
                "Ничего из этого",
                "Ем всё",
                "Не знаю",
                "Не знаю, подскажи",
            }:
                raise ValueError(key)
            if "Другое" in values:
                allowed.add(key + "Text")
                if not 0 < len(data.get(key + "Text", "").strip()) <= 120:
                    raise ValueError(key)
    if set(data) - allowed:
        raise ValueError("Лишние поля")
    if "rules" in data and (data.get("weight") is None) != (
        data["rules"] == "Без замера"
    ):
        raise ValueError("Уточни условия замера веса")


def save(db, mode, packet):
    if packet["mode"] != mode:
        raise ValueError("Проверь режим")
    if not isinstance(packet["data"], dict):
        raise ValueError("Ожидается объект с ответами")
    data = {k: v for k, v in packet["data"].items() if v is not None}
    kind = packet["kind"]
    profile = database.get(db, "profile")
    if (
        kind == "draft"
        and set(data) == {"goal"}
        and data["goal"] in PROFILE[0]["qs"][0]["opts"]
    ):
        database.put(db, "draft", "", data)
    elif kind == "profile":
        validate(PROFILE, data)
        if sum(data.get(key) or 0 for key in WEEKLY_KEYS.values()) > 10080:
            raise ValueError("Проверь суммарное время за неделю")
        if profile and profile != data:
            database.append(db, "old-profile", profile)
            db.execute("DELETE FROM records WHERE kind='proposal'")
            if database.latest(db, "plan"):
                database.put(db, "plan-review", "", True)
        database.put(db, "profile", "", data)
        profile = data
    elif kind == "diary" and profile:
        date = dt.date.fromisoformat(packet["date"])
        if date > TODAY:
            raise ValueError("Дата в будущем")
        validate(diary(profile), data)
        energy = net_energy(
            data.get("type"),
            data.get("weight") or profile["weight"],
            data.get("minutes"),
        )
        if energy is not None:
            data["kcal"] = energy
        database.put(db, kind, str(date), data)
    else:
        raise ValueError("Проверь тип записи и профиль")
    return dict(
        saved=kind, data=data, estimates=result(profile, PROFILE) if profile else {}
    )


def widget(db, args, profile):
    if not args.out or args.out.suffix != ".html":
        raise ValueError("Нужен новый файл --out *.html")
    uid = secrets.token_hex(5)
    label = "Тест" if args.mode == "test" else "Мой профиль"
    if args.action == "progress":
        days = database.rows(db, "diary")
        points = []
        for i in reversed(range(30)):
            date = TODAY - dt.timedelta(days=i)
            row = days.get(str(date), {})
            points.append(
                [
                    date.strftime("%d.%m"),
                    row.get("weight") if row.get("rules") == "Да" else None,
                ]
            )
        html = (
            (ROOT / "widgets/progress.html")
            .read_text()
            .replace("__POINTS__", encode(points))
            .replace("__LABEL__", label)
        )
    else:
        onboarding = args.action == "profile"
        if not onboarding and not profile:
            raise ValueError("Сначала заполни анкету")
        draft = database.get(db, "draft")
        answers = (
            (profile or draft)
            if onboarding
            else database.get(db, "diary", str(args.date))
        )
        answers.pop("kcal", None)
        steps = PROFILE if onboarding else diary(profile)
        if not onboarding and answers.get("type") not in (None, "Нет"):
            if answers["type"] not in next(
                (q["opts"] for q in steps[1]["qs"] if q["key"] == "type"), []
            ):
                raise ValueError(
                    "В этот день был другой вид занятия. Сначала уточни запись через history."
                )
        config = dict(
            id=uid,
            mode=args.mode,
            kind=args.action,
            date=str(args.date),
            label=label if onboarding else label + " · " + args.date.strftime("%d.%m"),
            steps=steps,
            answers=answers,
            step=int(bool(onboarding and draft and not profile)),
        )
        if not onboarding:
            config.update(met=MET, weight=profile["weight"])
        file = "onboarding.html" if onboarding else "diary.html"
        html = (
            (ROOT / "widgets" / file)
            .read_text()
            .replace("__CONFIG__", encode(config).replace("<", chr(92) + "u003c"))
        )
    with args.out.open("x") as out:
        out.write(html.replace("__ID__", uid))
    return dict(widget=str(args.out))


def process(db, args):
    action = args.action
    profile = database.get(db, "profile")
    if action == "save":
        return save(db, args.mode, json.load(sys.stdin))
    if action in ("diary", "profile", "progress"):
        return widget(db, args, profile)
    if action in ("start", "report"):
        report = analytics.report(db, TODAY)
        return dict(
            mode=args.mode,
            date=str(TODAY),
            weekday=TODAY.isoweekday(),
            profile=profile,
            estimates=result(profile, PROFILE) if profile else {},
            **report,
        )
    if not profile:
        raise ValueError("Сначала заполни анкету")
    if action == "history":
        return {
            "plans": database.rows(db, "plan"),
            "notes": database.rows(db, "note"),
            "entries": database.rows(db, "diary", str(args.date), str(TODAY)),
        }
    if action == "note":
        note = json.load(sys.stdin)
        if not isinstance(note, str) or not note.strip():
            raise ValueError("Нужен текст заметки")
        database.append(db, "note", note)
        return {"saved": "note"}
    if action == "review":
        review = json.load(sys.stdin)
        period = review["period"]
        if period not in ("week", "month") or not review["summary"].strip():
            raise ValueError("Укажи период и итог")
        db_report = analytics.report(db, TODAY)
        if period not in db_report["due"]:
            raise ValueError("Срок разбора еще не наступил или он уже проведен")
        database.append(
            db,
            "check-" + period,
            dict(date=str(TODAY), summary=review["summary"], stats=db_report[period]),
        )
        return {"saved": period}
    if action == "plan":
        # Старый вызов допустим только для уже показанной версии.
        pending = database.latest(db, "proposal")
        if not args.confirmed or not pending or pending["plan"] != json.load(sys.stdin):
            raise ValueError(
                "Сначала предложи план через propose и согласуй его по номеру"
            )
    if action in ("approve", "plan"):
        pending = database.latest(db, "proposal")
        if not pending or pending["id"] != args.id or pending["profile"] != profile:
            raise ValueError("Проверь номер предложения и актуальность анкеты")
        plan = pending["plan"]
        database.append(db, "plan", plan)
        db.execute("DELETE FROM records WHERE kind IN ('proposal', 'plan-review')")
        return {"approved": args.id, "plan": plan}
    if action == "propose":
        plan = json.load(sys.stdin)
        if not isinstance(plan, dict) or not plan:
            raise ValueError("Пустой план")
        for key in ("meals", "training", "recovery"):
            if not plan.get(key):
                raise ValueError(key)
        proposal = dict(id=secrets.token_hex(4), plan=plan, profile=profile)
        database.put(db, "proposal", "current", proposal)
        return {"proposed": proposal["id"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=[
            "start",
            "profile",
            "diary",
            "progress",
            "save",
            "report",
            "plan",
            "propose",
            "approve",
            "review",
            "history",
            "note",
        ],
    )
    parser.add_argument("--mode", choices=["test", "personal"], required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--date", type=dt.date.fromisoformat, default=TODAY)
    parser.add_argument("--id")
    parser.add_argument("--confirmed", action="store_true")
    args = parser.parse_args()
    db = database.connect(ROOT, args.mode)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            answer = process(db, args)
            if args.action in ("start", "report"):
                answer["notes"] = list(database.rows(db, "note").values())[-10:]
            output = encode(answer)
        print(output)
    except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
        parser.error(str(exc))
    finally:
        db.close()


if __name__ == "__main__":
    main()
