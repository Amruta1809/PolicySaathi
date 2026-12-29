"""PolicySaathi educational health-insurance comparison & Q&A chatbot."""
from __future__ import annotations

import os

import pandas as pd
import streamlit as st
from ai_chat import (
    DEFAULT_MODEL,
    AIChatError,
    answer_insurance_chat,
    compare_plans_with_ai,
)
from postgres_store import load_plan_tables

CUSTOM_CSS = """
<style>
.block-container {
    padding-top: 1.5rem;
    padding-bottom: 2rem;
    max-width: 1320px;
}
footer {visibility: hidden;}
[data-testid="stMetricValue"] {
    font-size: 1.55rem;
}
.ps-plan-summary {
    min-height: 3.25rem;
}
.ps-rank-badge {
    display: inline-block;
    background: rgba(59, 130, 246, 0.18);
    color: #93c5fd;
    border: 1px solid rgba(59, 130, 246, 0.35);
    border-radius: 999px;
    padding: 0.15rem 0.6rem;
    font-size: 0.75rem;
    font-weight: 600;
    margin-bottom: 0.4rem;
}
.ps-rank-top {
    background: rgba(16, 185, 129, 0.18);
    color: #6ee7b7;
    border-color: rgba(16, 185, 129, 0.4);
}
</style>
"""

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
COMPARISON_FIELDS = [
    "insurer",
    "plan_name",
    "score",
    "filled_claim_settlement_ratio",
    "filled_csr_year",
    "waiting_periods",
    "room_rent_limit",
    "co_pay",
    "pre_and_post_hospitalisation",
    "restoration_benefit",
    "maternity_cover",
    "record_status",
]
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


def beginner_guide(plan: dict) -> dict[str, str]:
    """Turn important plan terms into a short, non-advisory beginner guide."""
    room = str(plan.get("room_rent_limit", "Not stated"))
    waits = str(plan.get("waiting_periods", "Not stated"))
    copay = str(plan.get("co_pay", "Not stated"))
    restore = str(plan.get("restoration_benefit", "Not stated"))
    room_lower = room.lower()
    copay_lower = copay.lower()

    if "actuals" in room_lower or "no room-rent sub-limit" in room_lower:
        room_tip = "Room choice looks flexible in this dataset, which can reduce the risk of a room-limit deduction."
    elif "not stated" in room_lower or room_lower == "nan":
        room_tip = "The room limit is not clear in this record. Check the policy schedule before buying."
    else:
        room_tip = "Your hospital room choice matters: choosing a room above this limit can increase your own payment."

    if "no co-pay" in copay_lower or "no mandatory" in copay_lower:
        copay_tip = "No mandatory co-pay is stated here. Co-pay means you pay a percentage of an eligible claim yourself."
    elif "optional" in copay_lower:
        copay_tip = "A co-pay option exists. Check whether it is selected in your quote, because it can lower premium but increase your share of a claim."
    else:
        copay_tip = "A co-pay may apply. This means you may pay part of an eligible claim from your own pocket."

    return {
        "best_for": "Useful to consider if its room, waiting-period, and restoration rules match what you need—not just because it has a high score.",
        "watch_out": room_tip,
        "terms": f"**Waiting period:** {waits}\n\n**Co-pay:** {copay_tip}\n\n**Restoration:** {restore}",
    }


def shorten(value: object, limit: int = 105) -> str:
    """Keep card previews readable; the full value remains in the details expander."""
    text = str(value).strip()
    return text if len(text) <= limit else f"{text[:limit].rsplit(' ', 1)[0]}…"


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
            **{plan["plan_name"]: beginner_guide(plan)["watch_out"] for plan in plans},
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


def render_hero() -> None:
    st.title("🛡️ PolicySaathi")
    st.caption("Compare Indian health insurance plans side-by-side & ask insurance questions · Educational use only")


def render_sidebar() -> tuple[dict, bool]:
    with st.sidebar:
        st.markdown("### ⚙️ Profile Filters")
        col1, col2 = st.columns(2)
        with col1:
            age = st.number_input("Age", 18, 100, 30)
            cover = st.selectbox(
                "Cover",
                [500000, 750000, 800000, 1000000],
                format_func=lambda value: f"₹{value / 100000:.0f}L",
            )
        with col2:
            city = st.text_input("City", "Pune")
            family = st.selectbox("Type", ["Individual", "Family floater"])

        illness = st.text_input("Existing illness (optional)", placeholder="e.g., Diabetes")

        st.divider()
        compare_clicked = st.button("⚖️ Compare matching plans", type="primary", use_container_width=True)
        if st.button("🗑️ Clear chat", use_container_width=True):
            st.session_state.pop("messages", None)
            st.rerun()

        st.divider()
        if os.getenv("OPENROUTER_API_KEY", "").strip():
            st.success("🟢 OpenRouter AI connected")
        else:
            st.info("🟡 Rule-based mode (set `OPENROUTER_API_KEY` for AI Q&A)")

    profile = {
        "age": int(age),
        "city": city.strip() or "Pune",
        "cover": int(cover),
        "family": family,
        "illness": illness,
    }
    return profile, compare_clicked


