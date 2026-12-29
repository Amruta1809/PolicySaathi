"""OpenRouter-powered insurance comparison and Q&A."""
from __future__ import annotations

from typing import Any

import requests

DEFAULT_MODEL = "openai/gpt-4o-mini"


class AIChatError(RuntimeError):
    """Raised when the AI comparison or chat request cannot proceed."""


def _call_openrouter(
    messages: list[dict[str, str]],
    api_key: str,
    model: str = DEFAULT_MODEL,
    temperature: float = 0.2,
) -> str:
    if not api_key.strip():
        raise AIChatError("Set OPENROUTER_API_KEY to enable AI comparison and chat.")
    payload = {
        "model": model,
        "temperature": temperature,
        "messages": messages,
    }
    try:
        response = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key.strip()}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=(10, 90),
        )
    except requests.RequestException as error:
        raise AIChatError(f"Could not reach OpenRouter: {error}") from error

    if not response.ok:
        raise AIChatError(
            f"OpenRouter returned HTTP {response.status_code}. Check the key, model, and account."
        )
    try:
        data = response.json()
    except requests.exceptions.JSONDecodeError as error:
        raise AIChatError("OpenRouter returned an invalid JSON response.") from error

    choices = data.get("choices") if isinstance(data, dict) else None
    if (
        not isinstance(choices, list)
        or not choices
        or not isinstance(choices[0], dict)
        or not isinstance(choices[0].get("message"), dict)
        or not isinstance(choices[0]["message"].get("content"), str)
    ):
        raise AIChatError("OpenRouter returned no text answer.")
    answer = choices[0]["message"]["content"].strip()
    if not answer:
        raise AIChatError("OpenRouter returned an empty answer.")
    return answer


def build_plan_context(plans: list[dict[str, Any]], max_plans: int = 15) -> str:
    """Format structured plan records and CSR data into prompt context."""
    blocks: list[str] = []
    for plan in plans[:max_plans]:
        csr = plan.get("filled_claim_settlement_ratio", "Not available")
        csr_year = plan.get("filled_csr_year", "")
        csr_label = f"{csr}% ({csr_year})" if csr_year and str(csr) != "nan" else str(csr)
        breakdown = plan.get("breakdown", {})
        score_breakdown = (
            ", ".join(f"{name}: {points}" for name, points in breakdown.items())
            if isinstance(breakdown, dict)
            else ""
        )
        ratio_2025_26 = plan.get("claim_settled_ratio_2025_26")
        ratio_2024_25 = plan.get("claim_settled_ratio_2024_25")
        ratio_2025_26_label = (
            f"{float(ratio_2025_26):g}%"
            if ratio_2025_26 is not None and str(ratio_2025_26).lower() != "nan"
            else "Not available"
        )
        ratio_2024_25_label = (
            f"{float(ratio_2024_25):g}%"
            if ratio_2024_25 is not None and str(ratio_2024_25).lower() != "nan"
            else "Not available"
        )
        score_text = f"{plan['score']}/100" if "score" in plan else "Not scored"
        blocks.append(
            f"[Plan Data: {plan.get('insurer', 'Unknown')} - {plan.get('plan_name', 'Unknown')}]\n"
            f"- Record status: {plan.get('record_status', 'unknown')} | Score: {score_text}\n"
            f"- Rule-based score components (points): {score_breakdown or 'Not available'}\n"
            f"- Sum insured (INR): {plan.get('sum_insured_inr', 'N/A')} | Zone: {plan.get('zone', 'N/A')}\n"
            f"- UIN: {plan.get('plan_uin', 'N/A')} | Official product page: {plan.get('official_product_url', 'N/A')}\n"
            f"- Policy/prospectus link: {plan.get('official_policy_or_prospectus_url', 'N/A')}\n"
            f"- Entry age/eligibility: {plan.get('entry_age_and_eligibility', 'N/A')}\n"
            f"- Waiting periods: {plan.get('waiting_periods', 'N/A')}\n"
            f"- Room rent limit: {plan.get('room_rent_limit', 'N/A')}\n"
            f"- Co-pay: {plan.get('co_pay', 'N/A')}\n"
            f"- Pre/post hospitalisation: {plan.get('pre_and_post_hospitalisation', 'N/A')}\n"
            f"- No-claim bonus: {plan.get('no_claim_bonus', 'N/A')}\n"
            f"- Restoration benefit: {plan.get('restoration_benefit', 'N/A')}\n"
            f"- Maternity cover: {plan.get('maternity_cover', 'N/A')}\n"
            f"- Existing dataset CSR: {csr_label}\n"
            f"- Existing dataset CSR source: {plan.get('filled_csr_source', 'Not available')}\n"
            f"- Policybazaar claim-settled ratio FY2025-26: {ratio_2025_26_label}\n"
            f"- Policybazaar claim-settled ratio FY2024-25: {ratio_2024_25_label}\n"
            f"- Policybazaar ratio source: {plan.get('claim_settled_ratio_source', 'Not available')}\n"
            f"- Policybazaar ratio note: {plan.get('claim_settled_ratio_source_note', 'Not available')}\n"
            f"- Notes: {plan.get('notes', 'None')}"
        )
    return "\n\n".join(blocks)


