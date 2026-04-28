"""
INKFORGE - 소설 대필 시스템
메인 서버 진입점
"""
from __future__ import annotations
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
import uvicorn
import os

from routers import generate, context, characters, worldbuilding, consistency
from routers import extras, guidelines, chatbot, analysis, models  # models 추가
from services.ollama_service import OllamaService
from services.claude_service import ClaudeService
from services.providers.registry import ProviderRegistry

from dotenv import load_dotenv
load_dotenv()

@asynccontextmanager
async def lifespan(app: FastAPI):
    ollama  = OllamaService()
    claude  = ClaudeService()
    registry = ProviderRegistry()

    ollama_ok = await ollama.health_check()
    claude_ok = claude.health_check()
    statuses  = await registry.health_check_all()

    print("\n" + "=" * 50)
    print("  INKFORGE 서버 시작")
    print("=" * 50)
    print(f"  Ollama  : {'연결됨' if ollama_ok else '연결 실패 (ollama serve 필요)'}")
    print(f"  Claude  : {'API 키 확인됨' if claude_ok else 'ANTHROPIC_API_KEY 없음'}")
    gemini_ok = statuses.get("gemini", False)
    print(f"  Gemini  : {'API 키 확인됨' if gemini_ok else 'GEMINI_API_KEY 없음'}")
    print("=" * 50)
    print("  API 문서: http://localhost:8000/docs")
    print("=" * 50 + "\n")

    yield


app = FastAPI(
    title="INKFORGE API",
    description="소설 대필 시스템 - 멀티 AI 제공자 지원",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(generate.router,     prefix="/api/generate",     tags=["소설 생성"])
app.include_router(models.router,       prefix="/api/models",       tags=["모델 선택"])
app.include_router(context.router,      prefix="/api/context",      tags=["컨텍스트"])
app.include_router(characters.router,   prefix="/api/characters",   tags=["인물"])
app.include_router(worldbuilding.router,prefix="/api/world",        tags=["세계관"])
app.include_router(consistency.router,  prefix="/api/consistency",  tags=["일관성 검사"])
app.include_router(extras.router,       prefix="/api/extras",       tags=["엑스트라 인물"])
app.include_router(guidelines.router,   prefix="/api/guidelines",   tags=["가이드라인"])
app.include_router(chatbot.router,      prefix="/api/chatbot",      tags=["챗봇 수정"])
app.include_router(analysis.router,     prefix="/api/analysis",     tags=["원작 분석"])

if os.path.exists("frontend"):
    app.mount("/", StaticFiles(directory="frontend", html=True), name="static")


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "INKFORGE", "version": "2.0.0"}


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
