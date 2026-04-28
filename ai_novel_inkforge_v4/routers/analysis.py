"""
routers/analysis.py

원작 분석 라우터

엔드포인트:
  POST /api/analysis/upload          파일 업로드
  POST /api/analysis/run             분석 파이프라인 실행 (SSE)
  GET  /api/analysis/profiles        저장된 문체 프로필 목록
  GET  /api/analysis/profiles/{name} 특정 프로필 조회
  POST /api/analysis/mode            분석 완료 후 모드 선택 (이어쓰기/모방)
  GET  /api/analysis/continuation/{name}  이어쓰기 스냅샷 조회
"""

from fastapi import APIRouter, UploadFile, File, HTTPException
from fastapi.responses import StreamingResponse
from pathlib import Path
import json, shutil, uuid

from services.analysis.pipeline import AnalysisPipeline
from services.analysis.style_profiler import StyleProfiler

router = APIRouter()

UPLOAD_DIR   = Path("data/uploads")
PROJECT_DIR  = Path("data/default")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

_pipeline = AnalysisPipeline(PROJECT_DIR)
_profiler = StyleProfiler(PROJECT_DIR)


@router.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    """
    원작 파일 업로드 (txt / docx / epub)
    업로드 후 반환된 file_id로 분석 실행
    """
    suffix = Path(file.filename).suffix.lower()
    if suffix not in (".txt", ".docx", ".epub"):
        raise HTTPException(status_code=400, detail="txt, docx, epub 파일만 지원합니다")

    file_id = uuid.uuid4().hex[:12]
    save_path = UPLOAD_DIR / f"{file_id}{suffix}"

    with open(save_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    file_size = save_path.stat().st_size
    return {
        "file_id": file_id,
        "filename": file.filename,
        "suffix": suffix,
        "size_bytes": file_size,
        "size_mb": round(file_size / 1024 / 1024, 2),
    }


@router.post("/run")
async def run_analysis(body: dict):
    """
    분석 파이프라인 실행 - SSE 스트리밍

    Request:
    {
        "file_id": "abc123",
        "author_name": "작가 이름 (사용자 지정)",
        "model": "llama3:8b",
        "mode": "both"   // "style_only" | "world_only" | "both"
    }

    Response: SSE 스트림
      data: {"stage": "parsing", "progress": 5, "message": "..."}
      ...
      data: {"stage": "done", "progress": 100, "summary": {...}}
    """
    file_id     = body.get("file_id", "")
    author_name = body.get("author_name", "알 수 없는 작가")
    model       = body.get("model", "llama3:8b")
    mode        = body.get("mode", "both")

    # 업로드된 파일 찾기
    matched = list(UPLOAD_DIR.glob(f"{file_id}.*"))
    if not matched:
        raise HTTPException(status_code=404, detail="파일을 찾을 수 없습니다. 먼저 업로드해주세요.")

    file_path = matched[0]

    return StreamingResponse(
        _pipeline.run(file_path, author_name, model=model, mode=mode),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/profiles")
def list_profiles():
    """저장된 문체 프로필 목록"""
    return _profiler.list_profiles()


@router.get("/profiles/{author_name}")
def get_profile(author_name: str):
    profile = _profiler.load(author_name)
    if not profile:
        raise HTTPException(status_code=404, detail="프로필 없음")
    return profile


@router.post("/mode")
async def select_mode(body: dict):
    """
    분석 완료 후 사용 모드 선택

    Request:
    {
        "author_name": "작가명",
        "mode": "continuation" | "imitation",
        "new_project_title": "새 소설 제목 (모방 모드 시)"
    }
    """
    author_name = body.get("author_name", "")
    mode        = body.get("mode", "")

    profile = _profiler.load(author_name)
    if not profile:
        raise HTTPException(status_code=404, detail="문체 프로필 없음. 분석을 먼저 실행하세요.")

    if mode == "continuation":
        # 이어쓰기: 스냅샷 확인
        snapshot_path = PROJECT_DIR / f"continuation_{author_name}.json"
        if not snapshot_path.exists():
            raise HTTPException(status_code=404, detail="이어쓰기 스냅샷 없음")

        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        return {
            "mode": "continuation",
            "author_name": author_name,
            "message": f"이어쓰기 모드 준비됨. 원작 마지막 장면 이후부터 생성합니다.",
            "unresolved_foreshadowing": snapshot.get("unresolved_foreshadowing", []),
            "last_known_states": snapshot.get("snapshot", {}).get("last_known_states", {}),
            "style_profile_loaded": True,
        }

    elif mode == "imitation":
        # 모방: 새 프로젝트에 문체 프로필 연결
        title = body.get("new_project_title", f"{author_name} 스타일 새 작품")
        return {
            "mode": "imitation",
            "author_name": author_name,
            "project_title": title,
            "message": f"{author_name}의 문체 프로필이 로드됐습니다. "
                       f"새 세계관과 인물을 설정하거나, 원작 세계관을 그대로 쓸 수 있습니다.",
            "style_profile": profile,
            "style_prompt_preview": _profiler.build_generation_prompt_injection(profile)[:300] + "...",
        }

    else:
        raise HTTPException(status_code=400, detail="mode는 'continuation' 또는 'imitation'이어야 합니다")


@router.get("/continuation/{author_name}")
def get_continuation_snapshot(author_name: str):
    """이어쓰기 스냅샷 조회"""
    path = PROJECT_DIR / f"continuation_{author_name}.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="스냅샷 없음")
    return json.loads(path.read_text(encoding="utf-8"))
