"""
services/providers/registry.py

제공자 레지스트리 - 모든 AI 제공자를 중앙 관리

사용법:
    registry = ProviderRegistry()
    provider = registry.get("gemini")
    async for chunk in provider.generate_stream(...):
        print(chunk)
"""
from __future__ import annotations
from typing import Optional
from services.providers.base import BaseProvider, ModelInfo
from services.providers.ollama import OllamaProvider
from services.providers.gemini import GeminiProvider
from services.providers.claude_gen import ClaudeGenerationProvider


# 나중에 OpenAI 등 추가 시 여기에만 등록하면 됨
_PROVIDERS: dict[str, BaseProvider] = {
    "ollama":  OllamaProvider(),
    "gemini":  GeminiProvider(),
    "claude":  ClaudeGenerationProvider(),
}


class ProviderRegistry:

    def get(self, provider_name: str) -> Optional[BaseProvider]:
        return _PROVIDERS.get(provider_name)

    def all_models(self) -> list[dict]:
        """
        모든 제공자의 모델 목록을 UI 표시용으로 반환
        각 모델에 설명/강점/비용/검열 수준 포함
        """
        result = []
        for name, provider in _PROVIDERS.items():
            for model in provider.list_models():
                result.append({
                    "provider": model.provider,
                    "model_id": model.model_id,
                    "display_name": model.display_name,
                    "description": model.description,
                    "strengths": model.strengths,
                    "censorship": model.censorship,
                    "speed": model.speed,
                    "cost": model.cost,
                    "available": model.available,
                    "free_tier": model.free_tier,
                })
        return result

    async def health_check_all(self) -> dict[str, bool]:
        """모든 제공자 연결 상태 한 번에 확인"""
        results = {}
        for name, provider in _PROVIDERS.items():
            results[name] = await provider.health_check()
        return results

    def get_default(self) -> tuple[str, str]:
        """
        기본 제공자/모델 반환
        Ollama 연결 안 되면 Gemini로 자동 폴백
        """
        return "ollama", "llama3:8b"
