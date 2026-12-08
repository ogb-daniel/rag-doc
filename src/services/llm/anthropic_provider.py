import logging
import os
import time
from typing import Any

from anthropic import AsyncAnthropic
from opentelemetry import trace

from src.core.config import settings
from src.core.metrics import (
    llm_failures_total,
    llm_request_duration,
    llm_requests_total,
    llm_tokens_used,
)
from src.services.llm.base import BaseLLMProvider, ChatMessage, ChatResponse

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)


class AnthropicProvider(BaseLLMProvider):
    def __init__(self) -> None:
        api_key = settings.ANTHROPIC_API_KEY or os.getenv("ANTHROPIC_API_KEY", "")
        self.client = AsyncAnthropic(api_key=api_key)
        self.default_model = "claude-3-haiku-20240307"

    @property
    def provider_name(self) -> str:
        return "anthropic"

    async def generate_response(
        self, messages: list[ChatMessage], model: str | None = None, temperature: float = 0.7
    ) -> ChatResponse:
        target_model = model or self.default_model

        system_prompt = ""
        anthropic_msgs: list[Any] = []

        for msg in messages:
            if msg.role == "system":
                system_prompt = msg.content
            else:
                anthropic_msgs.append({"role": msg.role, "content": msg.content})

        logger.info("Sending request to Anthropic (%s)", target_model)

        with tracer.start_as_current_span("anthropic.messages.create") as span:
            span.set_attribute("llm.provider", "anthropic")
            span.set_attribute("llm.model", target_model)
            span.set_attribute("llm.temperature", temperature)

            start_time = time.perf_counter()
            try:
                response = await self.client.messages.create(
                    model=target_model,
                    system=system_prompt,
                    messages=anthropic_msgs,
                    max_tokens=1024,
                    temperature=temperature,
                )
                duration = time.perf_counter() - start_time
                llm_requests_total.add(1, {"provider": "anthropic", "model": target_model})
                llm_request_duration.record(duration, {"provider": "anthropic"})

                in_tokens = response.usage.input_tokens if response.usage else 0
                out_tokens = response.usage.output_tokens if response.usage else 0
                llm_tokens_used.add(in_tokens, {"provider": "anthropic", "type": "input"})
                llm_tokens_used.add(out_tokens, {"provider": "anthropic", "type": "output"})
                span.set_attribute("llm.tokens.input", in_tokens)
                span.set_attribute("llm.tokens.output", out_tokens)

                first_block = response.content[0] if response.content else None
                content = getattr(first_block, "text", "") if first_block is not None else ""

                return ChatResponse(
                    content=content,
                    model_used=target_model,
                    input_tokens=in_tokens,
                    output_tokens=out_tokens,
                )
            except Exception as e:
                llm_failures_total.add(1, {"provider": "anthropic"})
                span.set_attribute("error", True)
                span.set_attribute("error.message", str(e))
                raise
