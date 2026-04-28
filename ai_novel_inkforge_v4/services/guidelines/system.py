"""
guidelines/system.py

가이드라인 시스템

두 가지 입력 경로를 하나의 내부 형식으로 통합:
  A) UI 슬라이더 → 수치값 → 자연어 변환 → 저장
  B) 작가 자연어 입력 → 그대로 저장 (Claude API가 해석)

저장 형식은 항상 자연어 + 수치 둘 다 유지
→ 챗봇 수정 시 "과묵함을 더 높여줘" 같은 명령을 처리 가능
"""

from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Optional
import json
import random
from pathlib import Path


# ────────────────────────────────────────────────────────────
#  슬라이더 → 자연어 변환 테이블
# ────────────────────────────────────────────────────────────

# 각 축: (슬라이더 이름, 0% 끝 설명, 100% 끝 설명, 단계별 설명)
SLIDER_AXES = {
    "verbosity": (
        "과묵함",
        "수다스러움",
        ["극도로 과묵, 단음절 대답", "말수가 적음", "평균적", "말이 많은 편", "매우 수다스럽고 장황함"],
    ),
    "loyalty": (
        "이기적",
        "충성스러움",
        ["자신의 이익만 추구", "기회주의적", "중립적", "신뢰할 수 있음", "목숨 걸고 충성"],
    ),
    "aggression": (
        "온화함",
        "공격성",
        ["매우 온화하고 평화적", "참을성 있음", "보통", "쉽게 화냄", "폭력적 성향"],
    ),
    "formality": (
        "격식 없음",
        "격식 있음",
        ["반말과 욕설 섞음", "편안한 구어체", "상황에 따라", "정중한 경어", "극도로 격식체"],
    ),
    "trust_toward_outsiders": (
        "타인 불신",
        "타인 신뢰",
        ["극도로 의심스러워함", "경계함", "중립", "개방적", "누구나 쉽게 믿음"],
    ),
}


