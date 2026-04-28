"""
chatbot/interface.py

챗봇 수정 인터페이스

작가의 자연어 명령 → 의도 분류 → 적절한 서비스로 라우팅

라우팅 규칙:
  인물/세계관/관계 수정    → Claude API (파일 수정)
  가이드라인 수정          → GuidelineStore 직접 수정 (Claude 도움 선택적)
  본문 스타일/재생성       → Ollama
  승격/강등 명령           → ExtraManager 직접 조작
"""

from __future__ import annotations
from enum import Enum
from dataclasses import dataclass
from typing import Optional
import json
import os
import anthropic


CLAUDE_MODEL = "claude-sonnet-4-20250514"


# ────────────────────────────────────────────────────────────
#  의도 분류
# ────────────────────────────────────────────────────────────

class CommandIntent(str, Enum):
    MODIFY_CHARACTER   = "modify_character"    # 인물 성격/설정 수정
    MODIFY_RELATION    = "modify_relation"     # 인물 관계 수정
    MODIFY_WORLD       = "modify_world"        # 세계관 설정 수정
    MODIFY_GUIDELINE   = "modify_guideline"    # 가이드라인(말투/성격 기본값) 수정
    PROMOTE_CHARACTER  = "promote_character"   # 엑스트라 승격
    REWRITE_SCENE      = "rewrite_scene"       # 장면 재생성 (Ollama)
    QUERY_INFO         = "query_info"          # 정보 조회
    UNKNOWN            = "unknown"


@dataclass
class ParsedCommand:
    intent: CommandIntent
    target_name: Optional[str]       # 대상 인물/항목 이름
    attribute: Optional[str]         # 수정할 속성 (예: "성격", "말투", "관계")
    direction: Optional[str]         # 수정 방향 (예: "더 거칠게", "부드럽게")
    raw_command: str                  # 원본 명령
    confidence: float = 1.0


# ── 키워드 기반 빠른 분류 (Claude API 호출 전 1차 필터) ──

_INTENT_KEYWORDS = {
    CommandIntent.PROMOTE_CHARACTER: [
        "승격", "주요 인물로", "조연으로 만들어", "중요하게",
        "grown으로", "키워줘", "비중을 높여",
    ],
    CommandIntent.MODIFY_RELATION: [
        "관계", "사이", "친하게", "적대적", "신뢰", "의심", "좋아하게", "싫어하게",
    ],
    CommandIntent.MODIFY_GUIDELINE: [
        "기본값", "가이드라인", "직업", "템플릿", "분위기",
        "세계관 전반", "모든 상인이", "모든 기사가",
    ],
    CommandIntent.REWRITE_SCENE: [
        "다시 써", "재생성", "이 장면", "이 부분", "바꿔 써", "고쳐 써",
    ],
    CommandIntent.MODIFY_WORLD: [
        "세계관", "마법", "계급", "법률", "규칙", "사회",
    ],
    CommandIntent.QUERY_INFO: [
        "알려줘", "뭐야", "어때", "설명해", "보여줘",
    ],
}


def classify_intent_fast(command: str) -> CommandIntent:
    """키워드 기반 빠른 분류 (API 호출 없음)"""
    for intent, keywords in _INTENT_KEYWORDS.items():
        for kw in keywords:
            if kw in command:
                return intent
    return CommandIntent.MODIFY_CHARACTER  # 기본값: 인물 수정으로 처리


# ────────────────────────────────────────────────────────────
#  챗봇 명령 처리기
# ────────────────────────────────────────────────────────────

