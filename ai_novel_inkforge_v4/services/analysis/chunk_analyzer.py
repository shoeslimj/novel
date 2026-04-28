"""
services/analysis/chunk_analyzer.py

청크별 Ollama 분석

각 청크에서 추출하는 것:
  - 등장 인물 + 상태 변화
  - 세계관 요소 (장소/규칙/사건)
  - 문체 샘플 (대표 문장)
  - 주요 사건 요약

로컬 Ollama만 사용 - 원문이 외부로 나가지 않음
"""

from __future__ import annotations
import httpx
import json


OLLAMA_BASE = "http://localhost:11434"


# ────────────────────────────────────────────────────────────
#  청크 분석 프롬프트들
# ────────────────────────────────────────────────────────────

def _build_character_prompt(chunk_text: str) -> str:
    return f"""다음 소설 본문에서 등장인물 정보를 추출하세요.

본문:
{chunk_text}

JSON만 출력 (마크다운 없이):
{{
  "characters": [
    {{
      "name": "이름 (역할명도 포함, 예: '술집 주인')",
      "role_hint": "직업/역할",
      "traits": ["성격 특징들"],
      "state_changes": ["이 구간에서 변한 상태 (부상, 이동, 감정 등)"],
      "relationships": {{"상대방 이름": "관계 설명"}},
      "notable_items": ["언급된 소지품/능력"]
    }}
  ],
  "new_characters": ["이 청크에서 처음 등장하는 인물 이름들"]
}}"""


def _build_world_prompt(chunk_text: str) -> str:
    return f"""다음 소설 본문에서 세계관 요소를 추출하세요.

본문:
{chunk_text}

JSON만 출력:
{{
  "locations": [
    {{"name": "장소명", "description": "특징 1~2줄"}}
  ],
  "rules_or_systems": [
    {{"title": "규칙/시스템명", "description": "내용"}}
  ],
  "events": [
    {{"summary": "사건 요약 1줄", "significance": "중요도: high/medium/low"}}
  ],
  "foreshadowing": ["복선이나 미해결 요소들"]
}}"""


def _build_style_prompt(chunk_text: str) -> str:
    return f"""다음 소설 본문의 문체를 분석하세요.

본문:
{chunk_text}

JSON만 출력:
{{
  "avg_sentence_length": "짧음/보통/긺",
  "emotion_style": "직접서술/행동으로표현/혼합",
  "sensory_focus": ["주로 사용하는 감각: 시각/청각/촉각/후각/미각"],
  "dialogue_ratio": "대화 비율: 낮음/보통/높음",
  "dialogue_characteristics": "대화체 특징 1~2줄",
  "tension_technique": "긴장감 조성 방법 1~2줄",
  "representative_sentences": [
    "이 작가의 문체를 잘 보여주는 문장 1 (원문 그대로, 50자 이내)",
    "이 작가의 문체를 잘 보여주는 문장 2 (원문 그대로, 50자 이내)",
    "이 작가의 문체를 잘 보여주는 문장 3 (원문 그대로, 50자 이내)"
  ],
  "unique_patterns": ["이 작가만의 특이한 문체 습관들"]
}}"""


# ────────────────────────────────────────────────────────────
#  단일 청크 분석
# ────────────────────────────────────────────────────────────

async def analyze_chunk(
    chunk: dict,
    model: str = "llama3:8b",
    analyze_style: bool = True,
) -> dict:
    """
    청크 하나를 분석해서 인물/세계관/문체 정보 추출

    analyze_style: 문체 분석은 전체 청크 중 일부만 해도 충분해서
                   매 청크마다 할지 선택 가능
    """
    text = chunk["text"]
    result = {
        "chunk_index": chunk["index"],
        "char_start": chunk["char_start"],
        "char_end": chunk["char_end"],
        "characters": [],
        "world": {},
        "style": {},
        "error": None,
    }

    async with httpx.AsyncClient(timeout=90.0) as client:

        # 1) 인물 분석
        try:
            resp = await client.post(
                f"{OLLAMA_BASE}/api/generate",
                json={
                    "model": model,
                    "prompt": _build_character_prompt(text),
                    "stream": False,
                    "options": {"temperature": 0.1, "num_predict": 600},
                },
            )
            raw = resp.json().get("response", "{}").strip()
            raw = _strip_markdown(raw)
            result["characters"] = json.loads(raw).get("characters", [])
        except Exception as e:
            result["error"] = f"인물 분석 실패: {e}"

        # 2) 세계관 분석
        try:
            resp = await client.post(
                f"{OLLAMA_BASE}/api/generate",
                json={
                    "model": model,
                    "prompt": _build_world_prompt(text),
                    "stream": False,
                    "options": {"temperature": 0.1, "num_predict": 500},
                },
            )
            raw = resp.json().get("response", "{}").strip()
            result["world"] = json.loads(_strip_markdown(raw))
        except Exception as e:
            result["error"] = (result["error"] or "") + f" / 세계관 분석 실패: {e}"

        # 3) 문체 분석 (선택적)
        if analyze_style:
            try:
                resp = await client.post(
                    f"{OLLAMA_BASE}/api/generate",
                    json={
                        "model": model,
                        "prompt": _build_style_prompt(text),
                        "stream": False,
                        "options": {"temperature": 0.2, "num_predict": 500},
                    },
                )
                raw = resp.json().get("response", "{}").strip()
                result["style"] = json.loads(_strip_markdown(raw))
            except Exception as e:
                result["error"] = (result["error"] or "") + f" / 문체 분석 실패: {e}"

    return result


def _strip_markdown(text: str) -> str:
    """JSON 앞뒤 마크다운 코드블록 제거"""
    text = text.strip()
    if text.startswith("```"):
        parts = text.split("```")
        # ```json ... ``` 구조에서 중간 부분 추출
        for part in parts:
            part = part.strip()
            if part.startswith("json"):
                part = part[4:].strip()
            if part.startswith("{") or part.startswith("["):
                return part
    return text


# ────────────────────────────────────────────────────────────
#  문체 분석 빈도 결정
# ────────────────────────────────────────────────────────────

def should_analyze_style(chunk_index: int, total_chunks: int) -> bool:
    """
    문체 분석을 할 청크 결정

    전략: 앞부분 집중 + 중간/후반 샘플링
    - 처음 5개 청크: 항상 분석 (작가 문체 초반에 확립됨)
    - 이후: 5개마다 1개 샘플링
    """
    if chunk_index < 5:
        return True
    return chunk_index % 5 == 0
