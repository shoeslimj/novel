"""
routers/guidelines.py - 가이드라인 시스템 라우터
"""
from fastapi import APIRouter
from pathlib import Path
from services.guidelines.system import GuidelineStore

router = APIRouter()
_store = GuidelineStore(Path("data/default"))


@router.get("/")
def get_guidelines():
    return _store.load().to_dict()


@router.post("/sliders")
def update_from_sliders(values: dict):
    """
    슬라이더 값으로 가이드라인 업데이트
    {
        "social_hierarchy": 80,
        "danger_level": 60,
        "variance_intensity": 25
    }
    """
    gs = _store.update_from_sliders(values)
    return gs.to_dict()


@router.post("/description")
def update_description(body: dict):
    """자연어 세계관 설명 업데이트"""
    gs = _store.update_from_natural_language(body["text"])
    return gs.to_dict()


@router.post("/occupations")
def add_occupation(body: dict):
    """커스텀 직업군 추가"""
    gs = _store.add_custom_occupation(body["name"], body["template"])
    return gs.to_dict()


@router.get("/occupations")
def list_occupations():
    gs = _store.load()
    return {
        "default": gs.occupation_templates,
        "custom": gs.custom_occupations,
    }
