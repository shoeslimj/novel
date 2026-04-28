"""
인물 관리 라우터 - Claude API로 분석
"""

from fastapi import APIRouter, HTTPException
from models.schemas import CharacterCreate, Character
from services.claude_service import ClaudeService
from services.story_store import StoryStore
import uuid

router = APIRouter()
claude = ClaudeService()
store = StoryStore()


@router.get("/")
def list_characters():
    return store.get_characters()


@router.post("/")
def create_character(char: CharacterCreate):
    """인물 생성 + Claude API로 설정 보완 분석"""
    char_dict = char.model_dump()
    char_dict["id"] = f"char_{uuid.uuid4().hex[:8]}"

    # Claude API: 인물 메타 분석 (본문 없음)
    enrichment = claude.enrich_character(char)
    if enrichment:
        char_dict["ai_analysis"] = enrichment

    return store.upsert_character(char_dict)


@router.put("/{char_id}")
def update_character(char_id: str, char: CharacterCreate):
    existing = store.get_character(char_id)
    if not existing:
        raise HTTPException(status_code=404, detail="인물 없음")
    char_dict = char.model_dump()
    char_dict["id"] = char_id
    return store.upsert_character(char_dict)


@router.patch("/{char_id}/inventory")
def update_inventory(char_id: str, inventory: list[str]):
    """소지품 변경 - 일관성 추적용"""
    store.update_character_inventory(char_id, inventory)
    return {"ok": True, "char_id": char_id, "inventory": inventory}


@router.patch("/{char_id}/state")
def update_state(char_id: str, state: str):
    """현재 상태 메모 업데이트"""
    store.update_character_state(char_id, state)
    return {"ok": True}


@router.get("/{char_id}")
def get_character(char_id: str):
    c = store.get_character(char_id)
    if not c:
        raise HTTPException(status_code=404, detail="인물 없음")
    return c
