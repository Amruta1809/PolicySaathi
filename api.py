"""HTTP API for the React PolicySaathi client."""
from __future__ import annotations

import os
from typing import Any, Literal

import pandas as pd
import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import app as insurance
from ai_chat import AIChatError, answer_insurance_chat


class Profile(BaseModel):
    age: int = Field(ge=18, le=100)
    city: str = Field(min_length=1, max_length=100)
    cover: Literal[500000, 750000, 800000, 1000000]
    family: Literal["Individual", "Family floater"]
    illness: str = Field(default="", max_length=500)


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    profile: Profile
    history: list[ChatTurn] = Field(default_factory=list)


api = FastAPI(title="PolicySaathi API", version="1.0.0")
api.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return None if isinstance(value, float) and pd.isna(value) else value
    if hasattr(value, "item"):
        return _json_safe(value.item())
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return str(value)


def _database_unavailable(error: Exception) -> HTTPException:
    return HTTPException(
        status_code=503,
        detail=f"Could not load plan data from PostgreSQL: {error}",
    )


@api.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@api.post("/api/compare")
def compare(profile: Profile) -> dict[str, Any]:
    try:
        result = insurance.run_comparison(profile.model_dump())
    except (RuntimeError, psycopg.Error) as error:
        raise _database_unavailable(error) from error

    table = result.get("table")
    comparison = table.to_dict(orient="records") if table is not None else []
    return _json_safe(
        {
            "message": result["content"],
            "ai_summary": result.get("ai_summary", ""),
            "plans": result.get("plans", []),
            "comparison": comparison,
        }
    )


@api.post("/api/chat")
def chat(request: ChatRequest) -> dict[str, str]:
    profile = request.profile.model_dump()
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Enter an insurance question.")

    try:
        if insurance.is_zero_room_rent_intent(question):
            answer = insurance.answer_zero_room_rent(profile)
        elif insurance.is_comparison_intent(question):
            result = insurance.run_comparison(profile)
            answer = result["content"]
            if result.get("ai_summary"):
                answer = f"{answer}\n\n{result['ai_summary']}"
        elif beginner_answer := insurance.beginner_term_answer(question):
            answer = beginner_answer
        else:
            answer = answer_insurance_chat(
                question=question,
                plans=insurance.all_visible_plans(profile),
                profile=profile,
                api_key=os.getenv("OPENROUTER_API_KEY", ""),
                model=os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini"),
                history=[turn.model_dump() for turn in request.history[-6:]],
            )
    except (RuntimeError, psycopg.Error) as error:
        raise _database_unavailable(error) from error
    except (AIChatError, ValueError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"answer": answer}
