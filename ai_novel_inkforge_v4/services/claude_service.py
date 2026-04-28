from __future__ import annotations
"""
Claude API 서비스 - 설정/세계관/일관성 관리 전담

⚠ 핵심 원칙:
  - 실제 소설 본문(전투/트라우마 묘사 등)은 절대 전송하지 않음
  - 오직 메타 정보만 전송: 인물 상태, 사건 요약, 세계관 규칙 등
  - 검열 문제를 구조적으로 우회하는 설계
"""

import anthropic
import json
import os
from models.schemas import (
    ConsistencyCheckRequest,
    ConsistencyCheckResponse,
    ConsistencyIssue,
    CharacterCreate,
    WorldEntryCreate,
)


CLAUDE_MODEL = "claude-sonnet-4-20250514"

# Claude에게 보내는 시스템 프롬프트
# 설정 관리자 역할만 부여 - 창작 역할 없음
STORY_MANAGER_SYSTEM = """당신은 소설 프로젝트의 설정 관리 AI입니다.

담당 업무:
1. 인물 프로필 생성 및 보완
2. 세계관 항목 정리 및 분류
3. 챕터 간 사실 일관성 검사 (소지품, 부상, 위치, 관계 변화 등)
4. 플롯 구조 분석 및 제안

중요: 소설 본문 텍스트는 받지 않습니다. 
오직 사건 요약, 인물 상태, 세계관 규칙 등 메타 정보만 처리합니다.
응답은 항상 지정된 JSON 형식으로 반환하세요."""


