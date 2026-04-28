"""세계관 관리 라우터"""

from fastapi import APIRouter
from typing import Optional
from models.schemas import WorldEntryCreate
from services.claude_service import ClaudeService
from services.story_store import StoryStore
import uuid

router = APIRouter()
claude = ClaudeService()
store = StoryStore()


@router.get("/")
def list_entries(entry_type: Optional[str] = None):
    return store.get_world_entries(entry_type)


@router.post("/")
def create_entry(entry: WorldEntryCreate):
    """세계관 항목 추가 + Claude API 충돌 분석"""
    entry_dict = entry.model_dump()
    entry_dict["id"] = f"world_{uuid.uuid4().hex[:8]}"

    existing = store.get_world_entries()
    analysis = claude.analyze_world_entry(entry, existing)
    if analysis:
        entry_dict["ai_analysis"] = analysis

    return store.upsert_world_entry(entry_dict)


@router.get("/search")
def search(q: str):
    return store.search_world(q)
