from __future__ import annotations
"""
컨텍스트 스토어 - 소설 프로젝트 상태 관리

from typing import Optional
JSON 파일 기반 영속 저장소
(추후 SQLite로 교체 가능)
"""

import json
import os
from pathlib import Path
from datetime import datetime
from models.schemas import Character, WorldEntry, Chapter


DATA_DIR = Path("data")


class StoryStore:
    """소설 프로젝트 전체 상태 관리"""

    def __init__(self, project_id: str = "default"):
        self.project_dir = DATA_DIR / project_id
        self.project_dir.mkdir(parents=True, exist_ok=True)

        self._characters_file = self.project_dir / "characters.json"
        self._world_file = self.project_dir / "world.json"
        self._chapters_file = self.project_dir / "chapters.json"
        self._meta_file = self.project_dir / "meta.json"

        self._init_files()

    def _init_files(self):
        for f in [self._characters_file, self._world_file, self._chapters_file]:
            if not f.exists():
                f.write_text("[]", encoding="utf-8")
        if not self._meta_file.exists():
            self._meta_file.write_text(
                json.dumps({
                    "created_at": datetime.now().isoformat(),
                    "title": "새 소설",
                    "genre": "",
                    "current_chapter": "ch01",
                }, ensure_ascii=False),
                encoding="utf-8",
            )

    def _load(self, path: Path) -> list:
        return json.loads(path.read_text(encoding="utf-8"))

    def _save(self, path: Path, data: list):
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # ── 인물 ──────────────────────────────────

    def get_characters(self) -> list[dict]:
        return self._load(self._characters_file)

    def get_character(self, char_id: str) -> Optional[dict]:
        return next((c for c in self.get_characters() if c["id"] == char_id), None)

    def upsert_character(self, char: dict) -> dict:
        chars = self.get_characters()
        idx = next((i for i, c in enumerate(chars) if c["id"] == char["id"]), None)
        char["updated_at"] = datetime.now().isoformat()
        if idx is not None:
            chars[idx] = char
        else:
            char["created_at"] = datetime.now().isoformat()
            chars.append(char)
        self._save(self._characters_file, chars)
        return char

    def update_character_inventory(self, char_id: str, inventory: list[str]):
        """소지품 변경 추적 (일관성 검사용)"""
        chars = self.get_characters()
        for c in chars:
            if c["id"] == char_id:
                c["inventory"] = inventory
                c["updated_at"] = datetime.now().isoformat()
                break
        self._save(self._characters_file, chars)

    def update_character_state(self, char_id: str, state_note: str):
        """현재 상태 메모 업데이트"""
        chars = self.get_characters()
        for c in chars:
            if c["id"] == char_id:
                c["current_state"] = state_note
                c["updated_at"] = datetime.now().isoformat()
                break
        self._save(self._characters_file, chars)

    # ── 세계관 ────────────────────────────────

    def get_world_entries(self, entry_type: Optional[str] = None) -> list[dict]:
        entries = self._load(self._world_file)
        if entry_type:
            return [e for e in entries if e.get("entry_type") == entry_type]
        return entries

    def upsert_world_entry(self, entry: dict) -> dict:
        entries = self.get_world_entries()
        idx = next((i for i, e in enumerate(entries) if e["id"] == entry["id"]), None)
        entry["updated_at"] = datetime.now().isoformat()
        if idx is not None:
            entries[idx] = entry
        else:
            entry["created_at"] = datetime.now().isoformat()
            entries.append(entry)
        self._save(self._world_file, entries)
        return entry

    def search_world(self, keyword: str) -> list[dict]:
        """세계관 키워드 검색"""
        kw = keyword.lower()
        return [
            e for e in self.get_world_entries()
            if kw in e.get("title", "").lower()
            or kw in e.get("description", "").lower()
            or kw in " ".join(e.get("tags", [])).lower()
        ]

    # ── 챕터 ──────────────────────────────────

    def get_chapters(self) -> list[dict]:
        return self._load(self._chapters_file)

    def get_chapter(self, chapter_id: str) -> Optional[dict]:
        return next((c for c in self.get_chapters() if c["chapter_id"] == chapter_id), None)

    def upsert_chapter(self, chapter: dict) -> dict:
        chapters = self.get_chapters()
        idx = next((i for i, c in enumerate(chapters) if c["chapter_id"] == chapter["chapter_id"]), None)
        chapter["updated_at"] = datetime.now().isoformat()
        if "content" in chapter:
            chapter["word_count"] = len(chapter["content"])
        if idx is not None:
            chapters[idx] = chapter
        else:
            chapter["created_at"] = datetime.now().isoformat()
            chapters.append(chapter)
        self._save(self._chapters_file, chapters)
        return chapter

    def append_chapter_content(self, chapter_id: str, new_text: str) -> dict:
        """챕터에 텍스트 추가"""
        chapter = self.get_chapter(chapter_id) or {
            "chapter_id": chapter_id,
            "title": f"챕터 {chapter_id}",
            "content": "",
            "status": "in_progress",
        }
        chapter["content"] = (chapter.get("content") or "") + new_text
        chapter["word_count"] = len(chapter["content"])
        return self.upsert_chapter(chapter)

    # ── 컨텍스트 스냅샷 (Ollama 프롬프트용) ──

    def get_generation_context(self, chapter_id: str) -> dict:
        """
        Ollama 본문 생성에 필요한 컨텍스트 구성
        - 인물 현재 상태 요약
        - 관련 세계관 규칙
        - 현재 챕터 위치 정보
        """
        chapter = self.get_chapter(chapter_id) or {}
        characters = self.get_characters()

        # 활성 인물들 상태
        active_chars = {}
        for c in characters:
            name = c.get("name", "")
            state_parts = []
            if c.get("inventory"):
                state_parts.append(f"소지품: {', '.join(c['inventory'])}")
            if c.get("current_state"):
                state_parts.append(c["current_state"])
            active_chars[name] = " / ".join(state_parts) if state_parts else "상태 미기록"

        # 세계관 규칙 (중요도 상위)
        world_rules = [
            e["description"][:80]  # 토큰 절약
            for e in self.get_world_entries("법률/규칙")[:5]
        ]

        return {
            "chapter_id": chapter_id,
            "active_characters": active_chars,
            "location": chapter.get("current_location"),
            "time_of_day": chapter.get("time_of_day"),
            "world_rules": world_rules,
        }

    # ── 메타 정보 ─────────────────────────────

    def get_meta(self) -> dict:
        return json.loads(self._meta_file.read_text(encoding="utf-8"))

    def update_meta(self, updates: dict) -> dict:
        meta = self.get_meta()
        meta.update(updates)
        self._meta_file.write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return meta

    def get_chapters_meta_summary(self) -> list[dict]:
        """Claude API 전송용: 챕터 메타 요약 (본문 제외)"""
        return [
            {
                "chapter_id": c["chapter_id"],
                "title": c.get("title", ""),
                "summary": c.get("summary", ""),
                "character_states": c.get("character_states_snapshot", {}),
                "events": c.get("events", []),
            }
            for c in self.get_chapters()
            if "content" not in c  # content 키 제거 보장
            or True  # content는 아래서 제외
        ]
