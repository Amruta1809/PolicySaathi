"""PolicySaathi educational health-insurance comparison & Q&A chatbot."""
from __future__ import annotations

import os

import pandas as pd
from ai_chat import (
    DEFAULT_MODEL,
    AIChatError,
    compare_plans_with_ai,
)
from postgres_store import load_plan_tables

AGE_RULES = {
    "Star Health and Allied Insurance": (18, 65),
    "Niva Bupa Health Insurance": (18, 99),
    "Care Health Insurance": (18, 99),
    "Aditya Birla Health Insurance": (18, None),
    "HDFC ERGO General Insurance": (18, None),
    "ICICI Lombard General Insurance": (6, 125),
    "Bajaj General Insurance": (18, None),
    "Tata AIG General Insurance": (18, 65),
    "The New India Assurance": (18, 65),
}
HORIZONTAL_COMPARISON_ROWS = [
    ("Insurer", "insurer"),
    ("Rule-based score", "score"),
    ("Policybazaar claim settled ratio (FY2025-26)", "claim_settled_ratio_2025_26"),
    ("Policybazaar claim settled ratio (FY2024-25)", "claim_settled_ratio_2024_25"),
    ("Existing dataset CSR", "filled_claim_settlement_ratio"),
    ("Existing CSR reporting year", "filled_csr_year"),
    ("Waiting periods", "waiting_periods"),
    ("Room-rent rule", "room_rent_limit"),
    ("Co-pay", "co_pay"),
    ("Pre/post hospitalisation", "pre_and_post_hospitalisation"),
    ("Restoration benefit", "restoration_benefit"),
    ("Maternity cover", "maternity_cover"),
    ("Record status", "record_status"),
    ("Official plan page", "official_product_url"),
]
def load_plans(database_url: str) -> pd.DataFrame:
    data, ratios = load_plan_tables(database_url)
    data = data.drop(columns=["source_file", "source_order", "row_number"])
    data["sum_insured_raw"] = data["sum_insured_inr"].astype(str)
    data["sum_insured_inr"] = pd.to_numeric(data["sum_insured_inr"], errors="coerce")
    data["filled_claim_settlement_ratio"] = pd.to_numeric(
        data["filled_claim_settlement_ratio"], errors="coerce"
    )
    ratios = ratios[ratios["project_insurer"].notna()].set_index("project_insurer")
    ratio_fields = [
        "claim_settled_ratio_2025_26",
        "claim_settled_ratio_2024_25",
        "source_url",
        "source_note",
    ]
    data = data.join(ratios[ratio_fields], on="insurer")
    data = data.rename(
        columns={
            "source_url": "claim_settled_ratio_source",
            "source_note": "claim_settled_ratio_source_note",
        }
    )
    data["claim_settled_ratio_2025_26"] = pd.to_numeric(
        data["claim_settled_ratio_2025_26"], errors="coerce"
    )
    data["claim_settled_ratio_2024_25"] = pd.to_numeric(
        data["claim_settled_ratio_2024_25"], errors="coerce"
    )
    return data


def eligible(row: pd.Series, age: int, cover: int) -> bool:
    minimum, maximum = AGE_RULES.get(row["insurer"], (18, None))
    age_ok = age >= minimum and (maximum is None or age <= maximum)
    cover_ok = (
        pd.notna(row["sum_insured_inr"]) and int(row["sum_insured_inr"]) == cover
    ) or "multiple sum-insured" in str(row.get("sum_insured_raw", "")).lower()
    return age_ok and cover_ok


def filter_by_city(data: pd.DataFrame, city: str) -> pd.DataFrame:
    normalized_city = str(city).strip().casefold()
    if not normalized_city:
        return data.iloc[0:0]
    cities = data["city"].fillna("").astype(str).str.strip().str.casefold()
    return data.loc[cities.eq(normalized_city)]


def score(row: pd.Series) -> tuple[int, dict[str, int]]:
    waits, room, restore, prepost = (
        str(row[name]).lower()
        for name in [
            "waiting_periods",
            "room_rent_limit",
            "restoration_benefit",
            "pre_and_post_hospitalisation",
        ]
    )
    wait_score = (
        5
        if "not yet extracted" in waits or waits == "nan"
        else (30 if "24 months" in waits and "pre-existing diseases 36" not in waits else 20)
    )
    room_score = (
        25
        if "actuals" in room or "any room" in room
        else (20 if "private" in room else (10 if "1%" in room else 5))
    )
    restore_score = (
        20
        if "unlimited" in restore
        else (15 if any(term in restore for term in ["100%", "once", "restored", "reset"]) else 5)
    )
    prepost_score = (
        15
        if "90 days pre" in prepost and "180 days post" in prepost
        else (10 if "60 days pre" in prepost and "90 days post" in prepost else 5)
    )
    extra = 6 if str(row["maternity_cover"]).lower().startswith(("yes", "available", "optional")) else 0
    if any(word in str(row["notes"]).lower() for word in ["wellness", "health check", "tele"]):
        extra += 4
    breakdown = {
        "Waiting": wait_score,
        "Room": room_score,
        "Restore": restore_score,
        "Pre/Post": prepost_score,
        "Extras": min(extra, 10),
    }
    return sum(breakdown.values()), breakdown


