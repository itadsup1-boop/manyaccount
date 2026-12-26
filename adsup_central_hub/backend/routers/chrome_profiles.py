"""Admin-only Chrome profile management API (list, open, clone, multi-target sync, delete)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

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
    overwrite: bool = False


class SyncClonePayload(OpenPayload):
    target_keys: list[str] = Field(default_factory=list)
    new_channels: list[str] = Field(default_factory=list)


class ImportCookiesPayload(OpenPayload):
    raw_cookies: str
    target_keys: list[str] = Field(default_factory=list)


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
        return manager.clone_profile(
            payload.source_id,
            payload.profile_name,
            payload.target_channel,
            actor,
            overwrite=payload.overwrite,
        )
    except Exception as exc:
        raise _translate_error(exc) from exc


@router.post("/sync")
def sync_chrome_profile_to_targets(payload: SyncClonePayload, request: Request):
    actor = _actor(request)
    try:
        return manager.sync_to_targets(
            payload.source_id,
            payload.profile_name,
            payload.target_keys,
            actor,
            new_channels=payload.new_channels,
        )
    except Exception as exc:
        raise _translate_error(exc) from exc


@router.post("/import-cookies")
def import_chatgpt_cookies(payload: ImportCookiesPayload, request: Request):
    actor = _actor(request)
    try:
        return manager.import_cookies(
            payload.source_id,
            payload.profile_name,
            payload.raw_cookies,
            actor,
            target_keys=payload.target_keys,
        )
    except Exception as exc:
        raise _translate_error(exc) from exc


@router.delete("/{source_id}/{profile_name}")
def delete_chrome_profile(source_id: str, profile_name: str, confirmation: str, request: Request):
    actor = _actor(request)
    try:
        return manager.delete_profile(source_id, profile_name, confirmation, actor)
    except Exception as exc:
        raise _translate_error(exc) from exc
