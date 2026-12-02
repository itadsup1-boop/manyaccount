"""Authentication and user role management routes (`/api/auth/*`)."""

from __future__ import annotations

import json
import os
import time
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from adsup_central_hub.backend.core.deps import PROJECT_ROOT

router = APIRouter(tags=["auth"])

USER_ROLES_FILE = os.path.join(PROJECT_ROOT, "config", "user_roles.json")


def load_user_roles() -> dict:
    os.makedirs(os.path.dirname(USER_ROLES_FILE), exist_ok=True)
    if os.path.exists(USER_ROLES_FILE):
        try:
            with open(USER_ROLES_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_user_roles(roles: dict):
    os.makedirs(os.path.dirname(USER_ROLES_FILE), exist_ok=True)
    try:
        with open(USER_ROLES_FILE, "w", encoding="utf-8") as f:
            json.dump(roles, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"⚠️ Error saving user roles: {e}")


@router.post("/api/auth/google")
def google_login(payload: dict):
    email = str(payload.get("email") or "").strip().lower()
    name = str(payload.get("name") or "").strip() or email.split("@")[0]
    picture = str(payload.get("picture") or "").strip()
    
    if not email:
        return JSONResponse(status_code=400, content={"error": "Email is required"})
        
    roles = load_user_roles()
    admin_env = [e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "").split(",") if e.strip()]
    
    if email in roles:
        role = roles[email].get("role", "user")
    else:
        if admin_env:
            role = "admin" if email in admin_env else "user"
        elif not roles or "admin" in email:
            role = "admin"
        else:
            role = "user"
            
    roles[email] = {
        "email": email,
        "name": name,
        "picture": picture,
        "role": role,
        "last_login": time.strftime("%Y-%m-%d %H:%M:%S")
    }
    save_user_roles(roles)
    
    return {
        "status": "success",
        "user": {
            "email": email,
            "name": name,
            "picture": picture,
            "role": role
        }
    }


@router.get("/api/auth/users")
def get_user_roles_list():
    roles = load_user_roles()
    return {"users": list(roles.values())}


@router.post("/api/auth/users/role")
def update_user_role(payload: dict):
    email = str(payload.get("email") or "").strip().lower()
    new_role = str(payload.get("role") or "user").strip().lower()
    if new_role not in {"admin", "user"}:
        new_role = "user"
        
    roles = load_user_roles()
    if email in roles:
        roles[email]["role"] = new_role
        save_user_roles(roles)
        return {"status": "success", "email": email, "role": new_role}
    return JSONResponse(status_code=404, content={"error": "User not found"})