def slider_to_text(axis: str, value: int) -> str:
    """
    슬라이더 값(0~100)을 자연어 설명으로 변환
    value: 0 = 왼쪽 극단, 100 = 오른쪽 극단
    """
    if axis not in SLIDER_AXES:
        return ""
    left, right, steps = SLIDER_AXES[axis]
    idx = min(4, value * 5 // 100)  # 0~4 단계
    return steps[idx]


# ────────────────────────────────────────────────────────────
#  직업군 템플릿
# ────────────────────────────────────────────────────────────

# 기본 직업군 템플릿 (확장 가능)
DEFAULT_OCCUPATION_TEMPLATES: dict[str, dict] = {
    "술집 주인": {
        "default_values": "돈과 가게 안정이 최우선. 분쟁은 싫지만 수익엔 타협 없음.",
        "default_speech": "건조하고 실용적. 잡담보다 본론.",
        "variance_pct": 25,
        "common_inventory": ["앞치마", "행주", "장부"],
        "typical_motivations": ["이익", "평화 유지", "단골 관리"],
    },
    "대장장이": {
        "default_values": "기술에 자부심. 결과물의 품질로 말한다.",
        "default_speech": "간결하고 전문용어 섞음. 자기 작품 얘기할 때만 말 많아짐.",
        "variance_pct": 20,
        "common_inventory": ["망치", "가죽 앞치마", "작업 도구"],
        "typical_motivations": ["완벽한 작품", "명성", "후계자"],
    },
    "경비": {
        "default_values": "규칙 준수. 뒷돈 여부에 따라 융통성 달라짐.",
        "default_speech": "짧고 명령조. 허가/불허가 위주.",
        "variance_pct": 30,
        "common_inventory": ["창", "갑옷", "호각"],
        "typical_motivations": ["월급", "상관 눈치", "자리 보전"],
    },
    "상인": {
        "default_values": "이익이 우선. 정보를 물건처럼 팔 수 있다고 생각.",
        "default_speech": "친근한 척하지만 계산적. 가격 흥정에 능숙.",
        "variance_pct": 35,
        "common_inventory": ["돈주머니", "장부", "상품 샘플"],
        "typical_motivations": ["부", "거래망 확장", "희귀품 수집"],
    },
    "여관 주인": {
        "default_values": "손님이 돈 내면 묻지 않음. 비밀 유지가 영업 비결.",
        "default_speech": "친절하지만 거리 유지. 질문엔 애매하게 답.",
        "variance_pct": 20,
        "common_inventory": ["열쇠 묶음", "장부", "빗자루"],
        "typical_motivations": ["안정적 수입", "소문 수집", "조용한 삶"],
    },
    "의사": {
        "default_values": "생명 우선. 환자의 신분은 나중.",
        "default_speech": "침착하고 정확. 감정 표현 절제.",
        "variance_pct": 15,
        "common_inventory": ["약 가방", "붕대", "수술 도구"],
        "typical_motivations": ["치료", "지식 탐구", "명예"],
    },
    "기사": {
        "default_values": "명예와 충성. 하지만 섬기는 대상에 따라 도덕성 달라짐.",
        "default_speech": "격식체. 임무 중엔 냉정.",
        "variance_pct": 25,
        "common_inventory": ["검", "방패", "갑옷"],
        "typical_motivations": ["명예", "주군에 대한 충성", "자신만의 신념"],
    },
}


# ────────────────────────────────────────────────────────────
#  가이드라인 데이터 구조
# ────────────────────────────────────────────────────────────

@dataclass
class WorldAtmosphere:
    """세계관 분위기 - 모든 엑스트라의 기본값에 영향"""
    # 슬라이더 값 (0~100)
    social_hierarchy: int = 50        # 0=평등 ↔ 100=극단적 계급사회
    magic_prevalence: int = 50        # 0=마법 없음 ↔ 100=마법 넘침
    danger_level: int = 50            # 0=평화 ↔ 100=전시/혼란
    outsider_hostility: int = 50      # 0=개방적 ↔ 100=배타적

    # 자연어 설명 (작가 직접 입력 또는 슬라이더에서 자동 생성)
    description: str = ""

    # 세계관 규칙 (Claude API에 전달용 메타)
    key_rules: list[str] = field(default_factory=list)

    def to_prompt_text(self) -> str:
        """Ollama 프롬프트에 주입할 세계관 분위기 텍스트"""
        lines = []
        if self.description:
            lines.append(self.description)

        if self.social_hierarchy > 70:
            lines.append("계급 차이가 뚜렷해 평민은 귀족에게 복종적임")
        elif self.social_hierarchy < 30:
            lines.append("계급 차이가 거의 없고 자유로운 분위기")

        if self.danger_level > 70:
            lines.append("전쟁이나 위협으로 모두가 긴장 상태")
        elif self.danger_level < 30:
            lines.append("비교적 안전하고 평화로운 시대")

        if self.outsider_hostility > 70:
            lines.append("낯선 이방인을 경계하는 문화")

        for rule in self.key_rules[:3]:
            lines.append(f"중요 규칙: {rule}")

        return " / ".join(lines) if lines else "일반적인 판타지 세계관"


@dataclass
class GuidelineSystem:
    """전체 가이드라인 - 세계관 + 직업군 + 랜덤 변수 통합"""
    world: WorldAtmosphere = field(default_factory=WorldAtmosphere)
    occupation_templates: dict[str, dict] = field(default_factory=lambda: DEFAULT_OCCUPATION_TEMPLATES.copy())
    # 추가 사용자 정의 직업
    custom_occupations: dict[str, dict] = field(default_factory=dict)
    # 전역 랜덤 변수 강도 (0~100, 높을수록 개성 편차 커짐)
    variance_intensity: int = 20

    def get_occupation(self, role: str) -> Optional[dict]:
        return (
            self.custom_occupations.get(role)
            or self.occupation_templates.get(role)
        )

    def apply_variance(self, base_text: str, role: str) -> str:
        """
        랜덤 변수를 적용한 설명 생성
        실제 편차는 Ollama가 생성할 때 프롬프트로 전달
        """
        occ = self.get_occupation(role)
        variance_pct = (occ or {}).get("variance_pct", self.variance_intensity)
        if variance_pct == 0:
            return base_text
        return f"{base_text} (개성 편차 ±{variance_pct}% 허용)"

    def build_extra_generation_guide(self, role: str) -> str:
        """
        엑스트라 생성 시 Ollama에게 전달할 가이드 텍스트
        세계관 + 직업 + 편차를 하나의 지시문으로 통합
        """
        parts = [f"세계관: {self.world.to_prompt_text()}"]
        occ = self.get_occupation(role)
        if occ:
            parts.append(f"직업 기본 가치관: {occ['default_values']}")
            parts.append(f"말투 기본형: {occ['default_speech']}")
            pct = occ.get("variance_pct", self.variance_intensity)
            if pct > 0:
                parts.append(f"단, 이 인물은 기본에서 ±{pct}% 개성 편차가 있음 (너무 전형적이지 않게)")
        return "\n".join(parts)

    def to_dict(self) -> dict:
        return {
            "world": asdict(self.world),
            "occupation_templates": self.occupation_templates,
            "custom_occupations": self.custom_occupations,
            "variance_intensity": self.variance_intensity,
        }

    @classmethod
    def from_dict(cls, d: dict) -> GuidelineSystem:
        gs = cls()
        if "world" in d:
            gs.world = WorldAtmosphere(**d["world"])
        if "occupation_templates" in d:
            gs.occupation_templates = d["occupation_templates"]
        if "custom_occupations" in d:
            gs.custom_occupations = d["custom_occupations"]
        if "variance_intensity" in d:
            gs.variance_intensity = d["variance_intensity"]
        return gs


# ────────────────────────────────────────────────────────────
#  가이드라인 저장소
# ────────────────────────────────────────────────────────────

class GuidelineStore:
    def __init__(self, project_dir: Path):
        self.path = project_dir / "guidelines.json"
        self._guidelines: Optional[GuidelineSystem] = None

    def load(self) -> GuidelineSystem:
        if self._guidelines:
            return self._guidelines
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self._guidelines = GuidelineSystem.from_dict(data)
        else:
            self._guidelines = GuidelineSystem()
        return self._guidelines

    def save(self, gs: GuidelineSystem):
        self._guidelines = gs
        self.path.write_text(
            json.dumps(gs.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def update_from_sliders(self, slider_values: dict) -> GuidelineSystem:
        """
        UI 슬라이더 값 딕셔너리 → 가이드라인 업데이트

        slider_values 예시:
        {
            "social_hierarchy": 80,
            "magic_prevalence": 30,
            "danger_level": 70,
            "outsider_hostility": 60,
            "variance_intensity": 25,
        }
        """
        gs = self.load()
        world = gs.world

        for axis in ["social_hierarchy", "magic_prevalence", "danger_level", "outsider_hostility"]:
            if axis in slider_values:
                setattr(world, axis, int(slider_values[axis]))

        if "variance_intensity" in slider_values:
            gs.variance_intensity = int(slider_values["variance_intensity"])

        # 슬라이더 값으로 자연어 설명 자동 생성
        world.description = _sliders_to_atmosphere_text(world)

        self.save(gs)
        return gs

    def update_from_natural_language(self, text: str) -> GuidelineSystem:
        """
        작가의 자연어 설명 → 세계관 설명 저장
        (Claude API가 나중에 해석, 여기서는 그냥 저장)
        """
        gs = self.load()
        gs.world.description = text
        self.save(gs)
        return gs

    def add_custom_occupation(self, name: str, template: dict) -> GuidelineSystem:
        gs = self.load()
        gs.custom_occupations[name] = template
        self.save(gs)
        return gs


def _sliders_to_atmosphere_text(world: WorldAtmosphere) -> str:
    """슬라이더 조합으로 자연어 분위기 텍스트 생성"""
    parts = []

    if world.social_hierarchy >= 75:
        parts.append("엄격한 계급 사회로 신분에 따른 차별이 명확함")
    elif world.social_hierarchy >= 50:
        parts.append("계급 차이가 있지만 개인의 능력으로 어느 정도 극복 가능")
    elif world.social_hierarchy >= 25:
        parts.append("신분보다 실력을 중시하는 분위기")
    else:
        parts.append("신분 차별 없는 비교적 평등한 사회")

    if world.danger_level >= 75:
        parts.append("전시 상황이나 극도의 혼란으로 생존이 최우선")
    elif world.danger_level >= 50:
        parts.append("지역에 따라 위험하지만 일상은 유지됨")
    else:
        parts.append("비교적 안전하고 평화로운 시대")

    if world.magic_prevalence >= 75:
        parts.append("마법이 일상 깊숙이 스며든 세계")
    elif world.magic_prevalence >= 50:
        parts.append("마법이 존재하지만 희귀하고 경이로움")
    elif world.magic_prevalence < 25:
        parts.append("마법은 거의 없거나 전설 속 이야기")

    if world.outsider_hostility >= 70:
        parts.append("낯선 이방인에게 배타적이고 의심 많은 문화")
    elif world.outsider_hostility < 30:
        parts.append("이방인에게 개방적이고 다양성을 받아들임")

    return ". ".join(parts) + "." if parts else ""