def compare_plans_with_ai(
    profile: dict[str, Any],
    plans: list[dict[str, Any]],
    api_key: str,
    model: str = DEFAULT_MODEL,
) -> str:
    """Generate a personalized trade-off, red-flag, and CSR summary for matched plans."""
    if not plans:
        raise AIChatError("No matching plans are available to compare.")
    plan_context = build_plan_context(plans, max_plans=15)
    profile_summary = (
        f"Age: {profile.get('age')}, City: {profile.get('city')}, "
        f"Cover: INR {profile.get('cover')}, Type: {profile.get('family')}, "
        f"Existing illness: {profile.get('illness') or 'None reported'}"
    )
    messages = [
        {
            "role": "system",
            "content": (
                "You are PolicySaathi, an educational Indian health-insurance comparison assistant. "
                "Stay strictly within health insurance comparison and policy analysis. "
                "Use ONLY the provided user profile and [Plan Data] records. "
                "Do NOT invent premiums, claim guarantees, or unstated benefits. "
                "If a plan is marked partial or incomplete, say that its benefits require verification. "
                "Do not claim that a restriction applies unless the exact wording is present in [Plan Data]. "
                "Keep the Policybazaar claim-settled ratios separate from the existing dataset CSR; "
                "state their reporting periods and do not treat them as plan-specific or as claim guarantees. "
                "The ratio definition is unverified, so do not claim that differently sourced ratios are directly comparable. "
                "Cite each factual plan statement by writing the plan name in brackets, for example [Elevate]. "
                "Never provide a guarantee of purchase suitability or claim approval. "
                "Explain technical terms in plain language and describe practical trade-offs only when the plan data supports them. "
                "Explain that the rule-based score awards points for waiting periods, room rules, restoration, pre/post-hospitalisation, "
                "and listed extras; it does not measure claim approval, premiums, hospital networks, or overall suitability. "
                "Structure your response into four concise sections:\n"
                "1. **Personalized Trade-offs** (tailored to the user's age, city, cover type, and existing illness)\n"
                "2. **Red Flags / Watch-outs** (only highlight an exact restriction present in [Plan Data])\n"
                "3. **Claim-ratio context** (explain that the ratios are insurer-level historical context, not plan-level outcomes or guarantees; avoid listing every figure or treating different sources as directly comparable)\n"
                "4. **Verification Needed** (list missing or uncertain details and advise checking the official plan or insurer)"
            ),
        },
        {
            "role": "user",
            "content": f"User profile:\n{profile_summary}\n\nTop matched plans:\n{plan_context}",
        },
    ]
    return _call_openrouter(messages, api_key=api_key, model=model, temperature=0.2)


def answer_insurance_chat(
    question: str,
    plans: list[dict[str, Any]],
    profile: dict[str, Any],
    api_key: str,
    model: str = DEFAULT_MODEL,
    history: list[dict[str, str]] | None = None,
) -> str:
    """Answer insurance-only questions using structured plan data and CSR."""
    cleaned_question = question.strip()
    if not cleaned_question:
        raise ValueError("Enter an insurance question.")

    plan_context = build_plan_context(plans, max_plans=15)
    profile_summary = (
        f"Age: {profile.get('age')}, City: {profile.get('city')}, "
        f"Cover: INR {profile.get('cover')}, Type: {profile.get('family')}, "
        f"Existing illness: {profile.get('illness') or 'None reported'}"
    )

    messages: list[dict[str, str]] = [
        {
            "role": "system",
            "content": (
                "You are PolicySaathi, an educational Indian health-insurance assistant. "
                "ONLY answer questions related to health insurance, policy terms, waiting periods, "
                "coverage, exclusions, claim settlement ratios, insurer notes, or comparing plans. "
                "If the user's question is NOT related to insurance, politely refuse and ask them "
                "to ask a health-insurance question instead. "
                "Ground every factual claim about specific plans in the provided [Plan Data] and cite "
                "the plan name. If a detail is not in [Plan Data], say so clearly and advise verifying "
                "with the insurer. Do not invent premiums, eligibility, or coverage."
            ),
        }
    ]

    for turn in (history or [])[-6:]:
        role = turn.get("role")
        content = turn.get("content", "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})

    messages.append(
        {
            "role": "user",
            "content": (
                f"User profile:\n{profile_summary}\n\n"
                f"Available plans & CSR data:\n{plan_context}\n\n"
                f"Question: {cleaned_question}"
            ),
        }
    )
    return _call_openrouter(messages, api_key=api_key, model=model, temperature=0.2)
