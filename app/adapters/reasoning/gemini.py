"""Real Gemini transport with private credential failover and bounded retries."""
from __future__ import annotations

import os

from google import genai
from google.genai import errors, types

from app.adapters.reasoning.bounded import ModelReply


def configured_keys(key: str | None = None) -> tuple[str, ...]:
    raw = key if key is not None else (
        os.getenv("GEMINI_API_KEYS") or os.getenv("GEMINI_API_KEY") or ""
    )
    return tuple(dict.fromkeys(part.strip() for part in raw.split(",") if part.strip()))[:10]


class GeminiTransport:
    def __init__(self, key: str | None = None, model: str | None = None) -> None:
        keys = configured_keys(key)
        self.model = model or os.getenv("GEMINI_MODEL") or ""
        if not keys or not self.model:
            raise ValueError("Configure Gemini credentials and GEMINI_MODEL privately")
        self.clients = [
            genai.Client(api_key=k, http_options=types.HttpOptions(timeout=12000))
            for k in keys
        ]
        self.index = 0

    async def generate(self, prompt: str, max_tokens: int) -> ModelReply:
        while self.index < len(self.clients):
            try:
                response = await self.clients[self.index].aio.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json", max_output_tokens=max_tokens,
                        automatic_function_calling=types.AutomaticFunctionCallingConfig(
                            disable=True,
                        ),
                    ),
                )
            except errors.APIError as exc:
                # A quota belongs to the project, not the credential. Do not bypass 429.
                # Only try an authorized backup credential after authentication failure.
                if exc.code in (401, 403):
                    self.index += 1
                    continue
                raise RuntimeError(f"Gemini request unavailable (HTTP {exc.code})") from None
            usage = response.usage_metadata
            return ModelReply(
                response.text or "", usage.total_token_count or 0 if usage else 0, self.model,
            )
        raise RuntimeError("No authorized Gemini credential accepted")

    async def close(self) -> None:
        for client in self.clients:
            await client.aio.aclose()
