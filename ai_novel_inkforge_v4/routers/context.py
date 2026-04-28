"""컨텍스트(챕터) 관리 라우터"""

from fastapi import APIRouter, HTTPException
from typing import Optional
from models.schemas import ChapterCreate
from services.story_store import StoryStore

router = APIRouter()
store = StoryStore()


@router.get("/chapters")
def list_chapters():
    # 본문 제외하고 반환 (용량 절약)
    chapters = store.get_chapters()
    return [
        {k: v for k, v in c.items() if k != "content"}
        for c in chapters
    ]


@router.post("/chapters")
def create_chapter(chapter: ChapterCreate):
    chapter_dict = chapter.model_dump()
    return store.upsert_chapter(chapter_dict)


@router.get("/chapters/{chapter_id}")
def get_chapter(chapter_id: str):
    c = store.get_chapter(chapter_id)
    if not c:
        raise HTTPException(status_code=404, detail="챕터 없음")
    return c


@router.get("/chapters/{chapter_id}/context")
def get_generation_context(chapter_id: str):
    """Ollama 생성용 컨텍스트 스냅샷"""
    return store.get_generation_context(chapter_id)


@router.patch("/chapters/{chapter_id}/location")
def update_location(chapter_id: str, location: str, time_of_day: Optional[str] = None):
    chapter = store.get_chapter(chapter_id) or {"chapter_id": chapter_id, "title": chapter_id}
    chapter["current_location"] = location
    if time_of_day:
        chapter["time_of_day"] = time_of_day
    return store.upsert_chapter(chapter)


@router.get("/meta")
def get_meta():
    return store.get_meta()


@router.patch("/meta")
def update_meta(updates: dict):
    return store.update_meta(updates)
