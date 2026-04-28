"""
services/analysis/pipeline.py

전체 분석 파이프라인 오케스트레이터

진행 상황을 SSE로 실시간 스트리밍:
  data: {"stage": "parsing", "progress": 5, "message": "파일 읽는 중..."}
  data: {"stage": "chunks", "progress": 30, "current": 5, "total": 23, "message": "청크 분석 중..."}
  data: {"stage": "integrating", "progress": 85, "message": "결과 통합 중..."}
  data: {"stage": "done", "progress": 100, "result": {...}}
  data: {"stage": "error", "message": "..."}
"""

from __future__ import annotations
import json
from pathlib import Path
from typing import AsyncGenerator

from services.analysis.file_parser import parse_file, split_into_chunks
from services.analysis.chunk_analyzer import analyze_chunk, should_analyze_style
from services.analysis.integrator import Integrator
from services.analysis.style_profiler import StyleProfiler
from services.story_store import StoryStore
from services.extras.manager import ExtraManager


class AnalysisPipeline:

    def __init__(self, project_dir: Path):
        self.project_dir  = project_dir
        self.integrator   = Integrator()
        self.profiler     = StyleProfiler(project_dir)
        self.store        = StoryStore()
        self.extras       = ExtraManager(project_dir)

    async def run(
        self,
        file_path: Path,
        author_name: str,
        model: str = "llama3:8b",
        mode: str = "both",   # "style_only" | "world_only" | "both"
    ) -> AsyncGenerator[str, None]:
        """
        전체 분석 파이프라인 - SSE 제너레이터

        각 단계마다 진행 이벤트를 yield
        완료 시 최종 결과 이벤트 yield
        """

        def _sse(data: dict) -> str:
            return f"data: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"

        try:
            # ── 1단계: 파일 파싱 ──────────────────────────
            yield _sse({"stage": "parsing", "progress": 2,
                        "message": f"파일 읽는 중: {file_path.name}"})

            parsed = parse_file(file_path)
            total_chars = parsed["total_chars"]
            raw_text    = parsed["raw_text"]

            yield _sse({"stage": "parsing", "progress": 5,
                        "message": f"파일 읽기 완료 ({total_chars:,}자)",
                        "total_chars": total_chars,
                        "chapters_detected": len(parsed["chapter_boundaries"])})

            # ── 2단계: 청크 분할 ─────────────────────────
            chunks = split_into_chunks(raw_text, chunk_size=4000, overlap=300)
            total_chunks = len(chunks)

            yield _sse({"stage": "splitting", "progress": 8,
                        "message": f"청크 분할 완료 ({total_chunks}개 청크)",
                        "total_chunks": total_chunks})

            # ── 3단계: 청크별 Ollama 분석 ────────────────
            chunk_results = []
            for i, chunk in enumerate(chunks):
                progress = 8 + int(72 * (i / total_chunks))  # 8% ~ 80%
                analyze_style = should_analyze_style(i, total_chunks)

                yield _sse({
                    "stage": "analyzing",
                    "progress": progress,
                    "current": i + 1,
                    "total": total_chunks,
                    "message": f"청크 분석 중 ({i+1}/{total_chunks})"
                              + (" [문체 포함]" if analyze_style else ""),
                })

                result = await analyze_chunk(chunk, model=model, analyze_style=analyze_style)
                chunk_results.append(result)

                # 중간 발견 인물 실시간 알림 (새 인물 감지 시)
                new_chars = []
                for char_data in result.get("characters", []):
                    if char_data.get("name"):
                        new_chars.append(char_data["name"])

                if new_chars:
                    yield _sse({
                        "stage": "analyzing",
                        "progress": progress,
                        "new_characters_found": new_chars,
                        "message": f"인물 감지: {', '.join(new_chars[:3])}{'...' if len(new_chars) > 3 else ''}",
                    })

            yield _sse({"stage": "analyzed", "progress": 80,
                        "message": f"청크 분석 완료. 통합 중..."})

            # ── 4단계: 통합 분석 (Claude API) ────────────
            yield _sse({"stage": "integrating", "progress": 83,
                        "message": "인물 통합 중 (중복 병합)..."})

            merged_characters = self.integrator.merge_characters(chunk_results)

            yield _sse({"stage": "integrating", "progress": 86,
                        "message": f"인물 {len(merged_characters)}명 통합 완료. 세계관 정리 중..."})

            merged_world = self.integrator.merge_world(chunk_results)

            yield _sse({"stage": "integrating", "progress": 89,
                        "message": "문체 프로필 생성 중..."})

            style_profile = self.integrator.build_style_profile(chunk_results, author_name)

            # ── 5단계: 이어쓰기 스냅샷 생성 ──────────────
            text_tail = raw_text[-2000:]  # 마지막 2000자 (로컬 전용)
            continuation_snapshot = self.integrator.build_continuation_snapshot(
                chunk_results, merged_characters, text_tail
            )

            yield _sse({"stage": "integrating", "progress": 92,
                        "message": "프로필 저장 중..."})

            # ── 6단계: 저장 ───────────────────────────────
            # 문체 프로필 저장
            saved_profile = self.profiler.save(
                style_profile,
                source_works=[file_path.name],
            )

            # StoryStore에 세계관/인물 저장 (mode에 따라)
            import uuid
            if mode in ("world_only", "both"):
                for loc in merged_world.get("locations", []):
                    self.store.upsert_world_entry({
                        "id": f"world_{uuid.uuid4().hex[:8]}",
                        "title": loc["name"],
                        "entry_type": "장소",
                        "description": loc["description"],
                        "tags": ["원작추출", author_name],
                        "related_chapters": [],
                        "related_characters": [],
                    })

                for rule in merged_world.get("rules_and_systems", []):
                    self.store.upsert_world_entry({
                        "id": f"world_{uuid.uuid4().hex[:8]}",
                        "title": rule["title"],
                        "entry_type": "법률/규칙",
                        "description": rule["description"],
                        "tags": ["원작추출", author_name],
                        "related_chapters": [],
                        "related_characters": [],
                    })

                for char in merged_characters:
                    self.store.upsert_character({
                        "id": f"char_{uuid.uuid4().hex[:8]}",
                        "name": char["name"],
                        "role": "support",
                        "aliases": char.get("aliases", []),
                        "personality": ", ".join(char.get("traits", [])),
                        "inventory": char.get("notable_items", []),
                        "relationships": char.get("relationships", {}),
                        "source": "원작추출",
                        "author": author_name,
                    })

            # 이어쓰기 스냅샷 저장 (로컬 전용)
            snapshot_path = self.project_dir / f"continuation_{author_name}.json"
            snapshot_path.write_text(
                json.dumps({
                    "author": author_name,
                    "snapshot": continuation_snapshot,
                    "unresolved_foreshadowing": merged_world.get("unresolved_foreshadowing", []),
                }, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            yield _sse({"stage": "saving", "progress": 97,
                        "message": "저장 완료. 마무리 중..."})

            # ── 완료 ──────────────────────────────────────
            final_result = {
                "stage": "done",
                "progress": 100,
                "message": "분석 완료!",
                "summary": {
                    "author_name": author_name,
                    "total_chars": total_chars,
                    "chunks_analyzed": total_chunks,
                    "characters_found": len(merged_characters),
                    "locations_found": len(merged_world.get("locations", [])),
                    "rules_found": len(merged_world.get("rules_and_systems", [])),
                    "unresolved_foreshadowing": len(merged_world.get("unresolved_foreshadowing", [])),
                    "style_samples": style_profile.get("samples_analyzed", 0),
                },
                "characters": [c["name"] for c in merged_characters],
                "style_profile": saved_profile,
                "unresolved_foreshadowing": merged_world.get("unresolved_foreshadowing", []),
                "mode_selected": None,  # 프론트엔드에서 선택
            }
            yield _sse(final_result)

        except Exception as e:
            yield _sse({
                "stage": "error",
                "progress": 0,
                "message": f"분석 실패: {str(e)}",
                "error": str(e),
            })
