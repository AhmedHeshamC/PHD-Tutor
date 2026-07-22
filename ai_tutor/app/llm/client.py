"""OpenAI GPT-5.6 client wrapper (streaming + non-streaming)."""

from __future__ import annotations

from typing import TYPE_CHECKING, AsyncIterator, List, Optional

from ai_tutor.app.config import Settings

if TYPE_CHECKING:
    from openai import AsyncOpenAI
    from openai.types.chat import ChatCompletionMessageParam


class LLMClient:
    """Thin async wrapper around the OpenAI chat completions API."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self._settings = settings or Settings()
        self._client: Optional[AsyncOpenAI] = None  # lazily created

    @property
    def _openai(self) -> AsyncOpenAI:
        if self._client is None:
            from openai import AsyncOpenAI

            self._client = AsyncOpenAI(api_key=self._settings.openai_api_key)
        return self._client

    def _build_messages(
        self, system: str, prompt: str, context: Optional[str] = None
    ) -> List[ChatCompletionMessageParam]:
        user = prompt
        if context:
            user = f"{prompt}\n\n--- Context (topic notes) ---\n{context}"
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

    async def answer_stream(
        self, system: str, prompt: str, context: Optional[str] = None
    ) -> AsyncIterator[str]:
        """Yield answer tokens as they arrive (low-latency first token)."""
        messages = self._build_messages(system, prompt, context)
        stream = await self._openai.chat.completions.create(
            model=self._settings.openai_model,
            messages=messages,
            temperature=0.2,
            stream=True,
            timeout=30.0,
            max_tokens=2048,
        )
        async for chunk in stream:  # type: ignore[union-attr]
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta

    async def complete(
        self, system: str, prompt: str, context: Optional[str] = None, temperature: float = 0.2
    ) -> str:
        """Return the full completion (used for revision summaries)."""
        messages = self._build_messages(system, prompt, context)
        resp = await self._openai.chat.completions.create(
            model=self._settings.openai_model,
            messages=messages,
            temperature=temperature,
            stream=False,
            timeout=30.0,
            max_tokens=2048,
        )
        return resp.choices[0].message.content or ""  # type: ignore[union-attr]
