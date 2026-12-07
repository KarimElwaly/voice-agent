"""Pydantic schemas for backend REST APIs and real-time call events."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class TokenRequest(BaseModel):
    caller_name: str = Field(default="web-tester", max_length=64)
    language_hint: str | None = Field(default=None, max_length=16)


class TokenResponse(BaseModel):
    token: str
    url: str
    room_name: str
    identity: str
    call_id: str


class CallEventIngest(BaseModel):
    call_id: str
    room_name: str = ""
    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    persist: bool = True


class SuggestionOut(BaseModel):
    suggestion_code: str
    call_id: str
    language: str
    category: str
    summary: str
    details: str
    priority: str
    webhook_status: str
    created_at: str


class HandoffOut(BaseModel):
    handoff_code: str
    call_id: str
    mode: str
    target_extension: str
    reason: str
    summary: str
    steps_tried: list[dict[str, Any]]
    status: str
    created_at: str
