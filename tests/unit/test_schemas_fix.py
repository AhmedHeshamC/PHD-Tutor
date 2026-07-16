"""Regression tests for request-contract validation (GPT-5.6 review Finding 2)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from ai_tutor.app.schemas import (
    AskRequest,
    NoteCreate,
    NoteUpdate,
    TopicCreate,
)


def test_topic_create_requires_only_name() -> None:
    # No id/created_at/updated_at required; they are server-generated.
    t = TopicCreate(name="Causal Inference", description="methods")
    assert t.name == "Causal Inference"
    assert t.description == "methods"


def test_topic_create_rejects_empty_name() -> None:
    with pytest.raises(ValidationError):
        TopicCreate(name="")


def test_topic_create_name_length_bound() -> None:
    with pytest.raises(ValidationError):
        TopicCreate(name="x" * 201)


def test_ask_request_bounds() -> None:
    # question required and bounded
    with pytest.raises(ValidationError):
        AskRequest(question="")
    with pytest.raises(ValidationError):
        AskRequest(question="q" * 4001)
    # max_sources bounded 1..20
    with pytest.raises(ValidationError):
        AskRequest(question="q", max_sources=0)
    with pytest.raises(ValidationError):
        AskRequest(question="q", max_sources=21)
    ok = AskRequest(question="q", max_sources=8)
    assert ok.max_sources == 8


def test_note_create_bounds() -> None:
    with pytest.raises(ValidationError):
        NoteCreate(title="", body="b")
    with pytest.raises(ValidationError):
        NoteCreate(title="t", body="b", tags=["x"] * 51)
    with pytest.raises(ValidationError):
        NoteCreate(title="t" * 201, body="b")
    ok = NoteCreate(title="t", body="b" * 5000, tags=["x", "y"])
    assert ok.tags == ["x", "y"]


def test_note_update_bounds() -> None:
    with pytest.raises(ValidationError):
        NoteUpdate(tags=["x"] * 51)
    with pytest.raises(ValidationError):
        NoteUpdate(title="t" * 201)
