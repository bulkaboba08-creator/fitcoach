MET = {
    "Силовые": 5,
    "Бег": 8,
    "Велосипед": 7,
    "Плавание": 6,
    "Игровые": 7,
    "Растяжка и йога": 2.5,
}
NO_TRAIN = "Без тренировок, только питание и шаги"


def net_energy(kind, kg, minutes):
    if kind in MET:
        return round((MET[kind] - 1) * kg * minutes / 600) * 10


def macros(kcal):
    return {
        "protein_g": round(kcal * 0.20 / 4),
        "fat_g": round(kcal * 0.30 / 9),
        "carbs_g": round(kcal * 0.50 / 4),
    }


def result(p, questions):
    if not p or p["age"] < 19:
        return {"status": "Для этого возраста автоматический расчет отключен"}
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
    if p["types"] != [NO_TRAIN]:
        freq = p.get("freq", "")
        dur = p.get("dur", "")
        if (
            len(p["types"]) != 1
            or p["types"][0] not in MET
            or not freq.isdigit()
            or not dur.isdigit()
        ):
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
