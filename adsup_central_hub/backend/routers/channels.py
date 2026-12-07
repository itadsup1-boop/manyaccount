"""Unified Channel Onboarding & Multi-Source Registry routes (`/api/channels/*`)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from adsup_central_hub.backend.core.auth_service import (
    allowed_channels_for_user,
    can_access_channel,
    claim_channel_ownership,
    ensure_channel_claimable_or_owned,
    get_channel_owner,
    get_request_user,
    is_admin_user,
)
from adsup_central_hub.backend.core.deps import SUPABASE_LOCK, supabase_client
from adsup_central_hub.backend.services.channel_onboarding import (
    get_onboarding_options,
    list_registered_channels_summary,
    register_channel_bundle,
    sanitize_channel_id,
)

router = APIRouter(tags=["channels"])


@router.get("/api/channels/onboarding/options")
def get_channel_onboarding_options(request: Request):
    try:
        user = get_request_user(request)
        admin_flag = user is None or is_admin_user(user)
        allowed = allowed_channels_for_user(user)
        with SUPABASE_LOCK:
            return get_onboarding_options(
                supabase_client,
                owner_username=str((user or {}).get("username") or "") or None,
                is_admin=admin_flag,
                allowed_channels=allowed,
            )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/api/channels/registered")
def get_registered_channels(request: Request):
    try:
        user = get_request_user(request)
        with SUPABASE_LOCK:
            items = list_registered_channels_summary(supabase_client)
        visible = []
        for item in items:
            ch_id = str(item.get("channel_id") or "")
            if can_access_channel(user, ch_id):
                enriched = dict(item)
                enriched["owner"] = get_channel_owner(ch_id)
                visible.append(enriched)
        return {"items": visible, "total": len(visible)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/api/channels/register")
async def register_channel(request: Request):
    try:
        user = get_request_user(request)
        payload = await request.json()
        if not isinstance(payload, dict):
            raise ValueError("Payload phải là JSON object.")

        channel_id = sanitize_channel_id(payload.get("channel_id") or payload.get("tiktok_id") or "")
        admin_flag = user is None or is_admin_user(user)
        allowed_tpl = allowed_channels_for_user(user)
        if not admin_flag:
            # Customers cannot overwrite Admin's or another customer's existing channel
            ensure_channel_claimable_or_owned(
                user, channel_id, supabase_client, claim_if_new=False
            )
            # Prevent customers from copying another user's or Admin's template channel
            raw_tpl = sanitize_channel_id(payload.get("template_channel") or "")
            if raw_tpl and not can_access_channel(user, raw_tpl):
                raise HTTPException(
                    status_code=403,
                    detail=f"Bạn không có quyền sao chép mẫu từ kênh '{raw_tpl}'.",
                )
            # Prevent customers from toggling Admin's shared VNE-GO pipeline
            sources = payload.get("sources")
            if isinstance(sources, dict):
                sources["news_videos"] = False
                if isinstance(sources.get("vnego"), dict):
                    sources["vnego"]["enabled"] = False
                else:
                    sources["vnego"] = {"enabled": False}

        with SUPABASE_LOCK:
            result = register_channel_bundle(
                payload,
                supabase_client,
                owner_username=str((user or {}).get("username") or "") or None,
                is_admin=admin_flag,
                allowed_template_channels=allowed_tpl,
            )
        registered_id = str(result.get("channel_id") or channel_id).strip()
        if not admin_flag and registered_id:
            claim_channel_ownership(registered_id, user["username"])
            result["owner"] = user["username"]
        elif registered_id:
            result["owner"] = get_channel_owner(registered_id)
        return result
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
