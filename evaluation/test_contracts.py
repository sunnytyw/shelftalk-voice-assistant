"""Fast regression checks for price boundaries, tool validation and shared web-cache admission."""

import json, os, re, sys, tempfile, unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import web_search
from agent import approved_private, matched, parse, run, validate_plan
from mcp_client import connect
from settings import ROOT
from catalog import search
from speech import transcribe
import wave


class Contracts(unittest.TestCase):
    def test_boundary_and_pieces(self):
        strict = search("penguin plush", 12.29)
        self.assertTrue(strict and all(r["price"] < 12.29 for r in strict))
        self.assertNotIn("B00B4WJB26", [r["sku"] for r in strict])  # exactly $12.29
        self.assertIn(
            "B00B4WJB26", [r["sku"] for r in search("penguin plush", 12.29, True)]
        )
        ranged = search("jigsaw puzzle", piece_min=350, piece_max=450)
        self.assertIn("B071GRMV63", [r["sku"] for r in ranged])
        self.assertTrue(all(350 <= r["pieces"] <= 450 for r in ranged))

    def test_changed_record(self):
        r = search("penguin plush")[0]
        self.assertEqual(approved_private([{**r, "price": 0.01}]), [])

    def test_variants_and_urls(self):
        r = search("penguin plush")[0]
        self.assertFalse(
            matched(
                r,
                {
                    "title": r["title"] + " Gift Set",
                    "url": "https://www.walmart.com/ip/397537625",
                },
            )
        )
        self.assertFalse(
            web_search.credible_url("https://auroragift.com.example.org/products/3395")
        )
        self.assertFalse(
            web_search.credible_url("https://someone@auroragift.com/products/3395")
        )
        self.assertFalse(web_search.credible_url("http://auroragift.com/products/3395"))
        self.assertEqual(
            web_search.normalized(
                [
                    {
                        "title": "Toy",
                        "url": "https://auroragift.com/products/3395",
                        "price": "12.00",
                        "currency": "CAD",
                    }
                ]
            )[0]["price"],
            None,
        )

    def test_web_cache_ttl_and_rate(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            web_search, "RUNS", Path(tmp)
        ), patch.dict(os.environ, {"WEB_PROVIDER": "retailer"}), patch.object(
            web_search, "retail_search", return_value=[]
        ) as backend, patch.object(
            web_search.time, "time", return_value=1000.0
        ) as clock:
            a = web_search.search_web("same")
            b = web_search.search_web("same")
            self.assertFalse(a["cache_hit"])
            self.assertTrue(b["cache_hit"])
            self.assertEqual(backend.call_count, 1)
            clock.return_value = 1181.0
            self.assertFalse(web_search.search_web("same")["cache_hit"])
            for i in range(7):
                self.assertEqual(web_search.search_web(str(i))["status"], "ok")
            self.assertEqual(web_search.search_web("ninth")["status"], "rate_limited")
            clock.return_value = 1242.0
            self.assertEqual(web_search.search_web("ninth")["status"], "ok")

    def test_silent_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "silence.wav"
            with wave.open(str(p), "wb") as w:
                w.setparams((1, 2, 16000, 0, "NONE", ""))
                w.writeframes(bytes(32000))
            with self.assertRaisesRegex(ValueError, "clear request"):
                transcribe(p)


