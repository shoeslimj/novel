"""
services/analysis/integrator.py

Claude API 통합 분석

청크별 Ollama 분석 결과를 받아서:
  - 중복 인물 병합 ("카인" = "그 용병" = "검은 외투의 남자")
  - 세계관 모순 해결 및 통합
  - 문체 프로필 최종 확정
  - 미해결 복선 정리
  - 이어쓰기용 "현재 상태 스냅샷" 생성

⚠ Claude API에 전달되는 것:
  청크 분석 결과 요약 (메타 정보) - 원문 텍스트 아님
"""

from __future__ import annotations
import json
import os
import anthropic
from collections import defaultdict


CLAUDE_MODEL = "claude-sonnet-4-20250514"


class Integrator:
    def __init__(self):
        api_key = os.getenv("ANTHROPIC_API_KEY")
        self.claude = anthropic.Anthropic(api_key=api_key) if api_key else None

    # ────────────────────────────────────────────────────────
    #  인물 통합
    # ────────────────────────────────────────────────────────

    def merge_characters(self, chunk_results: list[dict]) -> list[dict]:
        """
        청크별 인물 데이터 → 통합 인물 목록

        같은 인물을 여러 이름으로 지칭하는 경우 병합
        (예: "카인" / "그" / "검은 외투의 남자" → 전부 카인)
        """
        # 1차: 이름 기준으로 모으기
        name_map: dict[str, list[dict]] = defaultdict(list)
        for chunk in chunk_results:
            for char in chunk.get("characters", []):
                name = char.get("name", "").strip()
                if name:
                    name_map[name].append(char)

        if not self.claude or len(name_map) == 0:
            return self._simple_merge(name_map)

        # 2차: Claude에게 중복 병합 요청
        names_list = list(name_map.keys())
        # 각 인물의 특징 요약 (원문 아닌 추출된 메타)
        char_summaries = {}
        for name, instances in name_map.items():
            traits = []
            for inst in instances:
                traits.extend(inst.get("traits", []))
            char_summaries[name] = list(set(traits))[:5]

        prompt = f"""소설 분석 결과에서 추출된 인물 목록입니다.
같은 인물이 다른 이름/호칭으로 등장할 수 있습니다.

인물 목록과 특징:
{json.dumps(char_summaries, ensure_ascii=False, indent=2)}

다음을 JSON으로 반환하세요:
{{
  "merge_groups": [
    {{
      "canonical_name": "대표 이름",
      "aliases": ["다른 호칭들"],
      "reason": "병합 이유"
    }}
  ],
  "unique_characters": ["병합 대상 아닌 독립 인물 이름들"]
}}"""

        try:
            msg = self.claude.messages.create(
                model=CLAUDE_MODEL,
                max_tokens=800,
                messages=[{"role": "user", "content": prompt}],
            )
            raw = msg.content[0].text.strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            merge_plan = json.loads(raw.strip())
        except Exception:
            return self._simple_merge(name_map)

        # 병합 실행
        merged = []
        processed = set()

        for group in merge_plan.get("merge_groups", []):
            canon = group["canonical_name"]
            aliases = group.get("aliases", [])
            all_names = [canon] + aliases

            combined = {
                "name": canon,
                "aliases": aliases,
                "role_hint": "",
                "traits": [],
                "relationships": {},
                "notable_items": [],
                "state_timeline": [],
            }

            for name in all_names:
                if name in name_map:
                    for inst in name_map[name]:
                        combined["traits"].extend(inst.get("traits", []))
                        combined["relationships"].update(inst.get("relationships", {}))
                        combined["notable_items"].extend(inst.get("notable_items", []))
                        if inst.get("state_changes"):
                            combined["state_timeline"].extend(inst["state_changes"])
                        if not combined["role_hint"] and inst.get("role_hint"):
                            combined["role_hint"] = inst["role_hint"]
                    processed.add(name)

            # 중복 제거
            combined["traits"] = list(dict.fromkeys(combined["traits"]))[:8]
            combined["notable_items"] = list(dict.fromkeys(combined["notable_items"]))
            merged.append(combined)

        # 병합 안 된 독립 인물
        for name in merge_plan.get("unique_characters", []):
            if name not in processed and name in name_map:
                instances = name_map[name]
                combined = {
                    "name": name,
                    "aliases": [],
                    "role_hint": instances[0].get("role_hint", "") if instances else "",
                    "traits": list(dict.fromkeys(
                        t for inst in instances for t in inst.get("traits", [])
                    ))[:8],
                    "relationships": {},
                    "notable_items": [],
                    "state_timeline": [],
                }
                for inst in instances:
                    combined["relationships"].update(inst.get("relationships", {}))
                    combined["notable_items"].extend(inst.get("notable_items", []))
                merged.append(combined)
                processed.add(name)

        return merged

    def _simple_merge(self, name_map: dict) -> list[dict]:
        """Claude 없을 때 단순 병합"""
        result = []
        for name, instances in name_map.items():
            combined = {
                "name": name,
                "aliases": [],
                "role_hint": instances[0].get("role_hint", "") if instances else "",
                "traits": list(dict.fromkeys(
                    t for inst in instances for t in inst.get("traits", [])
                ))[:8],
                "relationships": {},
                "notable_items": [],
                "state_timeline": [],
            }
            for inst in instances:
                combined["relationships"].update(inst.get("relationships", {}))
                combined["notable_items"].extend(inst.get("notable_items", []))
            result.append(combined)
        return result

    # ────────────────────────────────────────────────────────
    #  세계관 통합
    # ────────────────────────────────────────────────────────

    def merge_world(self, chunk_results: list[dict]) -> dict:
        """청크별 세계관 데이터 통합"""
        all_locations: dict[str, str] = {}
        all_rules: dict[str, str] = {}
        all_foreshadowing: list[str] = []
        all_events: list[dict] = []

        for chunk in chunk_results:
            world = chunk.get("world", {})
            for loc in world.get("locations", []):
                name = loc.get("name", "")
                if name and name not in all_locations:
                    all_locations[name] = loc.get("description", "")

            for rule in world.get("rules_or_systems", []):
                title = rule.get("title", "")
                if title and title not in all_rules:
                    all_rules[title] = rule.get("description", "")

            all_foreshadowing.extend(world.get("foreshadowing", []))
            all_events.extend([
                e for e in world.get("events", [])
                if e.get("significance") == "high"
            ])

        # 복선 중복 제거 (완전 동일한 것만)
        unique_foreshadowing = list(dict.fromkeys(all_foreshadowing))

        return {
            "locations": [{"name": k, "description": v} for k, v in all_locations.items()],
            "rules_and_systems": [{"title": k, "description": v} for k, v in all_rules.items()],
            "major_events": all_events[:20],  # 상위 20개
            "unresolved_foreshadowing": unique_foreshadowing[:15],
        }

    # ────────────────────────────────────────────────────────
    #  문체 프로필 통합
    # ────────────────────────────────────────────────────────

    def build_style_profile(self, chunk_results: list[dict], author_name: str) -> dict:
        """청크별 문체 분석 → 최종 문체 프로필"""
        style_samples = [
            c["style"] for c in chunk_results
            if c.get("style") and isinstance(c["style"], dict)
        ]

        if not style_samples:
            return {}

        # 문장 길이 투표
        length_votes = [s.get("avg_sentence_length", "") for s in style_samples]
        sentence_length = max(set(length_votes), key=length_votes.count) if length_votes else "보통"

        # 감정 처리 투표
        emotion_votes = [s.get("emotion_style", "") for s in style_samples]
        emotion_style = max(set(emotion_votes), key=emotion_votes.count) if emotion_votes else "혼합"

        # 감각 선호 집계
        sensory_counts: dict[str, int] = defaultdict(int)
        for s in style_samples:
            for sense in s.get("sensory_focus", []):
                sensory_counts[sense] += 1
        top_senses = sorted(sensory_counts, key=lambda x: -sensory_counts[x])[:3]

        # 대표 문장 수집 (중복 제거, 최대 10개)
        all_sentences: list[str] = []
        for s in style_samples:
            all_sentences.extend(s.get("representative_sentences", []))
        unique_sentences = list(dict.fromkeys(
            sent for sent in all_sentences if sent and len(sent) > 10
        ))[:10]

        # 고유 패턴 수집
        all_patterns: list[str] = []
        for s in style_samples:
            all_patterns.extend(s.get("unique_patterns", []))
        unique_patterns = list(dict.fromkeys(all_patterns))[:10]

        # 대화 특징
        dialogue_chars = [s.get("dialogue_characteristics", "") for s in style_samples if s.get("dialogue_characteristics")]

        profile = {
            "author_name": author_name,
            "sentence_rhythm": sentence_length,
            "emotion_handling": emotion_style,
            "sensory_preference": top_senses,
            "dialogue_ratio": max(
                set(s.get("dialogue_ratio", "보통") for s in style_samples),
                key=lambda x: sum(1 for s in style_samples if s.get("dialogue_ratio") == x),
            ) if style_samples else "보통",
            "dialogue_characteristics": dialogue_chars[0] if dialogue_chars else "",
            "tension_techniques": list(dict.fromkeys(
                s.get("tension_technique", "") for s in style_samples if s.get("tension_technique")
            ))[:3],
            "unique_patterns": unique_patterns,
            "representative_sentences": unique_sentences,
            "samples_analyzed": len(style_samples),
        }

        return profile

    # ────────────────────────────────────────────────────────
    #  이어쓰기용 현재 상태 스냅샷
    # ────────────────────────────────────────────────────────

    def build_continuation_snapshot(
        self,
        chunk_results: list[dict],
        merged_characters: list[dict],
        raw_text_tail: str,  # 원문 마지막 2,000자
    ) -> dict:
        """
        이어쓰기 시작점에 필요한 현재 상태 스냅샷

        raw_text_tail: 원문의 마지막 부분 - 로컬에만 저장,
                       Claude API에 전달 안 됨
        """
        # 마지막 청크의 사건들
        last_events = []
        for chunk in chunk_results[-5:]:  # 마지막 5청크
            events = chunk.get("world", {}).get("events", [])
            last_events.extend(events)

        # 인물 현재 상태 (마지막으로 관찰된 상태)
        char_current_states = {}
        for char in merged_characters:
            timeline = char.get("state_timeline", [])
            if timeline:
                char_current_states[char["name"]] = timeline[-1]

        return {
            "last_known_states": char_current_states,
            "recent_events": last_events[-10:],
            "text_tail_local_only": raw_text_tail,  # 로컬 저장용 표시
            "continuation_hint": "원작 마지막 장면 직후부터 이어쓰기",
        }
