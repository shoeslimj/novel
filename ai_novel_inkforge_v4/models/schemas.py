"""
models/schemas.py (provider 필드 추가)
"""
from __future__ import annotations
from pydantic import BaseModel, Field
from typing import Optional, Literal
from enum import Enum


class GenerateRequest(BaseModel):
    """본문 생성 요청"""
    chapter_id: str = Field(..., description="현재 챕터 ID (예: ch07)")
    instruction: str = Field(..., description="작가 지시사항")
    previous_text: Optional[str] = Field(None, description="직전 본문 (이어쓰기용)")
    tone_tags: list[str] = Field(default_factory=list, description="톤 태그")
    length: int = Field(500, ge=100, le=5000, description="생성할 글자 수 목표")

    # ── 제공자 선택 (신규) ──────────────────────
    provider: str = Field(
        "ollama",
        description="AI 제공자: ollama / gemini / claude"
    )
    model: str = Field(
        "llama3:8b",
        description="모델 ID (provider별로 다름, 예: gemini-2.0-flash)"
    )

    # ── 모방 모드 (신규) ────────────────────────
    style_author: Optional[str] = Field(
        None,
        description="모방할 작가 이름 (분석된 프로필이 있어야 함)"
    )


class GenerateStreamChunk(BaseModel):
    chunk: str
    done: bool = False


# ── 인물 ─────────────────────────────────────

class CharacterRole(str, Enum):
    PROTAGONIST = "주인공"
    ANTAGONIST  = "대립자"
    SUPPORT     = "조력자"
    MINOR       = "단역"


class CharacterCreate(BaseModel):
    name: str
    age: Optional[int] = None
    role: CharacterRole = CharacterRole.SUPPORT
    mbti: Optional[str] = None
    appearance: Optional[str] = None
    personality: Optional[str] = None
    background: Optional[str] = None
    abilities: Optional[str] = None
    inventory: list[str] = Field(default_factory=list)
    relationships: dict[str, str] = Field(default_factory=dict)
    notes: Optional[str] = None


class Character(CharacterCreate):
    id: str
    chapter_introduced: Optional[str] = None
    last_seen_chapter: Optional[str] = None


# ── 세계관 ────────────────────────────────────

class WorldEntryType(str, Enum):
    LAW      = "법률/규칙"
    LOCATION = "장소"
    ITEM     = "아이템"
    FACTION  = "세력"
    HISTORY  = "역사"
    MAGIC    = "마법/능력계"
    CULTURE  = "문화/풍습"
    OTHER    = "기타"


class WorldEntryCreate(BaseModel):
    title: str
    entry_type: WorldEntryType
    description: str
    related_chapters: list[str] = Field(default_factory=list)
    related_characters: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class WorldEntry(WorldEntryCreate):
    id: str


# ── 챕터 ──────────────────────────────────────

class ChapterCreate(BaseModel):
    chapter_id: str
    title: str
    summary: Optional[str] = None
    content: Optional[str] = None
    status: Literal["draft", "in_progress", "done"] = "draft"


class Chapter(ChapterCreate):
    word_count: int = 0
    consistency_issues: list[str] = Field(default_factory=list)


# ── 일관성 검사 ───────────────────────────────

class ConsistencyCheckRequest(BaseModel):
    chapter_id: str
    events: list[str] = Field(..., description="사건 요약 목록 (본문 텍스트 아님)")
    character_states: dict[str, str] = Field(default_factory=dict)
    location: Optional[str] = None
    time_of_day: Optional[str] = None


class ConsistencyIssue(BaseModel):
    severity: Literal["warning", "error"]
    character: Optional[str] = None
    description: str
    suggestion: str
    related_chapters: list[str] = Field(default_factory=list)


class ConsistencyCheckResponse(BaseModel):
    issues: list[ConsistencyIssue]
    ok: bool
    summary: str
