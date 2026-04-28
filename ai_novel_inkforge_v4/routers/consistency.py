"""일관성 검사 라우터 - Claude API 사용"""

from fastapi import APIRouter
from models.schemas import ConsistencyCheckRequest
from services.claude_service import ClaudeService
from services.story_store import StoryStore

router = APIRouter()
claude = ClaudeService()
store = StoryStore()


@router.post("/check")
def check_consistency(req: ConsistencyCheckRequest):
    """
    챕터 간 일관성 검사

    Claude API에 전송되는 것:
    ✓ 사건 요약 (예: "카인이 단검을 잃음")
    ✓ 인물 상태 (예: {"카인": "단검 1자루, 부상 없음"})
    ✗ 소설 본문 텍스트 (절대 전송 안 됨)
    """
    history = store.get_chapters_meta_summary()
    return claude.check_consistency(req, history)


@router.get("/plot-analysis")
def analyze_plot():
    """전체 플롯 구조 분석"""
    chapters_meta = store.get_chapters_meta_summary()
    return claude.analyze_plot_structure(chapters_meta)


@router.post("/quick-check/{chapter_id}")
def quick_check(chapter_id: str):
    """챕터 저장 후 자동 일관성 검사용"""
    chapter = store.get_chapter(chapter_id)
    if not chapter:
        return {"ok": True, "issues": [], "summary": "챕터 없음"}

    req = ConsistencyCheckRequest(
        chapter_id=chapter_id,
        events=chapter.get("events", []),
        character_states=chapter.get("character_states_snapshot", {}),
        location=chapter.get("current_location"),
        time_of_day=chapter.get("time_of_day"),
    )

    history = store.get_chapters_meta_summary()
    return claude.check_consistency(req, history)
