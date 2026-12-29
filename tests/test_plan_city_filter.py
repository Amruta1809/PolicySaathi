import unittest
from pathlib import Path
from unittest.mock import patch

import app
import pandas as pd


class PlanCityFilterTests(unittest.TestCase):
    def setUp(self):
        plan_frames = [
            pd.read_csv(Path(__file__).parents[1] / filename)
            for filename in (
                "health_plans.csv",
                "health_plans_8_lakh.csv",
                "health_plans_10_lakh.csv",
            )
        ]
        plans = pd.concat(
            (frame for frame in plan_frames if not frame.empty),
            ignore_index=True,
        )
        plans.insert(0, "source_file", "health_plans.csv")
        plans.insert(1, "source_order", 0)
        plans.insert(2, "row_number", range(1, len(plans) + 1))
        ratios = pd.read_csv(
            Path(__file__).parents[1] / "insurer_claim_settled_ratios.csv"
        )
        self.database_patcher = patch(
            "app.load_plan_tables",
            return_value=(plans, ratios),
        )
        self.database_patcher.start()
        self.addCleanup(self.database_patcher.stop)
        self.profile = {
            "age": 35,
            "city": "Pune",
            "cover": 500000,
            "family": "Individual",
            "illness": "",
        }

    def test_city_filter_is_case_insensitive_and_ignores_outer_whitespace(self):
        pune_plans = app.matches(self.profile)
        self.profile["city"] = " pUnE "

        normalized_plans = app.matches(self.profile)

        self.assertTrue(pune_plans)
        self.assertEqual(
            {plan["plan_name"] for plan in pune_plans},
            {plan["plan_name"] for plan in normalized_plans},
        )
        self.assertTrue(
            all(plan["city"].strip().casefold() == "pune" for plan in normalized_plans)
        )

    def test_unavailable_city_has_no_recommendations_or_chat_context(self):
        self.profile["city"] = "Kolhapur"

        self.assertEqual([], app.matches(self.profile))
        self.assertEqual([], app.all_visible_plans(self.profile))

    def test_claim_ratios_are_numeric_for_comparison_display(self):
        plans = app.load_plans("")

        self.assertTrue(
            pd.api.types.is_numeric_dtype(plans["filled_claim_settlement_ratio"])
        )
        self.assertTrue(
            pd.api.types.is_numeric_dtype(plans["claim_settled_ratio_2025_26"])
        )


if __name__ == "__main__":
    unittest.main()
