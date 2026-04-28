"""
services/llm_helper.py

LLM 호출 헬퍼 - Ollama/Gemini/Claude 중 사용 가능한 것 자동 선택

Ollama 없어도 온라인 API로 모든 기능 작동하도록 보장
우선순위: Ollama(로컬) → 현재 설정된 provider → Gemini → Claude
"""
from __future__ import annotations
import os
import httpx
import json


OLLAMA_BASE = "http://localhost:11434"


async def _ollama_available() -> bool:
    try:
        async with httpx.AsyncClient(timeout=2.0) as c:
            r = await c.get(f"{OLLAMA_BASE}/api/tags")
            return r.status_code == 200
    except Exception:
        return False


async def _ollama_generate(prompt: str, model: str = "llama3:8b", max_tokens: int = 200) -> str:
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.7, "num_predict": max_tokens},
    }
    async with httpx.AsyncClient(timeout=60.0) as c:
        r = await c.post(f"{OLLAMA_BASE}/api/generate", json=payload)
        return r.json().get("response", "").strip()


async def _gemini_generate(prompt: str, max_tokens: int = 200) -> str:
    api_key = os.getenv("GEMINI_API_KEY", "")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY 없음")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.7},
    }
    async with httpx.AsyncClient(timeout=30.0) as c:
        r = await c.post(url, json=payload, params={"key": api_key})
        data = r.json()
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()


async def _claude_generate(prompt: str, max_tokens: int = 200) -> str:
    import anthropic
    api_key = os.getenv("ANTHROPIC_API_KEY", "")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY 없음")
    client = anthropic.Anthropic(api_key=api_key)
    msg = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    )
    return msg.content[0].text.strip()


async def generate_text(
    prompt: str,
    max_tokens: int = 200,
    preferred_provider: str = "ollama",
    preferred_model: str = "llama3:8b",
) -> str:
    """
    사용 가능한 LLM으로 텍스트 생성
    Ollama 없어도 온라인 API로 자동 폴백

    우선순위:
      1) preferred_provider (현재 선택된 모델)
      2) Ollama (빠르고 무료)
      3) Gemini (무료 티어)
      4) Claude (유료지만 품질 좋음)
      5) 폴백 텍스트 반환
    """
    errors = []

    # 1) 선택된 provider 먼저 시도
    if preferred_provider == "ollama":
        try:
            if await _ollama_available():
                return await _ollama_generate(prompt, preferred_model, max_tokens)
        except Exception as e:
            errors.append(f"ollama: {e}")

    elif preferred_provider == "gemini":
        try:
            return await _gemini_generate(prompt, max_tokens)
        except Exception as e:
            errors.append(f"gemini: {e}")

    elif preferred_provider == "claude":
        try:
            return await _claude_generate(prompt, max_tokens)
        except Exception as e:
            errors.append(f"claude: {e}")

    # 2) Ollama 폴백
    if preferred_provider != "ollama":
        try:
            if await _ollama_available():
                return await _ollama_generate(prompt, "llama3:8b", max_tokens)
        except Exception as e:
            errors.append(f"ollama_fallback: {e}")

    # 3) Gemini 폴백
    if preferred_provider != "gemini":
        try:
            return await _gemini_generate(prompt, max_tokens)
        except Exception as e:
            errors.append(f"gemini_fallback: {e}")

    # 4) Claude 폴백
    if preferred_provider != "claude":
        try:
            return await _claude_generate(prompt, max_tokens)
        except Exception as e:
            errors.append(f"claude_fallback: {e}")

    # 5) 모두 실패 시 빈 문자열 (기능 스킵)
    print(f"[llm_helper] 모든 provider 실패: {errors}")
    return ""
