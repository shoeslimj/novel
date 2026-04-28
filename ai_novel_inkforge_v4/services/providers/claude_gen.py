"""
services/providers/claude_gen.py

Claude API - 소설 본문 생성 전용
(claude_service.py 의 설정 관리와 완전히 분리)
"""
from __future__ import annotations
import os
import anthropic
from typing import AsyncGenerator
from services.providers.base import BaseProvider, ModelInfo


class ClaudeGenerationProvider(BaseProvider):

    def __init__(self):
        api_key = os.getenv("ANTHROPIC_API_KEY", "")
        self.client = anthropic.Anthropic(api_key=api_key) if api_key else None

    async def health_check(self) -> bool:
        return self.client is not None

    async def generate_stream(
        self,
        system_prompt: str,
        user_prompt: str,
        model_id: str = "claude-haiku-4-5-20251001",
        max_tokens: int = 2000,
        temperature: float = 0.85,
    ) -> AsyncGenerator[str, None]:
        if not self.client:
            yield "[오류] ANTHROPIC_API_KEY 환경변수가 설정되지 않았습니다."
            return

        with self.client.messages.stream(
            model=model_id,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        ) as stream:
            for text in stream.text_stream:
                yield text

    async def generate_once(
        self,
        system_prompt: str,
        user_prompt: str,
        model_id: str = "claude-haiku-4-5-20251001",
        max_tokens: int = 2000,
        temperature: float = 0.85,
    ) -> str:
        chunks = []
        async for chunk in self.generate_stream(
            system_prompt, user_prompt, model_id, max_tokens, temperature
        ):
            chunks.append(chunk)
        return "".join(chunks)

    def list_models(self) -> list[ModelInfo]:
        available = self.client is not None
        return [
            ModelInfo(
                provider="claude",
                model_id="claude-haiku-4-5-20251001",
                display_name="Claude Haiku (빠름)",
                description="가장 빠르고 저렴한 Claude. 소설 생성 백업으로 적합",
                strengths=["빠름", "저렴", "한국어 우수"],
                censorship="중간",
                speed="빠름",
                cost="저렴",
                available=available,
                free_tier=False,
            ),
            ModelInfo(
                provider="claude",
                model_id="claude-sonnet-4-20250514",
                display_name="Claude Sonnet (균형)",
                description="품질과 속도의 균형. 한국어 감성 표현이 가장 뛰어남",
                strengths=["한국어 최고", "감정 묘사", "문체 품질"],
                censorship="중간",
                speed="보통",
                cost="보통",
                available=available,
                free_tier=False,
            ),
        ]
