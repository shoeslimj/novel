"""
services/providers/ollama.py

Ollama 로컬 LLM 제공자
"""
from __future__ import annotations
import httpx
import json
from typing import AsyncGenerator
from services.providers.base import BaseProvider, ModelInfo


OLLAMA_BASE = "http://localhost:11434"


class OllamaProvider(BaseProvider):

    async def health_check(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(f"{OLLAMA_BASE}/api/tags")
                return resp.status_code == 200
        except Exception:
            return False

    async def generate_stream(
        self,
        system_prompt: str,
        user_prompt: str,
        model_id: str = "llama3:8b",
        max_tokens: int = 2000,
        temperature: float = 0.85,
    ) -> AsyncGenerator[str, None]:
        payload = {
            "model": model_id,
            "system": system_prompt,
            "prompt": user_prompt,
            "stream": True,
            "options": {
                "temperature": temperature,
                "top_p": 0.92,
                "repeat_penalty": 1.1,
                "num_predict": max_tokens * 2,  # 한국어 토큰 보정
            },
        }
        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream(
                "POST", f"{OLLAMA_BASE}/api/generate", json=payload
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                        token = data.get("response", "")
                        if token:
                            yield token
                        if data.get("done"):
                            break
                    except json.JSONDecodeError:
                        continue

    async def generate_once(
        self,
        system_prompt: str,
        user_prompt: str,
        model_id: str = "llama3:8b",
        max_tokens: int = 2000,
        temperature: float = 0.85,
    ) -> str:
        chunks = []
        async for chunk in self.generate_stream(
            system_prompt, user_prompt, model_id, max_tokens, temperature
        ):
            chunks.append(chunk)
        return "".join(chunks)

    async def fetch_installed_models(self) -> list[str]:
        """현재 설치된 Ollama 모델 목록 조회"""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{OLLAMA_BASE}/api/tags")
                data = resp.json()
                return [m["name"] for m in data.get("models", [])]
        except Exception:
            return []

    def list_models(self) -> list[ModelInfo]:
        """기본 추천 모델 목록 (실제 설치 여부와 별개)"""
        return [
            ModelInfo(
                provider="ollama",
                model_id="llama3:8b",
                display_name="Llama 3 8B",
                description="Meta의 범용 모델. 한국어 지원, 가장 많이 쓰임",
                strengths=["검열 없음", "무료", "범용"],
                censorship="없음",
                speed="보통",
                cost="무료",
                free_tier=True,
            ),
            ModelInfo(
                provider="ollama",
                model_id="mistral:7b",
                display_name="Mistral 7B",
                description="유럽산 모델. 영어 강함, 한국어 보통",
                strengths=["검열 없음", "무료", "영어 품질"],
                censorship="없음",
                speed="빠름",
                cost="무료",
                free_tier=True,
            ),
            ModelInfo(
                provider="ollama",
                model_id="qwen2.5:7b",
                display_name="Qwen 2.5 7B",
                description="중국 Alibaba 모델. 한국어/아시아권 언어 상대적으로 강함",
                strengths=["검열 없음", "무료", "한국어 준수"],
                censorship="없음",
                speed="보통",
                cost="무료",
                free_tier=True,
            ),
        ]
