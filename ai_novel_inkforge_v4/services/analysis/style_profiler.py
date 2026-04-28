"""
services/analysis/style_profiler.py

from typing import Optional
문체 프로필 저장/로드 + 생성 프롬프트 빌더

저장된 프로필을 Ollama 본문 생성 시 주입하는 형태로 변환
"""

from __future__ import annotations
import json
from pathlib import Path
from datetime import datetime


class StyleProfiler:
    """작가 문체 프로필 관리"""

    def __init__(self, project_dir: Path):
        self.profiles_dir = project_dir / "style_profiles"
        self.profiles_dir.mkdir(parents=True, exist_ok=True)

    def save(self, profile: dict, source_works: list[str]) -> dict:
        """프로필 저장"""
        author = profile.get("author_name", "unknown")
        safe_name = "".join(c if c.isalnum() or c in "-_ " else "_" for c in author)

        full_profile = {
            **profile,
            "source_works": source_works,
            "created_at": datetime.now().isoformat(),
            "version": 1,
        }

        path = self.profiles_dir / f"{safe_name}.json"
        path.write_text(
            json.dumps(full_profile, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return full_profile

    def load(self, author_name: str) -> Optional[dict]:
        safe_name = "".join(c if c.isalnum() or c in "-_ " else "_" for c in author_name)
        path = self.profiles_dir / f"{safe_name}.json"
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def list_profiles(self) -> list[dict]:
        profiles = []
        for f in self.profiles_dir.glob("*.json"):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                profiles.append({
                    "author_name": data.get("author_name"),
                    "source_works": data.get("source_works", []),
                    "created_at": data.get("created_at"),
                    "samples_analyzed": data.get("samples_analyzed", 0),
                })
            except Exception:
                continue
        return profiles

    def build_generation_prompt_injection(self, profile: dict) -> str:
        """
        문체 프로필 → Ollama 본문 생성 프롬프트 주입 텍스트

        이 텍스트가 매 생성마다 시스템 프롬프트에 포함됨
        """
        author = profile.get("author_name", "이 작가")
        lines = [f"【모방 대상 작가: {author}】"]
        lines.append("다음 문체 특성을 최대한 반영해서 작성하세요:\n")

        # 문장 리듬
        rhythm = profile.get("sentence_rhythm", "")
        if rhythm:
            rhythm_guide = {
                "짧음": "단문 위주로 작성. 특히 긴장/행동 장면에서 3~8자 문장 활용.",
                "보통": "단문과 복문을 자연스럽게 혼용.",
                "긺": "복문과 만연체를 즐겨 사용. 호흡이 긴 문장.",
            }
            lines.append(f"문장 리듬: {rhythm_guide.get(rhythm, rhythm)}")

        # 감정 처리
        emotion = profile.get("emotion_handling", "")
        if emotion:
            emotion_guide = {
                "직접서술": "인물의 감정을 직접 서술. ('그는 슬펐다' 방식)",
                "행동으로표현": "감정을 직접 쓰지 않고 행동/표정/신체 반응으로만 표현.",
                "혼합": "중요한 감정은 직접 서술, 나머지는 행동으로 암시.",
            }
            lines.append(f"감정 처리: {emotion_guide.get(emotion, emotion)}")

        # 감각 선호
        senses = profile.get("sensory_preference", [])
        if senses:
            lines.append(f"감각 묘사 우선순위: {' > '.join(senses)}")

        # 대화 특징
        dialogue_char = profile.get("dialogue_characteristics", "")
        if dialogue_char:
            lines.append(f"대화 특징: {dialogue_char}")

        # 긴장감 기법
        tension = profile.get("tension_techniques", [])
        if tension:
            lines.append(f"긴장감 조성: {' / '.join(tension[:2])}")

        # 고유 패턴
        patterns = profile.get("unique_patterns", [])
        if patterns:
            lines.append(f"\n이 작가만의 특징:")
            for p in patterns[:4]:
                lines.append(f"  - {p}")

        # few-shot 예시 문장
        examples = profile.get("representative_sentences", [])
        if examples:
            lines.append(f"\n【이 작가의 문체 예시】")
            for ex in examples[:3]:
                lines.append(f'  "{ex}"')

        lines.append("\n위 특성을 자연스럽게 녹여서 작성하세요. 억지로 흉내내는 티 나지 않게.")

        return "\n".join(lines)

    def build_imitation_system_prompt(self, profile: dict) -> str:
        """
        모방 모드 전용 시스템 프롬프트
        창작 모드의 NOVELIST_SYSTEM_PROMPT를 대체
        """
        author = profile.get("author_name", "원작 작가")
        injection = self.build_generation_prompt_injection(profile)

        return f"""당신은 {author}의 문체와 서사 방식을 완벽히 체득한 대필 작가입니다.

{injection}

핵심 원칙:
- 원작 세계관과 인물의 일관성을 절대 깨지 않음
- 위 문체 특성을 자연스럽게 구현 (억지스럽지 않게)
- 독자가 원작 작가의 다른 작품을 읽는 느낌이 들도록
- 지시받은 장면의 본문만 출력. 메타 발언 없이."""