def beginner_watch_out(plan: dict) -> str:
    """Explain the plan's room-rent limitation in beginner-friendly terms."""
    room = str(plan.get("room_rent_limit", "Not stated"))
    room_lower = room.lower()

    if "actuals" in room_lower or "no room-rent sub-limit" in room_lower:
        return "Room choice looks flexible in this dataset, which can reduce the risk of a room-limit deduction."
    if "not stated" in room_lower or room_lower == "nan":
        return "The room limit is not clear in this record. Check the policy schedule before buying."
    return "Your hospital room choice matters: choosing a room above this limit can increase your own payment."


def horizontal_comparison_table(plans: list[dict]) -> pd.DataFrame:
    """Put plans in columns so a beginner can compare each feature side-by-side."""
    rows: list[dict[str, object]] = []
    for label, field in HORIZONTAL_COMPARISON_ROWS:
        row: dict[str, object] = {"Compare this": label}
        for plan in plans:
            plan_label = plan["plan_name"]
            value = plan.get(field, "Not stated")
            if field == "score":
                value = f"{value}/100"
            elif field in {
                "claim_settled_ratio_2025_26",
                "claim_settled_ratio_2024_25",
                "filled_claim_settlement_ratio",
            }:
                value = f"{value:.2f}%" if pd.notna(value) else "Not available"
            elif pd.isna(value):
                value = "Not stated"
            row[plan_label] = value
        rows.append(row)
    rows.append(
        {
            "Compare this": "Beginner watch-out",
            **{plan["plan_name"]: beginner_watch_out(plan) for plan in plans},
        }
    )
    return pd.DataFrame(rows)


def matches(profile: dict) -> list[dict]:
    data = filter_by_city(load_plans(os.getenv("DATABASE_URL", "")), profile["city"])
    if data.empty:
        return []
    data = data[data.record_status.eq("verified")]
    data = data[data.apply(lambda row: eligible(row, profile["age"], profile["cover"]), axis=1)]
    data = data[data.insurer.ne("The New India Assurance")]
    output = []
    for _, row in data.iterrows():
        total, breakdown = score(row)
        item = row.to_dict()
        item.update(score=total, breakdown=breakdown)
        output.append(item)
    return sorted(output, key=lambda item: item["score"], reverse=True)


def all_visible_plans(profile: dict) -> list[dict]:
    data = filter_by_city(load_plans(os.getenv("DATABASE_URL", "")), profile["city"])
    if data.empty:
        return []
    data = data[data.record_status.eq("verified")]
    data = data[data.insurer.ne("The New India Assurance")]
    output = []
    for _, row in data.iterrows():
        total, breakdown = score(row)
        item = row.to_dict()
        item.update(score=total, breakdown=breakdown)
        output.append(item)
    return sorted(output, key=lambda item: item["score"], reverse=True)


def is_comparison_intent(prompt: str) -> bool:
    lowered = prompt.lower()
    triggers = (
        "compare matching",
        "compare plans",
        "compare all",
        "comparison",
        "all plans",
        "all insurance",
        "all policies",
        "rank",
        "top plans",
        "best plan",
    )
    return any(trigger in lowered for trigger in triggers)


def is_zero_room_rent_intent(prompt: str) -> bool:
    lowered = prompt.lower()
    return (
        "room-rent" in lowered
        or "room rent" in lowered
        or "room cap" in lowered
        or "room sub-limit" in lowered
    )


