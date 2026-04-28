"""
routers/extras.py - 엑스트라 인물 라우터
"""
from typing import Optional
from fastapi import APIRouter, HTTPException
from pathlib import Path
from services.extras.manager import ExtraManager

router = APIRouter()
_manager = ExtraManager(Path("data/default"))


@router.get("/")
def list_extras(layer: Optional[str] = None):
    extras = _manager.get_all()
    if layer:
        extras = [e for e in extras if e["layer"] == layer]
    return extras


@router.get("/promotion-candidates")
def get_candidates():
    return _manager.get_promotion_candidates()


@router.get("/{name}")
def get_extra(name: str):
    e = _manager.get_by_name(name)
    if not e:
        raise HTTPException(status_code=404, detail="인물 없음")
    return e


@router.post("/{name}/promote")
def promote_extra(name: str, body: dict):
    result = _manager.promote_to_grown(
        name=name,
        age=body.get("age"),
        appearance=body.get("appearance", ""),
        background=body.get("background", ""),
        abilities=body.get("abilities", []),
        inventory=body.get("inventory", []),
        arc_potential=body.get("arc_potential", ""),
        chapter_id=body.get("chapter_id", "unknown"),
    )
    if not result:
        raise HTTPException(status_code=404, detail="인물 없음")
    return result


@router.patch("/{name}/relation")
def update_relation(name: str, body: dict):
    _manager.update_relationship(name, body["target"], body["description"])
    return {"ok": True}
