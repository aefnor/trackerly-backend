"""Live, per-request access to the MyPlate.food recipe API.

The API's free tier does not permit bulk mirroring, so this module deliberately
does not persist or cache catalog responses.
"""

import re
from typing import Any

import httpx
from fastapi import HTTPException


API_BASE = "https://myplate.food/api/v1/recipes"
SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


async def search_recipes(params: dict[str, Any]) -> dict[str, Any]:
    return await _get(API_BASE, params)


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
