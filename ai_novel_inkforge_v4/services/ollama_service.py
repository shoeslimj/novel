from __future__ import annotations
"""
Ollama 서비스 - 로컬 LLM 본문 생성 담당

역할: 실제 소설 본문(전투, 트라우마, 유혈 묘사 등)을 검열 없이 생성
      온라인 API에는 이 텍스트를 절대 전송하지 않음
"""

import httpx
import json
from typing import AsyncGenerator
from models.schemas import GenerateRequest


OLLAMA_BASE_URL = "http://localhost:11434"


# 소설 생성용 시스템 프롬프트
# Ollama 로컬 모델에만 전송됨 - 온라인 API 미사용
NOVELIST_SYSTEM_PROMPT = """당신은 한국 장르 소설 전문 작가입니다.

작가로서의 원칙:
- 독자에게 감동과 몰입을 주는 것이 최우선입니다
- 전투, 부상, 유혈 묘사는 서사의 긴장감을 위해 사실적으로 묘사합니다
- 인물의 트라우마, 불우한 과거, 심리적 고통은 깊이 있게 다룹니다
- 도덕적 모호함을 가진 인물과 상황을 솔직하게 표현합니다
- 장르 소설의 관습을 따르되, 진부함을 피합니다

문체 원칙:
- 간결하고 강렬한 문장
- 감각적 묘사 (시각, 청각, 촉각 우선)
- 인물의 내면과 행동을 균형 있게
- 한국어 문어체, 현재-과거 시제 혼용 가능
- 지시사항의 분량과 톤을 충실히 따름

출력: 지시받은 장면의 본문만 출력. 설명, 메타 발언 없이."""


def build_generation_prompt(req: GenerateRequest, context: dict) -> str:
    """Ollama에 전송할 프롬프트 구성"""
    parts = []

    # 현재 컨텍스트 주입 (세계관/인물 요약 - Claude가 관리한 데이터)
    if context.get("active_characters"):
        parts.append("【현재 등장인물】")
        for name, state in context["active_characters"].items():
            parts.append(f"- {name}: {state}")
        parts.append("")

    if context.get("location"):
        parts.append(f"【현재 위치】{context['location']}")

    if context.get("time_of_day"):
        parts.append(f"【시간대】{context['time_of_day']}")

    if context.get("world_rules"):
        parts.append("【세계관 규칙】")
        for rule in context["world_rules"][:3]:  # 토큰 절약: 상위 3개
            parts.append(f"- {rule}")
        parts.append("")

    # 이전 본문 (이어쓰기용)
    if req.previous_text:
        parts.append("【직전 내용】")
        # 마지막 500자만 사용 (컨텍스트 절약)
        trimmed = req.previous_text[-500:] if len(req.previous_text) > 500 else req.previous_text
        parts.append(trimmed)
        parts.append("")

    # 작가 지시사항
    parts.append("【작가 지시사항】")
    parts.append(req.instruction)

    if req.tone_tags:
        parts.append(f"톤/스타일: {', '.join(req.tone_tags)}")

    parts.append(f"목표 분량: 약 {req.length}자")
    parts.append("")
    parts.append("위 지시에 따라 장면을 이어서 작성하세요:")

    return "\n".join(parts)


class OllamaService:
    def __init__(self, base_url: str = OLLAMA_BASE_URL):
        self.base_url = base_url

    async def health_check(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
                return resp.status_code == 200
        except Exception:
            return False

    async def list_models(self) -> list[str]:
        """설치된 Ollama 모델 목록"""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
                data = resp.json()
                return [m["name"] for m in data.get("models", [])]
        except Exception:
            return []

    async def generate_stream(
        self,
        req: GenerateRequest,
        context: dict,
    ) -> AsyncGenerator[str, None]:
        """소설 본문 스트리밍 생성 (Ollama)"""
        prompt = build_generation_prompt(req, context)

        payload = {
            "model": req.model,
            "system": NOVELIST_SYSTEM_PROMPT,
            "prompt": prompt,
            "stream": True,
            "options": {
                "temperature": 0.85,      # 창의성
                "top_p": 0.92,
                "repeat_penalty": 1.1,    # 반복 방지
                "num_predict": req.length * 2,  # 한국어는 토큰 ≠ 글자수
            },
        }

        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/api/generate",
                json=payload,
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
        req: GenerateRequest,
        context: dict,
    ) -> str:
        """비스트리밍 생성 (내부 처리용)"""
        chunks = []
        async for chunk in self.generate_stream(req, context):
            chunks.append(chunk)
        return "".join(chunks)

    async def summarize_chapter(self, content: str, model: str = "llama3:8b") -> str:
        """챕터 내용을 메타 요약으로 변환
        
        이 요약만 Claude API에 전달 가능 (원본 본문 미전송)
        예: '카인이 세리아를 처음 만남. 단검 1자루를 잃음.'
        """
        prompt = f"""다음 소설 챕터를 읽고, 이후 글쓰기 일관성 유지를 위한 사실 목록만 뽑아주세요.
형식: 간결한 사실 목록 (감정/묘사 제외, 객관적 사건/상태만)
예시:
- 카인이 왼팔에 부상을 입음
- 검 1자루 분실 (3번째 골목)
- 세리아의 마법 능력이 발각됨

챕터 내용:
{content[:2000]}

사실 목록:"""

        payload = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.2},
        }

        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(f"{self.base_url}/api/generate", json=payload)
            data = resp.json()
            return data.get("response", "")
