"""
extras/character_layer.py

엑스트라 자동생성 시스템 - SEED / SPROUT / GROWN 3단계 레이어

핵심 설계:
  - 본문 생성 후 후처리로 신규 인물 감지 (생성 속도 영향 없음)
  - 각 레이어는 필요한 만큼만 생성 (낭비 없음)
  - 작가가 "승격" 버튼 하나로 GROWN 전환 가능
  - 가이드라인 시스템과 연동하여 프로필 자동 완성
"""

from __future__ import annotations
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Optional
import json
import re


# ────────────────────────────────────────────────────────────
#  레이어 정의
# ────────────────────────────────────────────────────────────

class CharacterLayer(str, Enum):
    SEED   = "seed"    # 첫 등장 즉시: 이름 + 직업 + 1줄 인상
    SPROUT = "sprout"  # 2회+ 등장: 가치관 + 말투 + 관계 추가
    GROWN  = "grown"   # 작가 승격: 풀 프로필 + 관계도 연결


@dataclass
class SeedData:
    """첫 등장 시 자동 생성 - Ollama or Claude 둘 다 가능"""
    name: str                        # 감지된 이름 (또는 "술집 주인" 같은 역할명)
    role_hint: str                   # 직업/역할 힌트 (본문에서 추출)
    first_impression: str            # 1줄 인상 (AI 생성)
    first_chapter: str               # 처음 등장한 챕터
    appearance_count: int = 1


@dataclass
class SproutData:
    """2회 이상 등장 시 자동 확장"""
    values: str                      # 핵심 가치관 1~2줄
    speech_style: str                # 말투 특징 (예: "짧고 단호하게, 경어 안 씀")
    motivation: str                  # 현재 동기 (이 시점에 무엇을 원하는가)
    relationships: dict[str, str]    # {"카인": "경계, 돈만 보고 거래함"}
    appearance_chapters: list[str]   # 등장한 챕터 목록


@dataclass
class GrownData:
    """작가가 승격시킨 풀 프로필"""
    age: Optional[int]
    appearance: str                  # 외모 묘사
    background: str                  # 과거사
    abilities: list[str]
    inventory: list[str]
    arc_potential: str               # 이 인물의 스토리 가능성
    promoted_by: str                 # "author" or "auto" (자동 승격 기준 충족 시)
    promoted_at_chapter: str


@dataclass
class ExtraCharacter:
    """엑스트라 인물 전체 데이터 구조"""
    id: str
    layer: CharacterLayer
    seed: SeedData
    sprout: Optional[SproutData] = None
    grown: Optional[GrownData] = None

    def to_context_snippet(self) -> str:
        """
        Ollama 프롬프트에 주입할 최소 컨텍스트 스니펫
        레이어에 따라 상세도 자동 조절
        """
        lines = [f"[{self.seed.name} / {self.seed.role_hint}]"]
        lines.append(f"  인상: {self.seed.first_impression}")

        if self.sprout:
            lines.append(f"  가치관: {self.sprout.values}")
            lines.append(f"  말투: {self.sprout.speech_style}")
            if self.sprout.relationships:
                rel = ", ".join(f"{k}→{v}" for k, v in self.sprout.relationships.items())
                lines.append(f"  관계: {rel}")

        if self.grown:
            lines.append(f"  배경: {self.grown.background[:80]}")

        return "\n".join(lines)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["layer"] = self.layer.value
        return d


# ────────────────────────────────────────────────────────────
#  본문에서 신규 인물 감지
# ────────────────────────────────────────────────────────────

# 인물을 암시하는 패턴들
_PERSON_PATTERNS = [
    r"([가-힣]{2,4})\s*(?:이|가|은|는|을|를|의|에게|한테|께)\s",  # 한국어 이름
    r"(?:이름은?|불리는?|닉네임은?)\s+([가-힣A-Za-z]{2,10})",
    r"([가-힣]{2,4})(?:이라고|라고)\s+(?:했다|말했다|불렀다)",
]

# 역할/직업 힌트 패턴
_ROLE_PATTERNS = {
    "술집 주인": ["술집", "주점", "선술집", "잔을 닦", "술을 따"],
    "대장장이":  ["대장간", "망치를", "철을 두드", "검을 만"],
    "상인":      ["상점", "물건을 팔", "가격", "흥정"],
    "경비":      ["경비", "문을 지키", "순찰", "검을 차고"],
    "여관 주인": ["여관", "방을 내", "숙박"],
    "의사":      ["약을", "상처를 치료", "붕대"],
    "농부":      ["밭", "작물", "농사"],
    "기사":      ["갑옷", "기사단", "검을 들고"],
}


