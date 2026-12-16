MET = {
    "Силовые": 5,
    "Бег": 8,
    "Велосипед": 7,
    "Плавание": 6,
    "Игровые": 7,
    "Растяжка и йога": 2.5,
}
WEEKLY_KEYS = {
    "Силовые": "strength",
    "Бег": "running",
    "Велосипед": "cycling",
    "Плавание": "swimming",
    "Игровые": "games",
    "Растяжка и йога": "stretching",
}
NO_TRAIN = "Без тренировок, только питание и шаги"


def net_energy(kind, kg, minutes):
    if kind in MET:
        return int((MET[kind] - 1) * kg * minutes / 600 + 0.5) * 10


def macros(kcal):
    return {
        "protein_g": round(kcal * 0.20 / 4),
        "fat_g": round(kcal * 0.30 / 9),
        "carbs_g": round(kcal * 0.50 / 4),
    }


# Health Canada, EER для 14–18 лет. Последние 20 ккал учитывают рост.
TEEN_EER = {
    "Мужской": (
        3.68,
        [
            (-447.51, 13.01, 13.15),
            (19.12, 8.62, 20.28),
            (-388.19, 12.66, 20.46),
            (-671.75, 15.38, 23.25),
        ],
    ),
    "Женский": (
        -22.25,
        [
            (55.59, 8.43, 17.07),
            (-297.54, 12.77, 14.73),
            (-189.55, 11.74, 18.34),
            (-709.59, 18.22, 14.25),
        ],
    ),
}


def teen_result(p, questions):
    levels = next(
        q["opts"][:4] for q in questions[2]["qs"] if q["key"] == "total_activity"
    )
    age_factor, rows = TEEN_EER[p["sex"]]
    estimates = {
        level: round(c + age_factor * p["age"] + h * p["height"] + w * p["weight"] + 20)
        for level, (c, h, w) in zip(levels, rows)
    }
    info = {
        "method": "EER",
        "status": "Оценка с учетом роста, без дефицита и профицита",
    }
    level = p.get("total_activity")
    if level in estimates:
        info["daily_kcal"] = estimates[level]
    else:
        info["by_activity_kcal"] = estimates
        info["clarify"] = "Уточни общую активность за неделю с учетом тренировок"
    if (
        p["group"] != "Основная"
        or p.get("conditions")
        or p.get("limits")
        or p.get("special") == "Да"
    ):
        info["clarify"] = (
            info.get("clarify", "") + " Уточни рекомендации врача"
        ).strip()
    return info


def result(p, questions):
    if not p or p["age"] < 14:
        return {"status": "Для этого возраста автоматический расчет отключен"}
    if p["age"] < 18:
        return teen_result(p, questions)
    base = (
        10 * p["weight"]
        + 6.25 * p["height"]
        - 5 * p["age"]
        + (5 if p["sex"] == "Мужской" else -161)
    )
    info = {"rest_kcal": round(base)}
    pal = dict(zip(questions[2]["qs"][0]["opts"], [1.2, 1.375, 1.55, 1.725])).get(
        p["day"]
    )
    if pal is None:
        return dict(info, clarify="Уточни обычную активность")
    extra = 0
    if len(p["types"]) > 1:
        for kind in p["types"]:
            if kind not in MET:
                return dict(
                    info,
                    clarify="Уточни вид и продолжительность дополнительных занятий",
                )
            minutes = p.get(WEEKLY_KEYS[kind])
            if not minutes:
                return dict(
                    info, clarify="Уточни минуты за неделю для каждого вида тренировок"
                )
            extra += (MET[kind] - 1) * p["weight"] * minutes / 420
    elif p["types"] != [NO_TRAIN]:
        freq = p.get("freq", "")
        dur = p.get("dur", "")
        if p["types"][0] not in MET or not freq.isdigit() or not dur.isdigit():
            return dict(
                info, clarify="Уточни частоту и длительность каждого вида занятий"
            )
        extra = (MET[p["types"][0]] - 1) * p["weight"] * int(freq) * int(dur) / 420
    daily = round(base * pal + extra)
    info.update(daily_kcal=daily)
    if p["group"] != "Основная" or p.get("conditions") or p.get("limits"):
        return dict(info, clarify="Уточни ограничения и рекомендации врача")
    factors = {
        "Набрать мышечную массу": 1.10,
        "Похудеть": 0.85,
        "Держать форму": 1,
        "Больше двигаться для здоровья": 1,
    }
    bmi = p["weight"] / (p["height"] / 100) ** 2
    if p["goal"] not in factors or bmi < 18.5 or p.get("special") == "Да":
        return dict(info, clarify="Уточни цель и допустимость расчета рациона")
    target = round(max(base, daily * factors[p["goal"]]) / 10) * 10
    return dict(info, example_kcal=target, **macros(target))


def lean_estimate(weight_kg, body_fat_pct):
    """Дополнительная оценка по известному составу тела взрослого."""
    if not (weight_kg > 0 and 0 < body_fat_pct < 100):
        raise ValueError("Проверь вес и процент жира")
    lean_kg = weight_kg * (1 - body_fat_pct / 100)
    return {"lean_kg": round(lean_kg, 2), "rest_kcal": round(370 + 21.6 * lean_kg)}


def macro_budget(kcal, protein_g, *, fat_g=None, fat_pct=None):
    """Распределение согласованной калорийности по заданным БЖУ."""
    if (fat_g is None) == (fat_pct is None):
        raise ValueError("Задай жиры либо в граммах, либо в процентах энергии")
    if fat_pct is not None:
        if not 0 <= fat_pct <= 100:
            raise ValueError("Проверь долю жиров")
        fat_g = kcal * fat_pct / 100 / 9
    if not (kcal > 0 and protein_g >= 0 and fat_g >= 0):
        raise ValueError("Проверь калорийность и количество белков и жиров")
    remaining = kcal - 4 * protein_g - 9 * fat_g
    if remaining < -1e-8:
        raise ValueError("Белки и жиры превышают согласованную калорийность")
    return {"protein_g": protein_g, "fat_g": fat_g, "carbs_g": max(0, remaining) / 4}


def scale_portion(nutrients, portion_g, total_g=100):
    """Для этикетки используй 100 г, для блюда – полную массу после готовки."""
    if not (portion_g >= 0 and total_g > 0) or any(v < 0 for v in nutrients.values()):
        raise ValueError("Проверь массу порции и данные о составе")
    return {key: value * portion_g / total_g for key, value in nutrients.items()}
