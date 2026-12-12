import unittest
from unittest.mock import AsyncMock, call, patch

from backend.recipe_catalog import API_BASE, search_recipes


class RecipeCatalogSearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_matches_do_not_trigger_fallback_searches(self):
        exact = {"slug": "chicken-salad", "name": "Chicken Salad"}
        with patch(
            "backend.recipe_catalog._get",
            new=AsyncMock(return_value={"results": [exact], "total": 1}),
        ) as get:
            result = await search_recipes({"q": "chicken salad", "limit": 12})

        self.assertEqual(result["results"], [exact])
        self.assertNotIn("search_note", result)
        get.assert_awaited_once_with(API_BASE, {"q": "chicken salad", "limit": 12})

    async def test_empty_multiword_search_returns_labeled_related_results(self):
        chicken = {"slug": "chicken-soup", "name": "Chicken Soup"}
        parmesan = {"slug": "parmesan-fish", "name": "Parmesan Fish"}

        async def respond(_url, params):
            return {
                "results": {
                    "chicken parm": [],
                    "chicken": [chicken],
                    "parm": [parmesan, chicken],
                }[params["q"]],
                "total": 1,
            }

        with patch("backend.recipe_catalog._get", new=AsyncMock(side_effect=respond)) as get:
            result = await search_recipes({"q": "chicken parm", "limit": 12})

        self.assertEqual(
            [recipe["slug"] for recipe in result["results"]],
            ["chicken-soup", "parmesan-fish"],
        )
        self.assertIn("No exact match", result["search_note"])
        self.assertIn("individual words", result["search_note"])
        self.assertEqual(
            get.await_args_list,
            [
                call(API_BASE, {"q": "chicken parm", "limit": 12}),
                call(API_BASE, {"q": "chicken", "limit": 12}),
                call(API_BASE, {"q": "parm", "limit": 12}),
            ],
        )

    async def test_empty_single_word_search_stays_empty_without_fallback(self):
        with patch(
            "backend.recipe_catalog._get",
            new=AsyncMock(return_value={"results": [], "total": 0}),
        ) as get:
            result = await search_recipes({"q": "zucchini", "limit": 12})

        self.assertEqual(result["results"], [])
        self.assertNotIn("search_note", result)
        get.assert_awaited_once()

    async def test_empty_multiword_search_stays_empty_when_terms_have_no_matches(self):
        with patch(
            "backend.recipe_catalog._get",
            new=AsyncMock(return_value={"results": [], "total": 0}),
        ) as get:
            result = await search_recipes({"q": "purple zucchini", "limit": 12})

        self.assertEqual(result["results"], [])
        self.assertIsNone(result["search_note"])
        self.assertEqual(get.await_count, 3)


if __name__ == "__main__":
    unittest.main()
