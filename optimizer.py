import json


def optimize_smoothie(
    items_json: str,
    target_kcal: float,
    target_protein: float,
    max_weight: int = 450,
    exclude_text: str = "",
) -> str:
    """Подбирает граммовки ингредиентов под цель по ккал, белку и весу."""
    raw_items = json.loads(items_json)
    banned = [
        word.strip().lower()
        for word in exclude_text.split(",")
        if word.strip()
    ]

    def allowed(item: dict) -> bool:
        name = str(item.get("name", "")).lower()
        return not any(word in name for word in banned)

    candidates = [
        item for item in raw_items
        if allowed(item) and float(item.get("grams", 0)) > 0
    ]

    # Берём по одному подходящему представителю каждой категории
    picks = []
    used_names = set()
    category_rules = [
        ("base", lambda x: x["kcal_100"] <= 70),
        ("fruits", lambda x: x["carb_100"] >= 7),
        ("greens", lambda x: x["kcal_100"] <= 55),
        ("superfoods", lambda x: x["protein_100"] >= 15),
    ]

    normalized = []
    for item in candidates:
        g = float(item["grams"])
        normalized.append({
            "id": item["id"],
            "category": item.get("category", "base"),
            "baseName": item.get("baseName", item["name"]),
            "name": item["name"],
            "kcal_100": float(item.get("kcal", 0)) * 100.0 / g,
            "protein_100": float(item.get("protein", 0)) * 100.0 / g,
            "fat_100": float(item.get("fat", 0)) * 100.0 / g,
            "carb_100": float(item.get("carb", 0)) * 100.0 / g,
        })

    for cat, rule in category_rules:
        pool = [
            x for x in normalized
            if x["category"] == cat and rule(x) and x["name"] not in used_names
        ]
        if not pool:
            pool = [x for x in normalized if x["category"] == cat]
        if not pool:
            continue
        # Для белковой цели сортируем суперфуды и основу по белку на 100 ккал
        if cat in ("superfoods", "base") and target_protein >= 18:
            pool.sort(
                key=lambda x: x["protein_100"] / max(x["kcal_100"], 15.0),
                reverse=True,
            )
        chosen = pool[0]
        picks.append(chosen)
        used_names.add(chosen["name"])

    if not picks:
        return json.dumps({"error": "После исключений не осталось продуктов."}, ensure_ascii=False)

    bounds = {
        "base": (100, 260),
        "fruits": (50, 180),
        "greens": (20, 100),
        "superfoods": (5, 45),
    }

    grams = []
    for item in picks:
        lo, hi = bounds.get(item["category"], (20, 150))
        grams.append(int((lo + hi) // 2 // 5 * 5))

    def totals(g_list):
        kcal = sum(p["kcal_100"] * g / 100.0 for p, g in zip(picks, g_list))
        prot = sum(p["protein_100"] * g / 100.0 for p, g in zip(picks, g_list))
        fat = sum(p["fat_100"] * g / 100.0 for p, g in zip(picks, g_list))
        carb = sum(p["carb_100"] * g / 100.0 for p, g in zip(picks, g_list))
        weight = sum(g_list)
        return kcal, prot, fat, carb, weight

    def loss(g_list):
        kcal, prot, _, _, weight = totals(g_list)
        kcal_err = ((kcal - target_kcal) / max(target_kcal, 50.0)) ** 2
        prot_err = ((prot - target_protein) / max(target_protein, 5.0)) ** 2
        weight_pen = max(0, weight - max_weight) * 0.02
        return kcal_err * 2.2 + prot_err * 2.5 + weight_pen

    # Координатный спуск по шагам 15 г и 5 г
    for step in (15, 5):
        for _ in range(24):
            improved = False
            best_loss = loss(grams)
            for idx, item in enumerate(picks):
                lo, hi = bounds.get(item["category"], (20, 150))
                for delta in (-step, step):
                    cand_g = grams[idx] + delta
                    if cand_g < lo or cand_g > hi:
                        continue
                    trial = list(grams)
                    trial[idx] = cand_g
                    cand_loss = loss(trial)
                    if cand_loss + 1e-6 < best_loss:
                        grams = trial
                        best_loss = cand_loss
                        improved = True
            if not improved:
                break

    kcal, prot, fat, carb, weight = totals(grams)
    result_items = []
    for item, g in zip(picks, grams):
        factor = g / 100.0
        result_items.append({
            "id": f"py_{item['id']}_{g}",
            "category": item["category"],
            "baseName": item["baseName"],
            "name": f"{item['baseName']} (Python-подбор)",
            "grams": int(g),
            "kcal": round(item["kcal_100"] * factor),
            "protein": round(item["protein_100"] * factor, 1),
            "fat": round(item["fat_100"] * factor, 1),
            "carb": round(item["carb_100"] * factor, 1),
            "custom": False,
        })

    return json.dumps(
        {
            "items": result_items,
            "totals": {
                "kcal": round(kcal),
                "protein": round(prot, 1),
                "fat": round(fat, 1),
                "carb": round(carb, 1),
                "grams": int(weight),
            },
        },
        ensure_ascii=False,
    )
