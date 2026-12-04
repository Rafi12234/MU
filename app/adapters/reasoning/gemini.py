"""Official google-genai transport; no automatic execution or embedded credentials."""
from __future__ import annotations

import os

from google import genai
from google.genai import types

from app.adapters.reasoning.bounded import ModelReply


class GeminiTransport:
    def __init__(self, key: str | None = None, model: str | None = None) -> None:
        key = key or os.getenv("GEMINI_API_KEY")
        self.model: str = model or os.getenv("GEMINI_MODEL") or ""
        if not key or not self.model:
            raise ValueError("Configure GEMINI_API_KEY and GEMINI_MODEL privately")
        self.client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=20000))

    async def generate(self, prompt: str, max_tokens: int) -> ModelReply:
        response = await self.client.aio.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json", max_output_tokens=max_tokens,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            ),
        )
        usage = response.usage_metadata
        return ModelReply(
            response.text or "", usage.total_token_count or 0 if usage else 0, self.model,
        )

    async def close(self) -> None:
        await self.client.aio.aclose()