class RouterChecks(unittest.TestCase):
    def test_price_phrasings(self):
        cases = {
            "Find a puzzle cheaper than $20": (20, False, None),
            "Find a puzzle for $20": (20, True, None),
            "Find a penguin plush under $12.29.": (12.29, False, None),
            "Find a puzzle between $10 and $20.": (20, True, 10),
            "Find a puzzle for around 20 bucks": (22, True, None),
        }
        for q, (budget, inclusive, low) in cases.items():
            r = parse(q)
            self.assertEqual(
                (r["budget"], r["inclusive"], r["min_price"]),
                (budget, inclusive, low),
                q,
            )

    def test_numbers_that_are_not_prices(self):
        self.assertIsNone(parse("Find a puzzle about 500 pieces.")["budget"])
        r = parse("Find a building set for a 6 year old under 30 dollars")
        self.assertEqual((r["budget"], r["age"]), (30, "6 year old"))

    def test_exclusions(self):
        r = parse("find a puzzle under 20 dollars, not Springbok")
        self.assertEqual(r["exclude_brands"], ["Springbok"])
        self.assertNotIn("springbok", r["query"])
        self.assertTrue(
            all(
                x["brand"] != "Springbok"
                for x in search(r["query"], 20, exclude_brands=r["exclude_brands"])
            )
        )
        self.assertEqual(
            parse("Find a puzzle without Christmas themes")["exclude_terms"],
            ["christmas"],
        )
        self.assertEqual(
            parse("Find a plush toy free of phthalates")["intent"], "clarify"
        )
        self.assertEqual(
            parse("I'm not sure, maybe a plush under 15")["intent"], "discover"
        )

    def test_safety_and_scope(self):
        self.assertEqual(
            parse("My son swallowed a magnet from a toy")["intent"], "decline"
        )
        self.assertIn(
            "Poison Control", parse("Can my kid swallow the slime?")["reason"]
        )
        self.assertEqual(
            parse("Is the penguin plush safe for a 1 year old?")["intent"], "unknown"
        )
        self.assertEqual(parse("What's the most popular puzzle?")["intent"], "unknown")

    def test_out_of_scope(self):
        self.assertEqual(
            parse("Can you summarize the Kim et al. (2024) paper?")["intent"],
            "out_of_scope",
        )
        self.assertEqual(
            parse("What's the weather tomorrow?")["intent"], "out_of_scope"
        )
        for q in (
            "penguin",
            "Find me a LEGO set",
            "slime",
            "Find a telescope under four dollars.",
        ):
            self.assertEqual(parse(q)["intent"], "discover", q)
        self.assertEqual(parse("Recommend something nice.")["intent"], "clarify")

    def test_child_age(self):
        from catalog import max_age_years, min_age_years

        self.assertEqual(min_age_years("36months-15years"), 3.0)
        self.assertEqual(min_age_years("4-12years"), 4.0)
        self.assertEqual(max_age_years("12months-5years"), 5.0)
        self.assertIsNone(max_age_years("3yearsandup"))
        self.assertEqual(
            parse("Find a building set for a 6 year old under 30 dollars")["child_age"],
            6,
        )
        self.assertEqual(
            parse("Find a plush toy for an 18 months old")["child_age"], 1.5
        )

    def test_named_comparison(self):
        self.assertEqual(
            parse("Which is better, the penguin or the poodle plush?")["targets"],
            ["penguin plush", "poodle plush"],
        )

    def test_plan_validation(self):
        route = parse("Find a penguin plush under 15 dollars")
        plan, query, fields, notes = validate_plan(
            route,
            {
                "use_rag": False,
                "use_web": True,
                "search_query": "penguin plush toy",
                "comparison_fields": ["price", "availability"],
                "reason": "stock",
            },
        )
        self.assertEqual(
            plan, ["rag.search", "web.search"]
        )  # private search is never skipped
        self.assertIn("model added web.search", notes)
        self.assertIn("availability", fields)
        live = parse("What is the current price of the penguin plush?")
        plan, _, _, notes = validate_plan(
            live,
            {
                "use_rag": True,
                "use_web": False,
                "search_query": "penguin plush",
                "comparison_fields": ["price"],
                "reason": "x",
            },
        )
        self.assertEqual(
            plan, ["rag.search", "web.search"]
        )  # live words always add web search
        _, query, _, notes = validate_plan(
            route,
            {
                "use_rag": True,
                "use_web": False,
                "search_query": "remote control helicopter",
                "comparison_fields": ["price"],
                "reason": "x",
            },
        )
        self.assertEqual(query, route["query"])  # a different product is rejected
        self.assertTrue(any("rejected" in n for n in notes))


