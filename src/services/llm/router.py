import logging
import time
from dataclasses import dataclass

from src.services.llm.anthropic_provider import AnthropicProvider
from src.services.llm.base import BaseLLMProvider, ChatMessage, ChatResponse
from src.services.llm.openai_provider import OpenAIProvider

logger = logging.getLogger(__name__)


@dataclass
class RouterExecutionResult:
    response: ChatResponse
    provider_used: str
    is_fallback: bool
    latency_seconds: float


class LLMRouter:
    def __init__(self) -> None:
        self.openai = OpenAIProvider()
        self.anthropic = AnthropicProvider()
        self.primary: BaseLLMProvider = self.openai
        self.fallback: BaseLLMProvider = self.anthropic

    def _resolve_providers(self, primary_provider: str = "openai") -> tuple[BaseLLMProvider, BaseLLMProvider]:
        if primary_provider == "anthropic":
            return self.anthropic, self.openai
        return self.openai, self.anthropic

    async def execute_with_telemetry(
        self,
        messages: list[ChatMessage],
        temperature: float = 0.2,
        primary_provider: str = "openai",
    ) -> RouterExecutionResult:
        primary, fallback = self._resolve_providers(primary_provider)
        start = time.perf_counter()
        try:
            resp = await primary.generate_response(messages, temperature=temperature)
            return RouterExecutionResult(
                response=resp,
                provider_used=primary.provider_name,
                is_fallback=False,
                latency_seconds=round(time.perf_counter() - start, 4),
            )
        except Exception as e:
            logger.error("Primary LLM (%s) failed: %s", primary.provider_name, str(e))
            logger.info("Flipping to fallback LLM (%s)...", fallback.provider_name)
            fallback_start = time.perf_counter()
            try:
                resp = await fallback.generate_response(messages, temperature=temperature)
                return RouterExecutionResult(
                    response=resp,
                    provider_used=fallback.provider_name,
                    is_fallback=True,
                    latency_seconds=round(time.perf_counter() - fallback_start, 4),
                )
            except Exception as fallback_e:
                logger.critical("ALL LLM PROVIDERS FAILED!")
                raise RuntimeError("Service temporarily unavailable") from fallback_e

    async def execute_with_fallback(
        self,
        messages: list[ChatMessage],
        temperature: float = 0.7,
        primary_provider: str = "openai",
    ) -> ChatResponse:
        result = await self.execute_with_telemetry(
            messages=messages,
            temperature=temperature,
            primary_provider=primary_provider,
        )
        return result.response


llm_router = LLMRouter()