def render_top_cards(top_plans: list[dict]) -> None:
    """Render two wide, scannable plan cards per row instead of four narrow cards."""
    for row_start in range(0, len(top_plans), 2):
        cols = st.columns(2, gap="large")
        for offset, plan in enumerate(top_plans[row_start : row_start + 2]):
            idx = row_start + offset + 1
            with cols[offset]:
                with st.container(border=True):
                    badge_cls = "ps-rank-badge ps-rank-top" if idx == 1 else "ps-rank-badge"
                    badge_text = "🏆 #1 Best Match" if idx == 1 else f"#{idx} Match"
                    st.markdown(f'<span class="{badge_cls}">{badge_text}</span>', unsafe_allow_html=True)
                    st.markdown(f"### {plan['plan_name']}")
                    st.caption(plan["insurer"])

                    m1, m2 = st.columns(2)
                    m1.metric("Score", f"{plan['score']}/100")
                    ratio = plan.get("claim_settled_ratio_2025_26")
                    ratio_val = f"{ratio:.1f}%" if pd.notna(ratio) else "N/A"
                    m2.metric("Claim settled ratio · FY25-26", ratio_val)

                    st.progress(min(max(int(plan["score"]), 0), 100) / 100)
                    st.caption(" · ".join(f"{k}: {v}" for k, v in plan["breakdown"].items()))
                    st.markdown('<div class="ps-plan-summary">', unsafe_allow_html=True)
                    st.markdown(f"**Room rule:** {shorten(plan['room_rent_limit'])}")
                    st.markdown(f"**Restoration:** {shorten(plan['restoration_benefit'])}")
                    st.markdown("</div>", unsafe_allow_html=True)
                    guide = beginner_guide(plan)
                    with st.expander("See plan details & beginner guide"):
                        prior_ratio = plan.get("claim_settled_ratio_2024_25")
                        prior_ratio_val = (
                            f"{prior_ratio:.1f}%" if pd.notna(prior_ratio) else "Not available"
                        )
                        st.markdown(
                            f"**Policybazaar-reported insurer ratio:** FY2025-26 {ratio_val}; "
                            f"FY2024-25 {prior_ratio_val}"
                        )
                        source = plan.get("claim_settled_ratio_source")
                        if pd.notna(source):
                            st.markdown(f"[Ratio source]({source})")
                        source_note = plan.get("claim_settled_ratio_source_note")
                        if pd.notna(source_note):
                            st.caption(source_note)
                        st.caption(
                            "Insurer-level statistic, not plan-specific or a claim guarantee. "
                            "The supplied figures and metric definition have not been independently verified."
                        )
                        st.markdown(f"**Full room rule:** {plan['room_rent_limit']}")
                        st.markdown(f"**Full restoration benefit:** {plan['restoration_benefit']}")
                        st.markdown(f"**Who should consider it?**  \n{guide['best_for']}")
                        st.markdown(f"**Watch out for**  \n{guide['watch_out']}")
                        st.markdown("**What the key terms mean**")
                        st.markdown(guide["terms"])
                        st.caption(
                            "CSR is an insurer-level statistic, not a promise that your own claim will be paid. "
                            "Customer-review ratings are not included because this local dataset has no verified review source."
                        )
                    if plan["record_status"] != "verified":
                        st.warning("Incomplete record — verify wording.")
                    if pd.notna(plan.get("official_product_url")) and str(
                        plan["official_product_url"]
                    ).startswith("http"):
                        st.link_button("Official page ↗", plan["official_product_url"], use_container_width=True)


def render_message(message: dict) -> None:
    avatar = "🛡️" if message["role"] == "assistant" else "👤"
    with st.chat_message(message["role"], avatar=avatar):
        st.markdown(message["content"])
        if (table := message.get("table")) is not None:
            with st.expander("↔ Horizontal plan comparison", expanded=True):
                st.caption("Read across each row to compare the same feature for every plan.")
                st.dataframe(table, use_container_width=True, hide_index=True, height=520)
        if ai_summary := message.get("ai_summary"):
            with st.container(border=True):
                st.markdown("#### ✨ AI Trade-Offs, Red Flags & CSR Summary")
                st.markdown(ai_summary)


def handle_user_prompt(prompt: str, profile: dict) -> None:
    st.session_state.messages.append({"role": "user", "content": prompt})
    if is_zero_room_rent_intent(prompt):
        reply = {
            "role": "assistant",
            "content": answer_zero_room_rent(profile),
        }
        st.session_state.messages.append(reply)
    elif is_comparison_intent(prompt):
        with st.spinner("Comparing matching plans..."):
            reply = run_comparison(profile)
        st.session_state.messages.append(reply)
    elif beginner_answer := beginner_term_answer(prompt):
        st.session_state.messages.append({"role": "assistant", "content": beginner_answer})
    else:
        history = [
            {"role": m["role"], "content": m["content"]}
            for m in st.session_state.messages[:-1]
        ]
        try:
            with st.spinner("Analyzing insurance plans..."):
                answer = answer_insurance_chat(
                    question=prompt,
                    plans=all_visible_plans(profile),
                    profile=profile,
                    api_key=os.getenv("OPENROUTER_API_KEY", ""),
                    model=os.getenv("OPENROUTER_MODEL", DEFAULT_MODEL),
                    history=history,
                )
            reply = {"role": "assistant", "content": answer}
        except (AIChatError, ValueError) as error:
            reply = {"role": "assistant", "content": f"⚠️ {error}"}
        st.session_state.messages.append(reply)
    st.rerun()


def main() -> None:
    st.set_page_config(
        page_title="PolicySaathi · Health Insurance Assistant",
        page_icon="🛡️",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    profile, compare_clicked = render_sidebar()
    render_hero()

    if "messages" not in st.session_state:
        st.session_state.messages = [
            {
                "role": "assistant",
                "content": (
                    "Hi! I'm **PolicySaathi**. Adjust your profile in the sidebar or ask any question "
                    "about health insurance plans and Claim Settlement Ratios."
                ),
            }
        ]

    for message in st.session_state.messages:
        render_message(message)

    if compare_clicked:
        handle_user_prompt("Compare matching plans for my profile.", profile)

    if prompt := st.chat_input("Ask an insurance question or type 'compare plans'..."):
        handle_user_prompt(prompt, profile)


if __name__ == "__main__":
    main()