def beginner_term_answer(prompt: str) -> str | None:
    """Answer essential insurance vocabulary directly for first-time users."""
    question = prompt.lower().strip()
    if (
        "general insurance" in question
        and "health" in question
        and any(
            trigger in question
            for trigger in ("compare", "difference", "versus", " vs ", "between")
        )
    ):
        return (
            "In India, **general insurance** usually means non-life insurance broadly, "
            "while **health insurance** is a product category focused on eligible medical "
            "and hospital expenses. Health insurance is therefore part of the wider general "
            "insurance space, although standalone health insurers also exist.\n\n"
            "General insurers may also offer motor, travel, home, or other non-life policies. "
            "Those cover different risks; a motor or home policy does not replace health cover. "
            "Compare policies based on the specific risk, covered expenses, exclusions, limits, "
            "and claim conditions."
        )
    answers = {
        "health insurance": (
            "**Health insurance** is a plan that helps pay eligible hospital and medical bills. "
            "You pay a premium (usually yearly), and the insurer pays eligible costs up to the policy's "
            "**sum insured**, after applying its rules.\n\n"
            "For example, with ₹5 lakh cover, the insurer can pay eligible claims up to ₹5 lakh during the policy period. "
            "It does not mean every illness or every bill is automatically paid: waiting periods, exclusions, room-rent limits, "
            "and co-pay can affect what is covered."
        ),
        "sum insured": (
            "**Sum insured** is the maximum amount the policy can pay for eligible claims during a policy year. "
            "For example, ₹5 lakh sum insured means eligible claims can be paid up to ₹5 lakh, subject to the policy terms."
        ),
        "co-pay": (
            "**Co-pay** means you pay a fixed percentage of an eligible claim and the insurer pays the rest. "
            "For a 10% co-pay on a ₹1 lakh eligible claim, you may pay ₹10,000 and the insurer may pay ₹90,000."
        ),
        "waiting period": (
            "A **waiting period** is the time after buying a policy during which some conditions or treatments are not covered. "
            "Common examples are the initial waiting period, pre-existing-disease waiting period, and specific-disease waiting period."
        ),
        "room rent": (
            "A **room-rent limit** is the hospital-room category or daily amount your policy allows. "
            "Choosing a room above that limit can sometimes reduce how much the insurer pays for related hospital expenses."
        ),
        "claim settlement ratio": (
            "**Claim Settlement Ratio (CSR)** is an insurer-level statistic showing the share of claims it settled in a reported period. "
            "It is useful context, but it is not a guarantee that your individual claim will be approved."
        ),
        "csr ratio": (
            "**Claim Settlement Ratio (CSR)** is an insurer-level statistic showing the share of claims it settled in a reported period. "
            "It is useful context, but it is not a guarantee that your individual claim will be approved."
        ),
        "what is csr": (
            "**Claim Settlement Ratio (CSR)** is an insurer-level statistic showing the share of claims it settled in a reported period. "
            "It is useful context, but it is not a guarantee that your individual claim will be approved."
        ),
        "restoration": (
            "**Restoration benefit** refills some or all of your sum insured after it is used by a claim. "
            "The exact rules vary: a plan may restore only once, only for a later claim, or exclude the same illness."
        ),
    }
    for term, answer in answers.items():
        if term in question:
            return answer
    return None


def answer_zero_room_rent(profile: dict) -> str:
    ranked = matches(profile)
    qualifying = []
    for plan in ranked:
        room = str(plan.get("room_rent_limit", "")).lower()
        if "actuals" in room or "no room-rent sub-limit" in room or "no general room sub-limit" in room:
            qualifying.append(
                f"- **{plan['insurer']} — {plan['plan_name']}**: {plan['room_rent_limit']}"
            )
    if not qualifying:
        return (
            "No plan in the matching dataset explicitly states room rent at actuals "
            "or no room-rent sub-limit. Confirm the current policy wording with the insurer."
        )
    return (
        "Based only on the matching plan dataset:\n\n"
        + "\n".join(qualifying)
        + "\n\nConfirm the latest policy wording because optional riders, room categories, "
        "and add-ons can change claim calculations."
    )


def run_comparison(profile: dict) -> dict:
    ranked = matches(profile)
    if not ranked:
        return {
            "role": "assistant",
            "content": "No verified plans match your current age, city, and cover filters. Try another filter or confirm available options with the insurer.",
            "plans": [],
        }

    top = ranked[0]
    lines = [
        f"Showing **{len(ranked)} matching plans** for **{profile['age']} yrs · {profile['city'].title()} · ₹{profile['cover'] / 100000:.0f} lakh · {profile['family']}**.",
        f"\n🏆 **Top Rule-Based Score:** `{top['plan_name']}` ({top['insurer']}) — **{top['score']} / 100**",
    ]
    if profile["illness"]:
        lines.append(
            "\n> **Note:** Existing illnesses can change underwriting, exclusions, waiting periods, or eligibility. Confirm with the insurer."
        )

    api_key = os.getenv("OPENROUTER_API_KEY", "")
    model = os.getenv("OPENROUTER_MODEL", DEFAULT_MODEL)
    ai_summary = ""
    if api_key.strip():
        try:
            ai_summary = compare_plans_with_ai(
                profile=profile,
                plans=ranked,
                api_key=api_key,
                model=model,
            )
        except AIChatError as error:
            lines.append(f"\n*AI summary unavailable: {error}*")
    else:
        lines.append(
            "\n*Tip: Set `OPENROUTER_API_KEY` to unlock AI-generated trade-offs and red-flag highlights.*"
        )

    return {
        "role": "assistant",
        "content": "\n".join(lines),
        "ai_summary": ai_summary,
        "table": horizontal_comparison_table(ranked),
        "plans": ranked,
    }
