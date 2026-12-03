"""System configuration and prompt template routes (`/api/system/*`)."""

from __future__ import annotations

import os
from fastapi import APIRouter, Request

from adsup_central_hub.backend.core.deps import PROJECT_ROOT, supabase_client

router = APIRouter(tags=["system"])


@router.get("/api/system/config/{config_key}")
def get_system_config(config_key: str):
    if not supabase_client: return {"error": "Supabase not initialized"}
    try:
        res = supabase_client.table("system_configs").select("config_value").eq("config_name", config_key).execute()
        if res.data: return res.data[0]["config_value"]
        return {}
    except Exception as e:
        return {"error": str(e)}


@router.post("/api/system/config/{config_key}")
async def update_system_config(config_key: str, request: Request):
    if not supabase_client: return {"error": "Supabase not initialized"}
    try:
        data = await request.json()
        res = supabase_client.table("system_configs").select("*").eq("config_name", config_key).execute()
        if res.data:
            supabase_client.table("system_configs").update({"config_value": data}).eq("config_name", config_key).execute()
        else:
            supabase_client.table("system_configs").insert({"config_name": config_key, "config_value": data}).execute()
        return {"status": "success"}
    except Exception as e:
        return {"error": str(e)}


@router.get("/api/system/prompts/{prompt_type}")
def get_system_prompt(prompt_type: str):
    try:
        project_root = PROJECT_ROOT
        # Map prompt_type to actual file names
        file_map = {
            "article": "prompt_article.txt",
            "facebook": "prompt_script.txt"
        }
        filename = file_map.get(prompt_type)
        if not filename: return {"error": "Invalid prompt type"}
        
        filepath = os.path.join(project_root, "config", "prompts", filename)
        if os.path.exists(filepath):
            with open(filepath, "r", encoding="utf-8") as f:
                return {"content": f.read()}
        return {"content": ""}
    except Exception as e:
        return {"error": str(e)}


@router.post("/api/system/prompts/{prompt_type}")
async def update_system_prompt(prompt_type: str, request: Request):
    try:
        data = await request.json()
        content = data.get("content", "")
        
        project_root = PROJECT_ROOT
        file_map = {
            "article": "prompt_article.txt",
            "facebook": "prompt_script.txt"
        }
        filename = file_map.get(prompt_type)
        if not filename: return {"error": "Invalid prompt type"}
        
        filepath = os.path.join(project_root, "config", "prompts", filename)
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)
            
        return {"status": "success"}
    except Exception as e:
        return {"error": str(e)}


@router.get("/api/system/storage/health")
def get_system_storage_health():
    from shared.database.maintenance import get_storage_health

    return get_storage_health()


@router.post("/api/system/storage/maintain")
def run_system_storage_maintenance(force_rotate: bool = False):
    from shared.database.maintenance import run_storage_maintenance

    return {"status": "success", **run_storage_maintenance(force_rotate=force_rotate)}
