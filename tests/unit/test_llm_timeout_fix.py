"""TDD for LLM client timeout and max_tokens fixes."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

from ai_tutor.app.config import Settings
from ai_tutor.app.llm.client import LLMClient


def test_llm_complete_passes_timeout_and_max_tokens() -> None:
    """complete() must pass timeout and max_tokens to OpenAI."""
    settings = Settings(openai_api_key="test-key", openai_model="gpt-4o")
    client = LLMClient(settings)

    # Mock the internal openai client
    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message.content = "Answer"

    mock_create = AsyncMock(return_value=mock_response)
    client._client = MagicMock()
    client._client.chat.completions.create = mock_create

    asyncio.run(client.complete("sys", "prompt"))

    call_kwargs = mock_create.call_args.kwargs
    assert "timeout" in call_kwargs, "timeout not passed to OpenAI API"
    assert call_kwargs["timeout"] == 30.0
    assert "max_tokens" in call_kwargs, "max_tokens not passed to OpenAI API"
    assert call_kwargs["max_tokens"] == 2048


def test_llm_answer_stream_passes_timeout_and_max_tokens() -> None:
    """answer_stream() must pass timeout and max_tokens."""
    settings = Settings(openai_api_key="test-key", openai_model="gpt-4o")
    client = LLMClient(settings)

    mock_stream = AsyncMock()
    mock_create = AsyncMock(return_value=mock_stream)
    client._client = MagicMock()
    client._client.chat.completions.create = mock_create

    async def _run() -> None:
        async for _ in client.answer_stream("sys", "prompt"):
            pass

    asyncio.run(_run())

    call_kwargs = mock_create.call_args.kwargs
    assert "timeout" in call_kwargs
    assert call_kwargs["timeout"] == 30.0
    assert "max_tokens" in call_kwargs
    assert call_kwargs["max_tokens"] == 2048
