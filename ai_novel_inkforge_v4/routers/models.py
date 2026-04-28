"""
routers/models.py

모델 선택 라우터

엔드포인트:
  GET  /api/models/           전체 모델 목록 (설명/강점/비용 포함)
  GET  /api/models/status     각 제공자 연결 상태
  GET  /api/models/gemini/available  Gemini API로 실제 모델 목록 조회
"""
from __future__ import annotations
from fastapi import APIRouter
from services.providers.registry import ProviderRegistry
from services.providers.gemini import GeminiProvider

router = APIRouter()
_registry = ProviderRegistry()
_gemini   = GeminiProvider()


@router.get("/")
def list_all_models():
    """
    전체 모델 목록 반환 - UI 모델 선택 드롭다운용

    반환 예시:
    [
      {
        "provider": "gemini",
        "model_id": "gemini-2.0-flash",
        "display_name": "Gemini 2.0 Flash",
        "description": "Google 최신 고속 모델...",
        "strengths": ["무료 티어", "빠름", ...],
        "censorship": "중간",
        "speed": "매우 빠름",
        "cost": "무료(한도 내)",
        "available": true,
        "free_tier": true
      },
      ...
    ]
    """
    return _registry.all_models()


@router.get("/status")
async def check_status():
    """
    각 제공자 연결 상태 확인

    반환 예시:
    {
      "ollama": true,
      "gemini": false,
      "claude": true
    }
    """
    return await _registry.health_check_all()


@router.get("/gemini/available")
async def gemini_available_models():
    """
    Gemini API로 실제 사용 가능한 모델 목록 직접 조회
    API 키가 있어야 작동

    브라우저로도 확인 가능:
    https://generativelanguage.googleapis.com/v1beta/models?key=YOUR_KEY
    """
    models = await _gemini.fetch_available_models()
    if not models:
        return {
            "error": "모델 목록 조회 실패. GEMINI_API_KEY를 확인하세요.",
            "tip": "https://aistudio.google.com/app/apikey 에서 키 발급 가능",
            "models": [],
        }
    return {"models": models, "count": len(models)}


@router.get("/ollama/installed")
async def ollama_installed_models():
    """현재 설치된 Ollama 모델 목록"""
    from services.providers.ollama import OllamaProvider
    provider = OllamaProvider()
    models = await provider.fetch_installed_models()
    return {"models": models, "count": len(models)}