class ClaudeService:
    def __init__(self):
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if api_key:
            self.client = anthropic.Anthropic(api_key=api_key)
        else:
            self.client = None

    def health_check(self) -> bool:
        return self.client is not None

    # ────────────────────────────────────────
    #  일관성 검사
    # ────────────────────────────────────────

    def check_consistency(
        self,
        req: ConsistencyCheckRequest,
        story_history: list[dict],  # 이전 챕터들의 메타 요약
    ) -> ConsistencyCheckResponse:
        """
        챕터 간 일관성 검사
        
        전송 데이터: 사건 요약, 인물 상태 (본문 텍스트 아님)
        """
        if not self.client:
            return ConsistencyCheckResponse(
                issues=[], ok=True, summary="Claude API 미연결 - 검사 건너뜀"
            )

        # 이전 챕터 히스토리 구성 (메타만)
        history_text = "\n".join([
            f"[{h['chapter_id']}] {h.get('summary', '')}\n"
            f"  - 인물 상태: {json.dumps(h.get('character_states', {}), ensure_ascii=False)}"
            for h in story_history[-10:]  # 최근 10챕터
        ])

        prompt = f"""소설 프로젝트 일관성 검사를 수행하세요.

## 이전 챕터 히스토리 (메타 요약)
{history_text}

## 현재 챕터: {req.chapter_id}
발생 사건:
{chr(10).join(f'- {e}' for e in req.events)}

인물 현재 상태:
{json.dumps(req.character_states, ensure_ascii=False, indent=2)}

위치: {req.location or '미지정'}
시간대: {req.time_of_day or '미지정'}

## 지시
이전 챕터 히스토리와 비교하여 불일치 사항을 찾아 JSON으로 반환하세요.

반환 형식:
{{
  "issues": [
    {{
      "severity": "warning" | "error",
      "character": "인물명 또는 null",
      "description": "불일치 내용",
      "suggestion": "수정 제안",
      "related_chapters": ["ch01", "ch03"]
    }}
  ],
  "ok": true | false,
  "summary": "전체 검사 요약 한 줄"
}}

불일치 없으면 issues는 빈 배열, ok는 true."""

        message = self.client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=1000,
            system=STORY_MANAGER_SYSTEM,
            messages=[{"role": "user", "content": prompt}],
        )

        raw = message.content[0].text
        # JSON 파싱
        try:
            # 마크다운 코드블록 제거
            clean = raw.strip()
            if clean.startswith("```"):
                clean = clean.split("```")[1]
                if clean.startswith("json"):
                    clean = clean[4:]
            data = json.loads(clean.strip())
            issues = [ConsistencyIssue(**i) for i in data.get("issues", [])]
            return ConsistencyCheckResponse(
                issues=issues,
                ok=data.get("ok", True),
                summary=data.get("summary", ""),
            )
        except Exception as e:
            return ConsistencyCheckResponse(
                issues=[],
                ok=True,
                summary=f"파싱 오류: {e}",
            )

    # ────────────────────────────────────────
    #  인물 보완
    # ────────────────────────────────────────

    def enrich_character(self, char: CharacterCreate) -> dict:
        """인물 프로필을 분석하고 누락된 설정 제안"""
        if not self.client:
            return {}

        prompt = f"""다음 소설 인물 프로필을 분석하고 설정을 보완해주세요.

인물 정보:
{json.dumps(char.model_dump(), ensure_ascii=False, indent=2)}

다음을 JSON으로 반환:
{{
  "suggested_traits": ["성격 특성 제안들"],
  "potential_conflicts": ["이 인물이 만들어낼 갈등 가능성"],
  "character_arc": "예상 성장 호",
  "missing_fields": ["채워지지 않은 중요 설정들"],
  "relationship_dynamics": "관계 역학 분석"
}}"""

        message = self.client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=800,
            system=STORY_MANAGER_SYSTEM,
            messages=[{"role": "user", "content": prompt}],
        )

        try:
            raw = message.content[0].text.strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            return json.loads(raw.strip())
        except Exception:
            return {}

    # ────────────────────────────────────────
    #  세계관 항목 분석
    # ────────────────────────────────────────

    def analyze_world_entry(self, entry: WorldEntryCreate, existing_entries: list[dict]) -> dict:
        """세계관 항목 추가 시 기존 항목과의 충돌/연관 분석"""
        if not self.client:
            return {}

        existing_titles = [e.get("title", "") for e in existing_entries[-20:]]

        prompt = f"""새 세계관 항목을 기존 설정과 비교 분석하세요.

새 항목:
- 제목: {entry.title}
- 유형: {entry.entry_type}
- 내용: {entry.description}

기존 항목 목록: {', '.join(existing_titles)}

JSON 반환:
{{
  "conflicts": ["기존 설정과 충돌 가능성"],
  "related_entries": ["연관된 기존 항목 제목들"],
  "implications": ["이 설정이 스토리에 미칠 영향"],
  "suggested_tags": ["추천 태그들"]
}}"""

        message = self.client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=600,
            system=STORY_MANAGER_SYSTEM,
            messages=[{"role": "user", "content": prompt}],
        )

        try:
            raw = message.content[0].text.strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            return json.loads(raw.strip())
        except Exception:
            return {}

    # ────────────────────────────────────────
    #  플롯 구조 분석
    # ────────────────────────────────────────

    def analyze_plot_structure(self, chapters_meta: list[dict]) -> dict:
        """전체 챕터 메타 요약을 바탕으로 플롯 분석"""
        if not self.client:
            return {}

        chapters_text = "\n".join([
            f"[{c['chapter_id']}] {c.get('title', '')}: {c.get('summary', '')}"
            for c in chapters_meta
        ])

        prompt = f"""다음 소설 챕터 목록을 분석하여 플롯 구조를 평가하세요.

챕터 요약:
{chapters_text}

JSON 반환:
{{
  "pacing": "페이싱 평가 (빠름/느림/적절)",
  "tension_curve": "긴장감 곡선 묘사",
  "unresolved_threads": ["미해결 복선/실마리들"],
  "suggested_next_events": ["다음에 일어날 법한 사건 제안 3개"],
  "structural_issues": ["구조적 문제점"]
}}"""

        message = self.client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=800,
            system=STORY_MANAGER_SYSTEM,
            messages=[{"role": "user", "content": prompt}],
        )

        try:
            raw = message.content[0].text.strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            return json.loads(raw.strip())
        except Exception:
            return {}
