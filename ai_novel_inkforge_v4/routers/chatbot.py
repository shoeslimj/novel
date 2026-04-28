"""
routers/chatbot.py - 챗봇 수정 인터페이스 라우터
"""
from fastapi import APIRouter
from pathlib import Path
from services.chatbot.interface import ChatbotInterface
from services.story_store import StoryStore
from services.extras.manager import ExtraManager
from services.guidelines.system import GuidelineStore

router = APIRouter()
_project_dir  = Path("data/default")
_store        = StoryStore()
_extras       = ExtraManager(_project_dir)
_guidelines   = GuidelineStore(_project_dir)
_chatbot      = ChatbotInterface(_project_dir, _store, _extras, _guidelines)


@router.post("/")
async def handle_command(body: dict):
    """
    작가 자연어 명령 처리

    Request: { "command": "카인이랑 술집 주인 관계를 적대적으로 바꿔줘" }

    Response:
    {
        "success": true,
        "intent": "modify_relation",
        "changes": [...],
        "warnings": ["3챕터에서 이미 친근하게 묘사된 장면이 있어요"],
        "message": "관계를 적대적으로 수정했어요. ..."
    }
    """
    command = body.get("command", "").strip()
    if not command:
        return {"success": False, "message": "명령을 입력해주세요."}
    return await _chatbot.handle(command)


@router.get("/history")
def get_history():
    """수정 히스토리 (향후 undo 기능용)"""
    history_file = _project_dir / "chatbot_history.json"
    if not history_file.exists():
        return []
    import json
    return json.loads(history_file.read_text(encoding="utf-8"))
