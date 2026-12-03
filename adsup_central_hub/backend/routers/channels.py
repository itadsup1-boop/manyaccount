"""Unified Channel Onboarding & Multi-Source Registry routes (`/api/channels/*`)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from adsup_central_hub.backend.core.deps import supabase_client
from adsup_central_hub.backend.services.channel_onboarding import (
    get_onboarding_options,
    list_registered_channels_summary,
    register_channel_bundle,
)

router = APIRouter(tags=["channels"])


@router.get("/api/channels/onboarding/options")
def get_channel_onboarding_options():
    try:
        return get_onboarding_options(supabase_client)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/api/channels/registered")
def get_registered_channels():
    try:
        items = list_registered_channels_summary(supabase_client)
        return {"items": items, "total": len(items)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/api/channels/register")
async def register_channel(request: Request):
    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise ValueError("Payload phải là JSON object.")
        return register_channel_bundle(payload, supabase_client)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
