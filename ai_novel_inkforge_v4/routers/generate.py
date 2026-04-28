"""
routers/generate.py (provider 선택 기능 추가)

provider + model_id 조합으로 어떤 AI든 소설 생성 가능
기본값은 Ollama (로컬)
"""
from __future__ import annotations
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pathlib import Path
import json

from models.schemas import GenerateRequest
from services.providers.registry import ProviderRegistry
from services.providers.ollama import OllamaProvider
from services.ollama_service import OllamaService, NOVELIST_SYSTEM_PROMPT, build_generation_prompt
from services.story_store import StoryStore
from services.extras.manager import ExtraManager
from services.guidelines.system import GuidelineStore

router    = APIRouter()
registry  = ProviderRegistry()
ollama_svc = OllamaService()   # 요약/헬스체크 등 기존 기능 유지
store     = StoryStore()
_extras   = ExtraManager(Path("data/default"))
_guidelines = GuidelineStore(Path("data/default"))


@router.post("/stream")
async def generate_stream(req: GenerateRequest):
    """
    소설 본문 스트리밍 생성

    provider 필드로 어떤 AI를 쓸지 선택:
      - "ollama"  → 로컬 LLM (기본값, 검열 없음)
      - "gemini"  → Google Gemini (무료 티어)
      - "claude"  → Claude Haiku/Sonnet
    """
    provider = registry.get(req.provider)
    if not provider:
        raise HTTPException(status_code=400, detail=f"지원하지 않는 provider: {req.provider}")

    # Ollama는 연결 확인 필요
    if req.provider == "ollama":
        if not await provider.health_check():
            raise HTTPException(
                status_code=503,
                detail="Ollama 연결 실패. 'ollama serve' 실행 후 다시 시도하세요."
            )
    else:
        if not await provider.health_check():
            raise HTTPException(
                status_code=503,
                detail=f"{req.provider} API 연결 실패. API 키를 확인하세요."
            )

    # 컨텍스트 구성 (제공자 무관하게 동일)
    context = store.get_generation_context(req.chapter_id)
    extra_context = _extras.get_context_for_generation(req.chapter_id)
    if extra_context:
        context["extra_characters"] = extra_context

    guidelines = _guidelines.load()

    # 문체 프로필 확인 (모방 모드)
    system_prompt = NOVELIST_SYSTEM_PROMPT
    style_author  = req.style_author
    if style_author:
        from services.analysis.style_profiler import StyleProfiler
        profiler = StyleProfiler(Path("data/default"))
        profile  = profiler.load(style_author)
        if profile:
            system_prompt = profiler.build_imitation_system_prompt(profile)

    user_prompt = build_generation_prompt(req, context)

    async def event_stream():
        generated_chunks = []
        try:
            async for chunk in provider.generate_stream(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model_id=req.model,
                max_tokens=req.length * 3,
                temperature=0.85,
            ):
                generated_chunks.append(chunk)
                data = json.dumps({"chunk": chunk, "done": False}, ensure_ascii=False)
                yield f"data: {data}\n\n"

            full_text = "".join(generated_chunks)
            store.append_chapter_content(req.chapter_id, full_text)
            yield f"data: {json.dumps({'done': True, 'saved': True, 'provider': req.provider}, ensure_ascii=False)}\n\n"

            # 후처리: 엑스트라 자동감지 (제공자 무관)
            protagonist_names = {c["name"] for c in store.get_characters()}
            new_extras = await _extras.process_generated_text(
                text=full_text,
                chapter_id=req.chapter_id,
                ollama_service=ollama_svc,
                guidelines=guidelines.to_dict(),
                protagonist_names=protagonist_names,
                world_atmosphere=guidelines.world.to_prompt_text(),
            )
            if new_extras:
                payload = json.dumps(
                    {"new_extras": new_extras, "done": True},
                    ensure_ascii=False, default=str
                )
                yield f"data: {payload}\n\n"

        except Exception as e:
            yield f"data: {json.dumps({'error': str(e), 'done': True}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/once")
async def generate_once(req: GenerateRequest):
    """비스트리밍 생성"""
    provider = registry.get(req.provider)
    if not provider:
        raise HTTPException(status_code=400, detail=f"지원하지 않는 provider: {req.provider}")

    context = store.get_generation_context(req.chapter_id)
    extra_context = _extras.get_context_for_generation(req.chapter_id)
    if extra_context:
        context["extra_characters"] = extra_context

    system_prompt = NOVELIST_SYSTEM_PROMPT
    if req.style_author:
        from services.analysis.style_profiler import StyleProfiler
        profiler = StyleProfiler(Path("data/default"))
        profile  = profiler.load(req.style_author)
        if profile:
            system_prompt = profiler.build_imitation_system_prompt(profile)

    user_prompt = build_generation_prompt(req, context)
    text = await provider.generate_once(
        system_prompt, user_prompt, req.model, req.length * 3
    )
    store.append_chapter_content(req.chapter_id, text)

    return {
        "text": text,
        "length": len(text),
        "chapter_id": req.chapter_id,
        "provider": req.provider,
        "model": req.model,
    }


@router.get("/models")
async def list_models():
    """사용 가능한 모델 목록 (간단 버전, 상세는 /api/models/ 사용)"""
    return registry.all_models()


@router.post("/summarize/{chapter_id}")
async def summarize_chapter(chapter_id: str, model: str = "llama3:8b"):
    chapter = store.get_chapter(chapter_id)
    if not chapter or not chapter.get("content"):
        raise HTTPException(status_code=404, detail="챕터 본문 없음")
    summary = await ollama_svc.summarize_chapter(chapter["content"], model)
    chapter["summary"] = summary
    store.upsert_chapter(chapter)
    return {"chapter_id": chapter_id, "summary": summary}