def detect_new_characters(
    generated_text: str,
    known_names: set[str],
) -> list[dict]:
    """
    생성된 본문에서 기존에 없던 인물 감지

    Returns: [{"name": str, "role_hint": str, "context_snippet": str}, ...]
    """
    found = []
    seen_in_this_pass: set[str] = set()

    # 1) 이름 패턴 매칭
    for pattern in _PERSON_PATTERNS:
        for match in re.finditer(pattern, generated_text):
            name = match.group(1).strip()
            if (
                name not in known_names
                and name not in seen_in_this_pass
                and len(name) >= 2
                and not _is_common_word(name)
            ):
                seen_in_this_pass.add(name)
                # 등장 전후 50자로 역할 힌트 추출
                start = max(0, match.start() - 50)
                end   = min(len(generated_text), match.end() + 50)
                snippet = generated_text[start:end]
                role_hint = _guess_role(snippet)
                found.append({
                    "name": name,
                    "role_hint": role_hint,
                    "context_snippet": snippet,
                })

    # 2) 이름 없이 역할로만 등장하는 인물 ("술집 주인이 말했다")
    for role, keywords in _ROLE_PATTERNS.items():
        if role not in known_names and role not in seen_in_this_pass:
            for kw in keywords:
                if kw in generated_text:
                    seen_in_this_pass.add(role)
                    found.append({
                        "name": role,
                        "role_hint": role,
                        "context_snippet": _extract_around_keyword(generated_text, kw),
                    })
                    break

    return found


def _is_common_word(word: str) -> bool:
    """이름처럼 보이지만 일반 단어인 경우 필터"""
    common = {
        "그것", "이것", "저것", "여기", "거기", "저기",
        "오늘", "내일", "어제", "지금", "아직", "이미",
        "모두", "누군", "아무", "다시", "처음", "마지막",
    }
    return word in common


def _guess_role(snippet: str) -> str:
    for role, keywords in _ROLE_PATTERNS.items():
        for kw in keywords:
            if kw in snippet:
                return role
    return "미상"


def _extract_around_keyword(text: str, keyword: str, window: int = 80) -> str:
    idx = text.find(keyword)
    if idx == -1:
        return ""
    return text[max(0, idx - window // 2): idx + window // 2]


# ────────────────────────────────────────────────────────────
#  SEED 생성 프롬프트 빌더
# ────────────────────────────────────────────────────────────

def build_seed_prompt(
    name: str,
    role_hint: str,
    context_snippet: str,
    world_atmosphere: str = "",
) -> str:
    """
    Ollama에게 SEED 프로필 생성을 요청하는 프롬프트
    (짧고 가벼운 요청 - 로컬 LLM 부담 최소화)
    """
    return f"""소설 속 단역 인물의 첫인상을 한 줄로 생성하세요.

인물 정보:
- 이름/역할: {name} ({role_hint})
- 등장 맥락: {context_snippet}
{f'- 세계관 분위기: {world_atmosphere}' if world_atmosphere else ''}

요구사항:
- 딱 한 문장 (30자 이내)
- 외모나 태도 중 하나만 묘사
- 과장 없이 자연스럽게

출력: 문장만, 설명 없이"""


def build_sprout_prompt(
    character: ExtraCharacter,
    new_context_snippet: str,
    world_atmosphere: str = "",
    guidelines: Optional[dict] = None,
) -> str:
    """
    SPROUT 단계 확장 프롬프트
    재등장 시 가치관/말투/관계를 추가 생성
    """
    guide_text = ""
    if guidelines:
        occ = guidelines.get("occupation_templates", {}).get(character.seed.role_hint, {})
        if occ:
            guide_text = f"""
가이드라인 적용:
- 직업 기본 가치관: {occ.get('default_values', '')}
- 말투 기본형: {occ.get('default_speech', '')}
- 편차 허용: ±{occ.get('variance_pct', 20)}%"""

    return f"""소설 단역 인물의 성격을 확장하세요.

기존 정보:
{character.to_context_snippet()}

새 등장 맥락:
{new_context_snippet}
{guide_text}

JSON으로만 출력 (마크다운 없이):
{{
  "values": "핵심 가치관 1~2줄",
  "speech_style": "말투 특징 (예: 짧고 단호, 경어 안 씀)",
  "motivation": "현재 이 인물이 원하는 것",
  "relationship_with_protagonist": "주인공과의 관계 한 줄"
}}"""