class ChatbotInterface:
    """
    작가 ↔ AI 대화 수정 인터페이스

    처리 흐름:
    1) 빠른 키워드 분류
    2) Claude API로 정확한 의도 파싱 + 수정 계획 생성
    3) 계획에 따라 실제 파일/데이터 수정
    4) 수정 결과 + "이런 부분도 확인해야 해요" 형태로 반환
    """

    def __init__(self, project_dir, story_store, extra_manager, guideline_store):
        self.project_dir    = project_dir
        self.store          = story_store
        self.extras         = extra_manager
        self.guidelines     = guideline_store

        api_key = os.getenv("ANTHROPIC_API_KEY")
        self.claude = anthropic.Anthropic(api_key=api_key) if api_key else None

    async def handle(self, command: str) -> dict:
        """
        자연어 명령 처리 진입점

        Returns:
        {
            "success": bool,
            "intent": str,
            "changes": [...],       # 실제로 수정된 내용 목록
            "warnings": [...],      # 주의사항 (예: "3챕터에 이미 이런 묘사가 있어요")
            "message": str,         # 작가에게 보여줄 자연어 응답
        }
        """
        # 1) 빠른 분류
        fast_intent = classify_intent_fast(command)

        # 2) 승격/재생성은 Claude API 필요 없이 직접 처리
        if fast_intent == CommandIntent.PROMOTE_CHARACTER:
            return await self._handle_promote(command)
        if fast_intent == CommandIntent.REWRITE_SCENE:
            return {
                "success": True,
                "intent": "rewrite_scene",
                "changes": [],
                "warnings": [],
                "message": "장면 재생성은 편집기에서 '재생성' 버튼을 눌러주세요. "
                           "또는 지시사항 입력란에 원하는 방향을 적고 생성하시면 돼요.",
            }

        # 3) Claude API로 정밀 파싱 + 수정 계획
        if self.claude:
            return await self._handle_with_claude(command, fast_intent)
        else:
            # Claude 없으면 기본 처리
            return await self._handle_without_claude(command, fast_intent)

    async def _handle_with_claude(self, command: str, fast_intent: CommandIntent) -> dict:
        """Claude API를 통해 명령 파싱 및 수정 계획 생성"""

        # 현재 프로젝트 상태 요약 (메타만 - 본문 미포함)
        characters = self.store.get_characters()
        char_names = [f"{c['name']} ({c.get('role', '')})" for c in characters]
        extras = self.extras.get_all()
        extra_names = [f"{e['seed']['name']} [{e['layer']}]" for e in extras]
        world_entries = self.store.get_world_entries()
        world_titles = [e["title"] for e in world_entries]

        context = f"""현재 소설 프로젝트 상태:
주요 인물: {', '.join(char_names) or '없음'}
단역 인물: {', '.join(extra_names) or '없음'}
세계관 항목: {', '.join(world_titles[:10]) or '없음'}"""

        prompt = f"""소설 작가의 수정 명령을 분석하고 수정 계획을 JSON으로 반환하세요.

{context}

작가 명령: "{command}"

아래 JSON 형식으로만 반환하세요 (마크다운, 설명 없이):
{{
  "intent": "modify_character | modify_relation | modify_world | modify_guideline | query_info",
  "target_name": "수정 대상 인물/항목 이름 또는 null",
  "attribute": "수정할 속성 (예: 성격, 말투, 관계, 가치관) 또는 null",
  "direction": "수정 방향 (예: 더 거칠게, 부드럽게, 삭제) 또는 null",
  "changes": [
    {{
      "type": "character | extra | world | guideline | relation",
      "target": "대상 이름",
      "field": "수정할 필드",
      "new_value": "새 값 (추론 가능하면 실제 값, 아니면 null)",
      "description": "수정 내용 설명"
    }}
  ],
  "side_effects": ["이 수정으로 인해 확인해야 할 다른 부분들"],
  "response_message": "작가에게 보여줄 친근한 확인 메시지 (한국어)"
}}"""

        try:
            message = self.claude.messages.create(
                model=CLAUDE_MODEL,
                max_tokens=800,
                messages=[{"role": "user", "content": prompt}],
            )
            raw = message.content[0].text.strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            plan = json.loads(raw.strip())
        except Exception as e:
            return {
                "success": False,
                "intent": fast_intent.value,
                "changes": [],
                "warnings": [f"명령 분석 실패: {e}"],
                "message": "명령을 이해하지 못했어요. 좀 더 구체적으로 말씀해주세요.",
            }

        # 4) 계획 실행
        applied_changes = []
        warnings = plan.get("side_effects", [])

        for change in plan.get("changes", []):
            result = self._apply_change(change)
            if result:
                applied_changes.append(result)

        return {
            "success": True,
            "intent": plan.get("intent", fast_intent.value),
            "changes": applied_changes,
            "warnings": warnings,
            "message": plan.get("response_message", "수정했어요."),
            "plan": plan,  # 디버그/확인용
        }

    def _apply_change(self, change: dict) -> Optional[dict]:
        """
        파싱된 수정 계획을 실제 데이터에 적용

        new_value가 있으면 즉시 적용
        new_value가 null이면 "작가 확인 필요" 플래그만 세움
        """
        ctype  = change.get("type")
        target = change.get("target", "")
        field  = change.get("field", "")
        new_val = change.get("new_value")

        if new_val is None:
            # 값을 추론 못했으면 작가에게 되묻기
            return {
                "type": "needs_input",
                "target": target,
                "field": field,
                "description": change.get("description", ""),
            }

        try:
            if ctype == "character":
                chars = self.store.get_characters()
                for c in chars:
                    if c.get("name") == target:
                        c[field] = new_val
                        self.store.upsert_character(c)
                        return {"type": "character", "target": target, "field": field, "new_value": new_val}

            elif ctype == "extra":
                extra = self.extras.get_by_name(target)
                if extra:
                    if field == "values" and extra.get("sprout"):
                        extra["sprout"]["values"] = new_val
                    elif field == "speech_style" and extra.get("sprout"):
                        extra["sprout"]["speech_style"] = new_val
                    elif field == "first_impression":
                        extra["seed"]["first_impression"] = new_val
                    self.extras._data[self.extras._key(target)] = extra
                    self.extras._save()
                    return {"type": "extra", "target": target, "field": field, "new_value": new_val}

            elif ctype == "relation":
                # target = "A-B" 형태로 두 인물 이름
                self.extras.update_relationship(target, field, new_val)
                return {"type": "relation", "target": target, "field": field, "new_value": new_val}

            elif ctype == "guideline":
                gs = self.guidelines.load()
                if field == "description":
                    gs.world.description = new_val
                elif field in gs.occupation_templates:
                    gs.occupation_templates[field].update(new_val if isinstance(new_val, dict) else {})
                self.guidelines.save(gs)
                return {"type": "guideline", "field": field, "new_value": new_val}

        except Exception as e:
            return {"type": "error", "target": target, "error": str(e)}

        return None

    async def _handle_promote(self, command: str) -> dict:
        """엑스트라 승격 명령 처리"""
        candidates = self.extras.get_promotion_candidates()
        if not candidates:
            return {
                "success": False,
                "intent": "promote_character",
                "changes": [],
                "warnings": [],
                "message": "현재 승격 추천 중인 단역 인물이 없어요. "
                           "5번 이상 등장한 인물이 생기면 자동으로 추천해드려요.",
            }
        names = [c["seed"]["name"] for c in candidates]
        return {
            "success": True,
            "intent": "promote_character",
            "changes": [],
            "warnings": [],
            "promotion_candidates": candidates,
            "message": f"승격 추천 인물: {', '.join(names)}\n"
                       f"각 인물 카드에서 '승격' 버튼을 눌러 풀 프로필을 작성해주세요.",
        }

    async def _handle_without_claude(self, command: str, intent: CommandIntent) -> dict:
        """Claude API 없을 때 기본 처리"""
        return {
            "success": False,
            "intent": intent.value,
            "changes": [],
            "warnings": ["Claude API 키가 없어 자동 수정을 할 수 없어요."],
            "message": f"Claude API 연결 후 챗봇 수정 기능을 사용할 수 있어요. "
                       f"현재는 인물/세계관 파일을 직접 편집해주세요.\n"
                       f"(data/default/ 폴더의 JSON 파일)",
        }
