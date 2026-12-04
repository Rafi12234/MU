"""Explicit local smoke test; never print credentials or provider error payloads."""
import asyncio

from app.adapters.reasoning.gemini import GeminiTransport
from dotenv import load_dotenv


async def main() -> None:
    load_dotenv()
    transport = GeminiTransport()
    try:
        reply = await asyncio.wait_for(transport.generate(
            'Return exactly this JSON object: {"status":"ok"}', 256,
        ), timeout=25)
        print(f"Gemini response received: {reply.model}; usage={reply.tokens}")
        print("PASS" if reply.tokens > 0 and reply.text else "EMPTY RESPONSE")
        if not reply.text or reply.tokens <= 0:
            raise SystemExit(1)
    except Exception as exc:
        print(f"Gemini request failed: {type(exc).__name__}")
        raise SystemExit(1) from None
    finally:
        await transport.close()


if __name__ == "__main__":
    asyncio.run(main())
