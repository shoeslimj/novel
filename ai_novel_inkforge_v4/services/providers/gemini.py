"""
services/providers/gemini.py

Google Gemini API 제공자

무료 티어:
  - gemini-1.5-flash: 분당 15회, 일 1500회
  - gemini-2.0-flash: 분당 15회
"""
from __future__ import annotations
import httpx
import json
import os
from typing import AsyncGenerator
from services.providers.base import BaseProvider, ModelInfo


GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider(BaseProvider):

    def __init__(self):
        self.api_key = os.getenv("GEMINI_API_KEY", "")

    async def health_check(self) -> bool:
        if not self.api_key:
            return False
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(
                    f"{GEMINI_BASE}/models",
                    params={"key": self.api_key},
                )
                return resp.status_code == 200
        except Exception:
            return False

    async def fetch_available_models(self) -> list[dict]:
        """
        API로 실제 사용 가능한 모델 목록 조회
        브라우저로도 확인 가능:
        https://generativelanguage.googleapis.com/v1beta/models?key=YOUR_KEY
        """
        if not self.api_key:
            return []
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    f"{GEMINI_BASE}/models",
                    params={"key": self.api_key},
                )
                data = resp.json()
                models = []
                for m in data.get("models", []):
                    # generateContent 지원 모델만 필터
                    methods = m.get("supportedGenerationMethods", [])
                    if "generateContent" in methods:
                        models.append({
                            "model_id": m["name"].replace("models/", ""),
                            "display_name": m.get("displayName", ""),
                            "description": m.get("description", ""),
                            "input_token_limit": m.get("inputTokenLimit", 0),
                            "output_token_limit": m.get("outputTokenLimit", 0),
                        })
                return models
        except Exception:
            return []

    async def generate_stream(
        self,
        system_prompt: str,
        user_prompt: str,
        model_id: str = "gemini-2.0-flash",
        max_tokens: int = 2000,
        temperature: float = 0.85,
    ) -> AsyncGenerator[str, None]:
        if not self.api_key:
            yield "[오류] GEMINI_API_KEY 환경변수가 설정되지 않았습니다."
            return

        url = f"{GEMINI_BASE}/models/{model_id}:streamGenerateContent"
        payload = {
            "system_instruction": {
                "parts": [{"text": system_prompt}]
            },
            "contents": [
                {"role": "user", "parts": [{"text": user_prompt}]}
            ],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens * 2,
                "topP": 0.92,
            },
        }

        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream(
                "POST", url,
                json=payload,
                params={"key": self.api_key, "alt": "sse"},
            ) as response:
                if response.status_code != 200:
                    error_text = await response.aread()
                    yield f"[오류] Gemini API 응답 {response.status_code}: {error_text.decode()[:200]}"
                    return

                async for line in response.aiter_lines():
                    if not line or not line.startswith("data: "):
                        continue
                    raw = line[6:]  # "data: " 제거
                    if raw.strip() == "[DONE]":
                        break
                    try:
                        data = json.loads(raw)
                        candidates = data.get("candidates", [])
                        if candidates:
                            parts = candidates[0].get("content", {}).get("parts", [])
                            for part in parts:
                                text = part.get("text", "")
                                if text:
                                    yield text
                    except json.JSONDecodeError:
                        continue

    async def generate_once(
        self,
        system_prompt: str,
        user_prompt: str,
        model_id: str = "gemini-2.0-flash",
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
        available = bool(self.api_key)
        return [
            ModelInfo(
                provider="gemini",
                model_id="gemini-2.0-flash",
                display_name="Gemini 2.0 Flash",
                description="Google 최신 고속 모델. 무료 티어 제공. 소설 생성 백업용으로 추천",
                strengths=["무료 티어", "빠름", "최신 모델", "한국어 준수"],
                censorship="중간",
                speed="매우 빠름",
                cost="무료(한도 내)",
                available=available,
                free_tier=True,
            ),
            ModelInfo(
                provider="gemini",
                model_id="gemini-1.5-flash",
                display_name="Gemini 1.5 Flash",
                description="검증된 고속 모델. 일 1500회 무료",
                strengths=["무료 티어", "안정적", "높은 무료 한도"],
                censorship="중간",
                speed="매우 빠름",
                cost="무료(한도 내)",
                available=available,
                free_tier=True,
            ),
            ModelInfo(
                provider="gemini",
                model_id="gemini-1.5-flash-8b",
                display_name="Gemini 1.5 Flash 8B",
                description="초경량 모델. 간단한 보조 작업용",
                strengths=["무료 티어", "초고속", "저비용"],
                censorship="중간",
                speed="매우 빠름",
                cost="무료(한도 내)",
                available=available,
                free_tier=True,
            ),
            ModelInfo(
                provider="gemini",
                model_id="gemini-1.5-pro",
                display_name="Gemini 1.5 Pro",
                description="고품질 모델. 긴 문맥 처리 강함. 무료 한도 적음",
                strengths=["긴 컨텍스트", "고품질", "복잡한 지시 이해"],
                censorship="중간",
                speed="보통",
                cost="무료(분당 2회)",
                available=available,
                free_tier=True,
            ),
        ]
