"""
extras/manager.py

from typing import Optional
엑스트라 인물 관리자

역할:
  - 본문 후처리 → 신규 인물 감지 → SEED 자동 생성
  - 재등장 감지 → SPROUT 자동 확장
  - 자동 승격 기준 판단 (5회 이상 등장 시 GROWN 추천)
  - 작가 수동 승격 처리
"""

from __future__ import annotations
import json
import uuid
from pathlib import Path
from datetime import datetime

from services.extras.character_layer import (
    ExtraCharacter, CharacterLayer,
    SeedData, SproutData, GrownData,
    detect_new_characters,
    build_seed_prompt, build_sprout_prompt,
)


# 자동 GROWN 승격 기준
AUTO_PROMOTE_THRESHOLD = 5   # 등장 횟수
AUTO_PROMOTE_CHAPTERS  = 3   # 몇 개 챕터에 걸쳐 등장했는지


class ExtraManager:
    """
    엑스트라 인물 전체 생명주기 관리
    StoryStore와 별도로 extras.json에 저장 (메인 인물과 분리)
    """

    def __init__(self, project_dir: Path):
        self.path = project_dir / "extras.json"
        self._data: dict[str, dict] = {}
        self._load()

    def _load(self):
        if self.path.exists():
            self._data = json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self):
        self.path.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    # ── 내부 헬퍼 ──────────────────────────────

    def _get(self, name: str) -> Optional[dict]:
        return self._data.get(self._key(name))

    def _key(self, name: str) -> str:
        return name.strip().lower()

    def all_names(self) -> set[str]:
        return {v["seed"]["name"] for v in self._data.values()}

    # ── 핵심: 본문 후처리 파이프라인 ──────────────

    async def process_generated_text(
        self,
        text: str,
        chapter_id: str,
        ollama_service,           # OllamaService 인스턴스
        guidelines: Optional[dict],
        protagonist_names: set[str],
        world_atmosphere: str = "",
    ) -> list[dict]:
        """
        본문 생성 완료 후 호출되는 후처리 파이프라인

        1) 신규 인물 감지
        2) 알려진 엑스트라 재등장 처리
        3) 결과 반환 (프론트엔드에 알림용)

        Returns: 이번 처리에서 생성/업데이트된 인물 목록
        """
        known = self.all_names() | protagonist_names
        detected = detect_new_characters(text, known)

        results = []

        for det in detected:
            name = det["name"]
            existing = self._get(name)

            if existing is None:
                # ── 신규 → SEED 생성 ──
                extra = await self._create_seed(
                    name=name,
                    role_hint=det["role_hint"],
                    context_snippet=det["context_snippet"],
                    chapter_id=chapter_id,
                    ollama_service=ollama_service,
                    world_atmosphere=world_atmosphere,
                    provider=provider,
                    model=model,
                )
                results.append({"action": "created", "layer": "seed", "character": extra})

            else:
                # ── 재등장 → 카운트 업, SPROUT 검토 ──
                extra = await self._handle_reappearance(
                    existing=existing,
                    context_snippet=det["context_snippet"],
                    chapter_id=chapter_id,
                    ollama_service=ollama_service,
                    guidelines=guidelines,
                    world_atmosphere=world_atmosphere,
                )
                results.append({
                    "action": "updated",
                    "layer": extra["layer"],
                    "character": extra,
                    "promoted": extra.get("_just_promoted", False),
                })

        self._save()
        return results

    async def _create_seed(
        self,
        name: str,
        role_hint: str,
        context_snippet: str,
        chapter_id: str,
        ollama_service,
        world_atmosphere: str,
        provider: str = "ollama",
        model: str = "llama3:8b",
    ) -> dict:
        """SEED 단계 인물 생성 - Ollama 없어도 온라인 API로 폴백"""
        from services.llm_helper import generate_text
        prompt = build_seed_prompt(name, role_hint, context_snippet, world_atmosphere)
        try:
            impression = await generate_text(prompt, max_tokens=80,
                preferred_provider=provider, preferred_model=model)
            if not impression:
                impression = f"{role_hint}으로 보이는 인물."
        except Exception:
            impression = f"{role_hint}으로 보이는 인물."

        extra = {
            "id": f"extra_{uuid.uuid4().hex[:8]}",
            "layer": CharacterLayer.SEED.value,
            "seed": {
                "name": name,
                "role_hint": role_hint,
                "first_impression": impression,
                "first_chapter": chapter_id,
                "appearance_count": 1,
                "appearance_chapters": [chapter_id],
            },
            "sprout": None,
            "grown": None,
            "created_at": datetime.now().isoformat(),
        }

        self._data[self._key(name)] = extra
        return extra

    async def _handle_reappearance(
        self,
        existing: dict,
        context_snippet: str,
        chapter_id: str,
        ollama_service,
        guidelines: Optional[dict],
        world_atmosphere: str,
    ) -> dict:
        """재등장 처리 - 카운트 증가 및 레이어 승급 판단"""
        seed = existing["seed"]
        seed["appearance_count"] = seed.get("appearance_count", 1) + 1
        chapters = seed.setdefault("appearance_chapters", [seed.get("first_chapter", "")])
        if chapter_id not in chapters:
            chapters.append(chapter_id)

        count    = seed["appearance_count"]
        n_chaps  = len(set(chapters))
        existing["_just_promoted"] = False

        # SEED → SPROUT: 2회 이상 등장
        if count >= 2 and existing["layer"] == CharacterLayer.SEED.value:
            existing = await self._promote_to_sprout(
                existing, context_snippet, ollama_service, guidelines, world_atmosphere
            )
            existing["_just_promoted"] = True

        # SPROUT → GROWN 자동 추천 (임계값 초과 시 플래그만 세움, 작가 확인 필요)
        if (
            count >= AUTO_PROMOTE_THRESHOLD
            and n_chaps >= AUTO_PROMOTE_CHAPTERS
            and existing["layer"] == CharacterLayer.SPROUT.value
        ):
            existing["promotion_suggested"] = True

        self._data[self._key(seed["name"])] = existing
        return existing

    async def _promote_to_sprout(
        self,
        existing: dict,
        context_snippet: str,
        ollama_service,
        guidelines: Optional[dict],
        world_atmosphere: str,
    ) -> dict:
        """SEED → SPROUT 승급: 가치관/말투/관계 생성"""
        # ExtraCharacter 객체 재구성 (프롬프트 빌더용)
        seed_obj = SeedData(**existing["seed"])
        char_obj = ExtraCharacter(
            id=existing["id"],
            layer=CharacterLayer.SEED,
            seed=seed_obj,
        )

        prompt = build_sprout_prompt(char_obj, context_snippet, world_atmosphere, guidelines)

        try:
            import httpx
            payload = {
                "model": "llama3:8b",
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.7, "num_predict": 200},
            }
            async with httpx.AsyncClient(timeout=45.0) as client:
                resp = await client.post("http://localhost:11434/api/generate", json=payload)
                raw = resp.json().get("response", "{}").strip()
                # 마크다운 코드블록 제거
                if raw.startswith("```"):
                    raw = raw.split("```")[1]
                    if raw.startswith("json"):
                        raw = raw[4:]
                data = json.loads(raw.strip())
        except Exception:
            data = {
                "values": "불명",
                "speech_style": "평범한 말투",
                "motivation": "생존",
                "relationship_with_protagonist": "중립",
            }

        existing["layer"] = CharacterLayer.SPROUT.value
        existing["sprout"] = {
            "values": data.get("values", ""),
            "speech_style": data.get("speech_style", ""),
            "motivation": data.get("motivation", ""),
            "relationships": {
                "주인공": data.get("relationship_with_protagonist", "중립")
            },
            "appearance_chapters": existing["seed"].get("appearance_chapters", []),
        }
        return existing

    # ── 작가 수동 조작 ──────────────────────────

    def promote_to_grown(
        self,
        name: str,
        age: Optional[int],
        appearance: str,
        background: str,
        abilities: list[str],
        inventory: list[str],
        arc_potential: str,
        chapter_id: str,
        promoted_by: str = "author",
    ) -> Optional[dict]:
        """작가가 수동으로 GROWN 승격"""
        key = self._key(name)
        if key not in self._data:
            return None

        existing = self._data[key]
        existing["layer"] = CharacterLayer.GROWN.value
        existing["grown"] = {
            "age": age,
            "appearance": appearance,
            "background": background,
            "abilities": abilities,
            "inventory": inventory,
            "arc_potential": arc_potential,
            "promoted_by": promoted_by,
            "promoted_at_chapter": chapter_id,
        }
        existing["promotion_suggested"] = False
        self._data[key] = existing
        self._save()
        return existing

    def get_context_for_generation(self, chapter_id: str) -> str:
        """
        Ollama 본문 생성 프롬프트에 주입할 엑스트라 컨텍스트
        - SEED: 이름/역할만 (최소)
        - SPROUT+: 말투/관계까지 (AI가 일관되게 묘사하도록)
        """
        lines = []
        for extra in self._data.values():
            chapters = extra["seed"].get("appearance_chapters", [])
            # 현재 챕터 근처에 등장한 인물만 포함 (컨텍스트 절약)
            if chapter_id in chapters or extra["layer"] != CharacterLayer.SEED.value:
                seed = extra["seed"]
                line = f"  {seed['name']} ({seed['role_hint']}): {seed['first_impression']}"
                if extra.get("sprout"):
                    sp = extra["sprout"]
                    line += f" / 말투: {sp['speech_style']}"
                lines.append(line)

        if not lines:
            return ""
        return "【등장 단역 인물】\n" + "\n".join(lines)

    def get_promotion_candidates(self) -> list[dict]:
        """승격 추천 대기 중인 인물 목록 (프론트엔드 알림용)"""
        return [
            v for v in self._data.values()
            if v.get("promotion_suggested")
        ]

    def get_all(self) -> list[dict]:
        return list(self._data.values())

    def get_by_name(self, name: str) -> Optional[dict]:
        return self._data.get(self._key(name))

    def update_relationship(self, name: str, target: str, description: str):
        """인물 관계 업데이트 (챗봇 수정 시 호출)"""
        key = self._key(name)
        if key not in self._data:
            return
        extra = self._data[key]
        if extra.get("sprout"):
            extra["sprout"]["relationships"][target] = description
        self._data[key] = extra
        self._save()
