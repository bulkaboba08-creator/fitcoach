from datetime import date, timedelta
from statistics import mean

from database import get, latest, rows


def summary(entries):
    def average(key):
        values = [e[key] for e in entries if e.get(key) is not None]
        return round(mean(values), 2) if values else None

    weights = [e["weight"] for e in entries if e.get("weight") and e["rules"] == "Да"]
    return dict(
        days=len(entries),
        measurements=len(weights),
        avg_kg=round(mean(weights), 2) if weights else None,
        intake_days=sum(e.get("intake") is not None for e in entries),
        food_partial=sum(e["food"] == "Частично" for e in entries),
        food_missed=sum(e["food"] == "Нет" for e in entries),
        food_ok=sum(e["food"] == "Да" for e in entries),
        workouts=sum(bool(e.get("minutes")) for e in entries),
        minutes=sum(e.get("minutes") or 0 for e in entries),
        sleep_h=average("sleep"),
        steps=average("steps"),
        intake_kcal=average("intake"),
        low_wellbeing=sum(int(e["well"]) <= 2 for e in entries),
        poor_sleep=sum(int(e["quality"]) <= 2 for e in entries),
    )


def report(db, today):
    def day(n):
        return str(today - timedelta(days=n))

    history = rows(db, "diary", until=day(0))

    def window(start, end):
        return summary([v for d, v in history.items() if day(start) <= d <= day(end)])

    week, previous = window(6, 0), window(13, 7)
    due = []
    if history:
        first = date.fromisoformat(next(iter(history)))
        for kind, period in [("week", 7), ("month", 30)]:
            last = latest(db, "check-" + kind)
            anchor = (
                date.fromisoformat(last["date"]) if last else first - timedelta(days=1)
            )
            if (today - anchor).days >= period and (
                not last or max(history) > last["date"]
            ):
                due.append(kind)
    delta = None
    notes = []
    if min(week["measurements"], previous["measurements"]) >= 3:
        delta = round(week["avg_kg"] - previous["avg_kg"], 2)
        if week["food_ok"] < 5 or previous["food_ok"] < 5:
            notes.append("Сначала уточнить соблюдение рациона. Не менять калорийность.")
        else:
            goal = get(db, "profile").get("goal")
            if goal == "Набрать мышечную массу":
                if delta <= 0:
                    notes.append("Проверь размер порций, пропуски еды, шаги и кардио.")
                else:
                    notes.append("Уточни динамику рабочих весов и восстановление.")
            elif goal == "Похудеть":
                if delta < 0:
                    notes.append(
                        "Уточни самочувствие, восстановление и результаты тренировок."
                    )
                else:
                    notes.append("Проверь условия замеров, режим питания и активность.")
            elif goal == "Держать форму":
                notes.append(
                    "Сравни изменение с обычными колебаниями за прошлые недели."
                )
            elif goal == "Больше двигаться для здоровья":
                notes.append("Сравни шаги, регулярность занятий и самочувствие.")
            else:
                notes.append("Уточни критерий успеха для выбранной цели.")
    else:
        notes.append("Для сравнения нужно минимум три утренних замера в каждой неделе.")

    def low(n):
        entry = history.get(day(n), {})
        return min(int(entry.get(k, 5)) for k in ("well", "quality")) <= 2

    if low(0) or low(1):
        notes.append("Уточнить текущее самочувствие до обсуждения нагрузки.")
    if all(low(i) for i in range(3)):
        notes.append(
            "Три дня подряд низкие оценки. Обсудить восстановление и консультацию врача."
        )
    needs_review = bool(get(db, "plan-review"))
    return dict(
        plan_needs_review=needs_review,
        previous=previous,
        week=week,
        month=window(29, 0),
        delta_kg=delta,
        due=due,
        prompts=notes,
        last_entries=list(history.items())[-3:],
        plan=None if needs_review else latest(db, "plan"),
        pending=latest(db, "proposal"),
        last_review={k: latest(db, "check-" + k) for k in ("week", "month")},
    )
