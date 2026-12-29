import unittest
from unittest.mock import patch

import pandas as pd
from fastapi.testclient import TestClient

import api


class PolicySaathiAPITests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(api.api)
        self.profile = {
            "age": 35,
            "city": "Pune",
            "cover": 500000,
            "family": "Individual",
            "illness": "",
        }

    @patch("api.insurance.run_comparison")
    def test_compare_returns_plans_and_json_safe_comparison(self, run_comparison):
        run_comparison.return_value = {
            "content": "Showing one matching plan.",
            "ai_summary": "",
            "plans": [{"plan_name": "Sample", "score": 84}],
            "table": pd.DataFrame(
                [{"Compare this": "Existing CSR", "Sample": float("nan")}]
            ),
        }

        response = self.client.post("/api/compare", json=self.profile)

        self.assertEqual(200, response.status_code)
        self.assertEqual("Sample", response.json()["plans"][0]["plan_name"])
        self.assertIsNone(response.json()["comparison"][0]["Sample"])

    def test_compare_validates_profile_age(self):
        response = self.client.post(
            "/api/compare",
            json={**self.profile, "age": 17},
        )

        self.assertEqual(422, response.status_code)

    @patch("api.insurance.beginner_term_answer", return_value="A waiting period is a delay.")
    def test_chat_answers_beginner_terms_without_openrouter(self, beginner_answer):
        response = self.client.post(
            "/api/chat",
            json={
                "question": "What is a waiting period?",
                "profile": self.profile,
            },
        )

        self.assertEqual(200, response.status_code)
        self.assertEqual("A waiting period is a delay.", response.json()["answer"])
        beginner_answer.assert_called_once()

    def test_chat_compares_health_and_general_insurance_without_openrouter(self):
        response = self.client.post(
            "/api/chat",
            json={
                "question": "Compare the health and general insurance",
                "profile": self.profile,
            },
        )

        self.assertEqual(200, response.status_code)
        answer = response.json()["answer"]
        self.assertIn("health insurance is therefore part", answer.lower())
        self.assertIn("motor, travel, home", answer.lower())


if __name__ == "__main__":
    unittest.main()
