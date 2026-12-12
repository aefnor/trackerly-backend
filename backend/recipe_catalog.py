"""Live, per-request access to the MyPlate.food recipe API.

The API's free tier does not permit bulk mirroring, so this module deliberately
does not persist or cache catalog responses.
"""

import re
import asyncio
from typing import Any

import httpx
from fastapi import HTTPException


API_BASE = "https://myplate.food/api/v1/recipes"
SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


async def search_recipes(params: dict[str, Any]) -> dict[str, Any]:
    payload = await _get(API_BASE, params)
    results = payload.get("results")
    query = str(params.get("q", "")).strip()
    if results or len(query.split()) < 2:
        return payload

    # The upstream catalog searches multiword phrases literally. When that
    # yields nothing, search each term and return clearly labeled related ideas.
    terms = [term for term in re.findall(r"[\w'-]+", query) if len(term) > 1][:4]
    if len(terms) < 2:
        return payload
    alternatives = await asyncio.gather(
        *(_get(API_BASE, {**params, "q": term}) for term in terms)
    )
    lists = [item.get("results", []) for item in alternatives]
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    while any(lists) and len(merged) < int(params.get("limit", 20)):
        for items in lists:
            while items:
                recipe = items.pop(0)
                slug = recipe.get("slug")
                if slug and slug not in seen:
                    seen.add(slug)
                    merged.append(recipe)
                    break
            if len(merged) >= int(params.get("limit", 20)):
                break

    payload["results"] = merged
    payload["total"] = len(merged)
    payload["search_note"] = (
        f"No exact match for {query}; showing recipes related to individual words in your search."
    ) if merged else None
    return payload


async def get_recipe(slug: str) -> dict[str, Any]:
    if not SLUG_PATTERN.fullmatch(slug):
        raise HTTPException(status_code=404, detail="Recipe not found.")
    return await _get(f"{API_BASE}/{slug}")


async def _get(url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=3.0)) as client:
            response = await client.get(url, params=params)
    except httpx.TimeoutException as error:
        raise HTTPException(
            status_code=504,
            detail="The recipe catalog took too long to respond. Try again shortly.",
        ) from error
    except httpx.HTTPError as error:
        raise HTTPException(
            status_code=502,
            detail="The recipe catalog is temporarily unavailable.",
        ) from error

    if response.status_code == 429:
        raise HTTPException(
            status_code=429,
            detail="The recipe catalog is busy. Please wait a moment and try again.",
            headers={"Retry-After": response.headers.get("Retry-After", "60")},
        )
    if response.status_code == 404:
        raise HTTPException(status_code=404, detail="Recipe not found.")
    if response.is_error:
        raise HTTPException(
            status_code=502,
            detail="The recipe catalog returned an error. Try again shortly.",
        )
    try:
        payload = response.json()
    except ValueError as error:
        raise HTTPException(
            status_code=502,
            detail="The recipe catalog returned an invalid response.",
        ) from error
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=502,
            detail="The recipe catalog returned an invalid response.",
        )
    return payload
