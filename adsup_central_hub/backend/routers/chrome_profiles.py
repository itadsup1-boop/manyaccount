"""Admin-only Chrome profile management API."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from adsup_central_hub.backend.core.auth_service import require_admin_user
from adsup_central_hub.backend.core.deps import PROJECT_ROOT
from adsup_central_hub.backend.services.chrome_profile_manager import ChromeProfileManager

router = APIRouter(prefix="/api/system/chrome-profiles", tags=["chrome-profiles"])
manager = ChromeProfileManager(PROJECT_ROOT)


class OpenPayload(BaseModel):
    source_id: str
    profile_name: str


class ClonePayload(OpenPayload):
    target_channel: str


def _actor(request: Request) -> str:
    user = require_admin_user(request)
    return str(user.get("username") or "admin")


def _translate_error(exc: Exception) -> HTTPException:
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, FileExistsError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, RuntimeError):
        return HTTPException(status_code=423, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


@router.get("")
def list_chrome_profiles(request: Request):
    _actor(request)
    return manager.list_profiles()


@router.post("/open")
def open_chrome_profile(payload: OpenPayload, request: Request):
    actor = _actor(request)
    try:
        return manager.open_profile(payload.source_id, payload.profile_name, actor)
    except Exception as exc:
        raise _translate_error(exc) from exc


@router.post("/clone")
def clone_chrome_profile(payload: ClonePayload, request: Request):
    actor = _actor(request)
    try:
        return manager.clone_profile(payload.source_id, payload.profile_name, payload.target_channel, actor)
    except Exception as exc:
        raise _translate_error(exc) from exc


@router.delete("/{source_id}/{profile_name}")
def delete_chrome_profile(source_id: str, profile_name: str, confirmation: str, request: Request):
    actor = _actor(request)
    try:
        return manager.delete_profile(source_id, profile_name, confirmation, actor)
    except Exception as exc:
        raise _translate_error(exc) from exc

