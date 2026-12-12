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