class FakeSession:
    async def call_tool(self, name, args):
        return SimpleNamespace(isError=True, structuredContent=None, content=[])


class RequestChecks(unittest.IsolatedAsyncioTestCase):
    async def test_failed_private_search_is_not_no_match(self):
        with patch.dict(os.environ, {"MODEL_BACKEND": "rules"}):
            r = await run(
                "Find a penguin plush under 15 dollars",
                tts=False,
                session=FakeSession(),
                schemas={"rag.search": {}, "web.search": {}},
            )
        self.assertEqual(r["status"], "tool_error")
        self.assertIn("search failed", r["answer"])

    async def test_overlong_request_is_a_clean_error(self):
        # Raised before the MCP connection opens, so harnesses see a ValueError, not an ExceptionGroup.
        with self.assertRaises(ValueError):
            await run("x" * 801, tts=False)

    def test_grounding_check_catches_changes(self):
        sys.path.insert(0, str(ROOT / "evaluation"))
        from run_scenarios import grounding

        traces = json.loads((ROOT / "evidence/scenario_traces.json").read_text())
        good = next(t["run"] for t in traces if t["id"] == "D01")
        self.assertTrue(grounding(good))
        amount = re.search(r"\$\d+\.\d\d", good["answer"])[0]
        changed = f"${float(amount[1:]) + 1:.2f}"
        wrong_price = {**good, "answer": good["answer"].replace(amount, changed, 1)}
        self.assertFalse(grounding(wrong_price))
        prices = [f"${row['price']:.2f}" for row in good["rows"][:2]]
        swapped = re.sub(
            r"\$\d+\.\d{2}",
            lambda m: {prices[0]: prices[1], prices[1]: prices[0]}.get(m[0], m[0]),
            good["answer"],
        )
        self.assertNotEqual(swapped, good["answer"])
        self.assertFalse(grounding({**good, "answer": swapped}))
        retailer = next(t["run"] for t in traces if t["id"] == "W06")
        self.assertTrue(grounding(retailer))
        cross_source = retailer["answer"].replace("$19.81 [W1]", "$16.50 [W1]")
        self.assertNotEqual(cross_source, retailer["answer"])
        self.assertFalse(grounding({**retailer, "answer": cross_source}))
        first = good["rows"][0]["doc_id"]
        missing = {**good, "answer": good["answer"].replace(f"[{first}]", "")}
        self.assertFalse(grounding(missing))

    async def test_sales_data_and_spoken_limits(self):
        prompt = json.loads((ROOT / "evidence/proof_paired.json").read_text())[
            "transcript"
        ][1]["question"]
        result = await run(prompt, tts=False)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["calls"], [])
        self.assertIn("transaction records", result["spoken"])
        constraints = parse(
            "Find a puzzle under four hundred and fifty pieces for twenty dollars or less."
        )
        self.assertEqual(constraints["piece_max"], 449)
        self.assertEqual(constraints["budget"], 20)
        self.assertTrue(constraints["inclusive"])

    async def test_spoken_stock_and_its_source(self):
        original = json.loads((ROOT / "evidence/live_run.json").read_text())["live"]
        question = "Is the Aurora World Perky Penguin plush in stock?"
        with patch.dict(os.environ, {"MODEL_BACKEND": "rules"}):
            async with connect() as (session, schemas):
                for status, expected in [
                    ("available", "in stock"),
                    (None, "could not verify"),
                    ("unavailable", "unavailable"),
                ]:

                    async def evidence(_):
                        row = {**original["results"][0], "availability": status}
                        return {**original, "results": [row]}

                    result = await run(
                        question,
                        tts=False,
                        session=session,
                        schemas=schemas,
                        web_override=evidence,
                    )
                    self.assertIn(expected, result["spoken"].lower())
                    self.assertIn("[W1]", result["answer"])
                    self.assertEqual(
                        result["checked_offer"]["live"]["observed_at"], original["at"]
                    )
                    self.assertEqual(bool(result["rows"]), status == "available")


if __name__ == "__main__":
    unittest.main(verbosity=2)
