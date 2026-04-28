"""
services/providers/base.py

모든 AI 제공자가 구현해야 하는 공통 인터페이스

새 API 추가 시 이 클래스를 상속받아 구현하면 됨
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from typing import AsyncGenerator
from dataclasses import dataclass


@dataclass
class ModelInfo:
    """모델 정보 - UI 표시용"""
    provider: str           # "ollama" | "gemini" | "claude" | "openai"
    model_id: str           # 실제 API 호출 시 사용하는 모델명
    display_name: str       # UI에 표시되는 이름
    description: str        # 한 줄 설명
    strengths: list[str]    # 강점 목록
    censorship: str         # "없음" | "낮음" | "중간" | "높음"
    speed: str              # "매우 빠름" | "빠름" | "보통" | "느림"
    cost: str               # "무료" | "저렴" | "보통" | "비쌈"
    available: bool = False # 현재 사용 가능 여부 (API 키 있는지)
    free_tier: bool = False # 무료 티어 존재 여부


class BaseProvider(ABC):
    """AI 제공자 공통 인터페이스"""

    @abstractmethod
    async def health_check(self) -> bool:
        """API 연결 가능 여부 확인"""
        pass

    @abstractmethod
    async def generate_stream(
        self,
        system_prompt: str,
        user_prompt: str,
        model_id: str,
        max_tokens: int = 2000,
        temperature: float = 0.85,
    ) -> AsyncGenerator[str, None]:
        """스트리밍 텍스트 생성 - yield 방식으로 토큰 반환"""
        pass

    @abstractmethod
    async def generate_once(
        self,
        system_prompt: str,
        user_prompt: str,
        model_id: str,
        max_tokens: int = 2000,
        temperature: float = 0.85,
    ) -> str:
        """단발 텍스트 생성"""
        pass

    @abstractmethod
    def list_models(self) -> list[ModelInfo]:
        """이 제공자가 지원하는 모델 목록"""
        pass
