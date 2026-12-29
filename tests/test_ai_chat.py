import unittest
from unittest.mock import Mock, patch

import requests

from ai_chat import (
    AIChatError,
    answer_insurance_chat,
    build_plan_context,
    compare_plans_with_ai,
)

SAMPLE_PLANS = [
    {
        "insurer": "HDFC ERGO General Insurance",
        "plan_name": "my:Optima Secure",
        "record_status": "verified",
        "score": 85,
        "breakdown": {
            "Waiting": 20,
            "Room": 25,
            "Restore": 15,
            "Pre/Post": 10,
            "Extras": 5,
        },
        "sum_insured_inr": 500000,
        "zone": "Tier 2",
        "entry_age_and_eligibility": "Adults 18+",
        "waiting_periods": "Initial 30 days; pre-existing diseases 3 years",
        "room_rent_limit": "At actuals",
        "co_pay": "No co-pay",
        "pre_and_post_hospitalisation": "60 days pre; 180 days post",
        "no_claim_bonus": "Plus Benefit 50% per year",
        "restoration_benefit": "100% once per policy year",
        "maternity_cover": "No",
        "filled_claim_settlement_ratio": 98.85,
        "filled_csr_year": "FY2024-25",
        "claim_settled_ratio_2025_26": 94.2,
        "claim_settled_ratio_2024_25": 97.5,
        "claim_settled_ratio_source": "https://www.policybazaar.com/health-insurance/claim-settlement-ratio/",
        "claim_settled_ratio_source_note": "User-provided transcription; definition unverified",
        "plan_uin": "HDFHLIP25001V012425",
        "official_product_url": "https://www.hdfcergo.com/health-insurance",
        "official_policy_or_prospectus_url": "https://www.hdfcergo.com/health-insurance-policy",
        "notes": "Verified",
    }
]

SAMPLE_PROFILE = {
    "age": 30,
    "city": "Pune",
    "cover": 500000,
    "family": "Individual",
    "illness": "",
}


class AIChatTests(unittest.TestCase):
    def test_build_plan_context_includes_csr_and_plan_name(self):
        context = build_plan_context(SAMPLE_PLANS)
        self.assertIn("my:Optima Secure", context)
        self.assertIn("98.85% (FY2024-25)", context)
        self.assertIn("Policybazaar claim-settled ratio FY2025-26: 94.2%", context)
        self.assertIn("Policybazaar claim-settled ratio FY2024-25: 97.5%", context)
        self.assertIn("definition unverified", context)
        self.assertIn("UIN: HDFHLIP25001V012425", context)
        self.assertIn("https://www.hdfcergo.com/health-insurance", context)
        self.assertIn(
            "Rule-based score components (points): Waiting: 20, Room: 25, "
            "Restore: 15, Pre/Post: 10, Extras: 5",
            context,
        )

    def test_requires_api_key_for_chat(self):
        with self.assertRaisesRegex(AIChatError, "OPENROUTER_API_KEY"):
            answer_insurance_chat("Compare room rent", SAMPLE_PLANS, SAMPLE_PROFILE, "")

    def test_rejects_empty_question(self):
        with self.assertRaises(ValueError):
            answer_insurance_chat("   ", SAMPLE_PLANS, SAMPLE_PROFILE, "test-key")

    @patch("ai_chat.requests.post")
    def test_compare_plans_with_ai_sends_profile_and_plans(self, post):
        response = Mock()
        response.ok = True
        response.json.return_value = {
            "choices": [{"message": {"content": "1. **Personalized Trade-offs**: Good fit."}}]
        }
        post.return_value = response

        result = compare_plans_with_ai(SAMPLE_PROFILE, SAMPLE_PLANS, "test-key")

        self.assertIn("Personalized Trade-offs", result)
        user_msg = post.call_args.kwargs["json"]["messages"][1]["content"]
        self.assertIn("my:Optima Secure", user_msg)
        self.assertIn("Pune", user_msg)
        system_msg = post.call_args.kwargs["json"]["messages"][0]["content"]
        self.assertIn("Explain technical terms in plain language", system_msg)
        self.assertIn("not plan-level outcomes", system_msg)

    @patch("ai_chat.requests.post", side_effect=requests.Timeout("timed out"))
    def test_reports_openrouter_timeout(self, post):
        with self.assertRaisesRegex(AIChatError, "Could not reach OpenRouter"):
            answer_insurance_chat("What is the CSR?", SAMPLE_PLANS, SAMPLE_PROFILE, "test-key")


if __name__ == "__main__":
    unittest.main()
