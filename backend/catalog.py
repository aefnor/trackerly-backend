import os
import asyncio
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException

NUTRIENT_IDS = {
    "fiber_g": 1079,
    "calcium_mg": 1087,
    "iron_mg": 1089,
    "magnesium_mg": 1090,
    "potassium_mg": 1092,
    "sodium_mg": 1093,
    "vitamin_a_ug": 1106,
    "vitamin_d_ug": 1114,
    "vitamin_c_mg": 1162,
    "vitamin_b12_ug": 1178,
}


def _finite(value):
    try:
        number = float(value)
        return number if number >= 0 and number < float("inf") else None
    except (TypeError, ValueError):
        return None


def _usda_food(food: dict) -> dict:
    nutrients = {
        nutrient["nutrientId"]: nutrient.get("value")
        for nutrient in food.get("foodNutrients", [])
        if "nutrientId" in nutrient
    }
    energy = next(
        (nutrients[key] for key in (1008, 2047, 2048) if nutrients.get(key) is not None),
        None,
    )
    return {
        "id": food["fdcId"],
        "name": food["description"],
        "brand": food.get("brandOwner"),
        "source": "usda",
        "source_label": "USDA FoodData Central",
        "calories_per_100g": energy,
        "macros_per_100g": {
            "proteins": nutrients.get(1003),
            "fats": nutrients.get(1004),
            "carbohydrates": nutrients.get(1005),
        },
        "nutrients_per_100g": {
            name: nutrients[key]
            for name, key in NUTRIENT_IDS.items()
            if nutrients.get(key) is not None
        },
    }


def _open_food_facts_food(food: dict) -> dict | None:
    name = (food.get("product_name") or food.get("product_name_en") or "").strip()
    code = str(food.get("code") or "").strip()
    nutrients = food.get("nutriments") or {}
    if not name or not code:
        return None
    return {
        "id": f"off:{code}",
        "name": name,
        "brand": food.get("brands") or None,
        "source": "openfoodfacts",
        "source_label": "Open Food Facts",
        "source_url": f"https://world.openfoodfacts.org/product/{code}",
        "calories_per_100g": _finite(
            nutrients.get("energy-kcal_100g")
            if nutrients.get("energy-kcal_100g") is not None
            else nutrients.get("energy-kcal")
        ),
        "macros_per_100g": {
            "proteins": _finite(nutrients.get("proteins_100g")),
            "fats": _finite(nutrients.get("fat_100g")),
            "carbohydrates": _finite(nutrients.get("carbohydrates_100g")),
        },
        "nutrients_per_100g": {
            "fiber_g": _finite(nutrients.get("fiber_100g")),
            "sodium_mg": _finite(nutrients.get("sodium_100g")),
        },
    }


async def _search_usda(client: httpx.AsyncClient, query: str) -> list[dict] | None:
    params = {
        "api_key": os.getenv("USDA_FDC_API_KEY") or "DEMO_KEY",
        "query": query,
        "pageSize": 12,
    }
    try:
        response = await client.get(
            "https://api.nal.usda.gov/fdc/v1/foods/search", params=params
        )
        response.raise_for_status()
        foods = response.json().get("foods", [])
        return [_usda_food(food) for food in foods if food.get("fdcId")]
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        return None


async def _search_open_food_facts(
    client: httpx.AsyncClient, query: str
) -> list[dict] | None:
    params = urlencode({
        "search_terms": query,
        "json": 1,
        "page_size": 12,
        "fields": "code,product_name,product_name_en,brands,nutriments",
    })
    try:
        response = await client.get(
            f"https://world.openfoodfacts.org/cgi/search.pl?{params}"
        )
        response.raise_for_status()
        products = response.json().get("products", [])
        results = []
        for product in products:
            item = _open_food_facts_food(product)
            if item:
                results.append(item)
        return results
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        return None


async def search_usda(query: str) -> list[dict]:
    """Search both catalogs concurrently, preferring USDA when it has matches."""
    timeout = httpx.Timeout(5.0, connect=3.0)
    headers = {"User-Agent": "Trackerly/1.0 (nutrition food search)"}
    async with httpx.AsyncClient(timeout=timeout, headers=headers) as client:
        usda_results, open_food_facts_results = await asyncio.gather(
            _search_usda(client, query),
            _search_open_food_facts(client, query),
        )
        if usda_results:
            return usda_results
        if open_food_facts_results:
            return open_food_facts_results

    if usda_results is None:
        raise HTTPException(
            status_code=503,
            detail="Food search is temporarily unavailable. Please try again.",
        )
    return []


async def estimate_catalog_nutrition(
    query: str, amount: str = "1", unit: str = "serving"
) -> dict | None:
    """Find a catalog match and scale its nutrient profile to the requested portion."""
    try:
        candidates = await search_usda(query)
    except HTTPException:
        return None
    if not candidates:
        return None

    def score(item: dict) -> tuple[float, int]:
        query_words = set(query.lower().replace("&", "and").split())
        name_words = set(str(item.get("name", "")).lower().replace("&", "and").split())
        overlap = len(query_words & name_words)
        exact = int(" ".join(query.lower().split()) == " ".join(str(item.get("name", "")).lower().split()))
        return (overlap / max(len(query_words), 1) + exact, overlap)

    candidate = max(candidates, key=score)
    if score(candidate)[1] == 0:
        return None

    per_100 = {
        "calories": _finite(candidate.get("calories_per_100g")),
        **{key: _finite(value) for key, value in candidate.get("macros_per_100g", {}).items()},
        **{key: _finite(value) for key, value in candidate.get("nutrients_per_100g", {}).items()},
    }
    serving_grams = None
    serving_label = None
    food_portions = []

    if candidate.get("source") == "usda":
        api_key = os.getenv("USDA_FDC_API_KEY") or "DEMO_KEY"
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=3.0)) as client:
                response = await client.get(
                    f"https://api.nal.usda.gov/fdc/v1/food/{candidate['id']}",
                    params={"api_key": api_key},
                )
                response.raise_for_status()
                details = response.json()
            serving_grams = _finite(details.get("servingSize"))
            serving_label = details.get("householdServingFullText")
            food_portions = details.get("foodPortions") or []
            if serving_grams and serving_grams > 0:
                label_nutrients = details.get("labelNutrients") or {}
                label_map = {
                    "calories": "calories", "proteins": "protein", "carbohydrates": "carbohydrates",
                    "fats": "fat", "fiber_g": "fiber", "sodium_mg": "sodium",
                    "cholesterol_mg": "cholesterol", "saturated_fat_g": "saturatedFat",
                    "trans_fat_g": "transFat", "sugar_g": "sugars",
                }
                for nutrient_id, field in ((1003, "proteins"), (1004, "fats"), (1005, "carbohydrates"),
                                           (1079, "fiber_g"), (1093, "sodium_mg"), (1253, "cholesterol_mg"),
                                           (1258, "saturated_fat_g"), (1257, "trans_fat_g"), (2000, "sugar_g"),
                                           (1008, "calories")):
                    if field in per_100:
                        continue
                    nutrient = next((row for row in details.get("foodNutrients", [])
                                     if (row.get("nutrient") or {}).get("id") == nutrient_id), None)
                    if nutrient and nutrient.get("amount") is not None:
                        per_100[field] = _finite(nutrient["amount"])
                for field, label_key in label_map.items():
                    label_value = (label_nutrients.get(label_key) or {}).get("value")
                    if label_value is not None:
                        per_100[field] = _finite(label_value) * 100 / serving_grams
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            pass

    try:
        quantity = float(amount)
        if quantity < 0 or quantity > 10000:
            quantity = 1
    except (TypeError, ValueError):
        quantity = 1

    unit_key = unit.lower().strip()
    if unit_key.endswith("s") and unit_key not in {"glass", "cross"}:
        unit_key = unit_key[:-1]
    grams_per_unit = {
        "g": 1, "gram": 1, "kg": 1000, "kilogram": 1000,
        "oz": 28.3495, "ounce": 28.3495, "lb": 453.592, "pound": 453.592,
        "ml": 1, "milliliter": 1, "l": 1000, "liter": 1000,
        "cup": 240, "bowl": 350, "slice": 30, "piece": 100, "egg": 50,
        "tbsp": 15, "tablespoon": 15, "tsp": 5, "teaspoon": 5,
        "scoop": 100, "patty": 100, "fillet": 150, "breast": 170,
        "strip": 30, "link": 75, "cookie": 30, "square": 30,
        "can": 240, "bottle": 355, "glass": 240,
    }
    estimated_portion = False
    matching_portion = next((portion for portion in food_portions
        if unit_key not in {"serving", "portion", "drink"}
        and unit_key in " ".join(str(portion.get(key) or "") for key in ("portionDescription", "modifier", "measureUnit" )).lower()), None)
    if matching_portion and _finite(matching_portion.get("gramWeight")):
        base_amount = _finite(matching_portion.get("amount")) or 1
        grams = _finite(matching_portion["gramWeight"]) / base_amount * quantity
    elif unit_key in {"serving", "portion", "drink"} and serving_grams:
        grams = serving_grams * quantity
    elif unit_key in {"serving", "portion", "drink"} and food_portions:
        default_portion = next((portion for portion in food_portions if _finite(portion.get("gramWeight"))), None)
        if default_portion:
            grams = _finite(default_portion["gramWeight"]) / (_finite(default_portion.get("amount")) or 1) * quantity
        else:
            grams = 100 * quantity
            estimated_portion = True
    elif unit_key in grams_per_unit:
        grams = grams_per_unit[unit_key] * quantity
        estimated_portion = unit_key not in {"g", "kg", "oz", "lb", "ml", "l"}
        if serving_label and unit_key in serving_label.lower() and quantity == 1 and serving_grams:
            grams = serving_grams
            estimated_portion = False
    elif serving_grams:
        grams = serving_grams * quantity
        estimated_portion = True
    else:
        grams = 100 * quantity
        estimated_portion = True

    scale = grams / 100
    scaled = {key: value * scale for key, value in per_100.items() if value is not None}
    if not any(key in scaled for key in ("calories", "proteins", "carbohydrates", "fats")):
        return None
    return {
        "calories_per_portion": round(scaled["calories"]) if "calories" in scaled else None,
        "macronutrients": {
            key: round(scaled[key], 1) if key in scaled else None
            for key in ("carbohydrates", "proteins", "fats")
        },
        "micronutrients": {
            key: round(scaled[key], 1)
            for key in ("vitamin_a_ug", "vitamin_d_ug", "vitamin_c_mg", "vitamin_b12_ug", "calcium_mg", "iron_mg", "magnesium_mg", "potassium_mg")
            if key in scaled
        },
        "fiber_content": f"{scaled['fiber_g']:.1f} g" if "fiber_g" in scaled else "",
        "sugar": {"total": f"{scaled['sugar_g']:.1f} g"} if "sugar_g" in scaled else {},
        "sodium": f"{scaled['sodium_mg']:.0f} mg" if "sodium_mg" in scaled else "",
        "cholesterol": f"{scaled['cholesterol_mg']:.0f} mg" if "cholesterol_mg" in scaled else "",
        "fats": {
            "total": round(scaled["fats"], 1) if "fats" in scaled else None,
            "saturated_fats": f"{scaled['saturated_fat_g']:.1f} g" if "saturated_fat_g" in scaled else "",
            "trans_fats": f"{scaled['trans_fat_g']:.1f} g" if "trans_fat_g" in scaled else "",
        },
        "nutrition_source": candidate.get("source_label", "Food catalog"),
        "nutrition_match": candidate.get("name"),
        "nutrition_is_estimated": estimated_portion,
        "estimated_grams": round(grams, 1),
    }
