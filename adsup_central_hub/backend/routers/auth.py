"""Authentication, public self-registration, profile, and Admin user management routes (`/api/auth/*`)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from adsup_central_hub.backend.core.auth_service import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    authenticate_user,
    change_own_password,
    create_user_by_admin,
    delete_user_by_admin,
    discover_all_system_channels,
    get_user_by_username,
    list_users_safe,
    register_customer_user,
    require_admin_user,
    require_authenticated_user,
    update_own_profile,
    update_user_by_admin,
)
from adsup_central_hub.backend.core.deps import supabase_client

router = APIRouter(tags=["auth"])


def _is_https_request(request: Request) -> bool:
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    return forwarded_proto == "https" or request.url.scheme == "https"


def _set_session_cookie(response: JSONResponse, token: str, request: Request) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        path="/",
    )


@router.post("/api/auth/login")
async def login_with_password(request: Request):
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Dữ liệu đăng nhập không hợp lệ."})
    if not isinstance(payload, dict):
        return JSONResponse(status_code=400, content={"error": "Dữ liệu đăng nhập không hợp lệ."})

    username = str(payload.get("username") or "").strip()
    password = str(payload.get("password") or "")
    try:
        user, token = authenticate_user(username, password)
    except PermissionError as exc:
        return JSONResponse(status_code=403, content={"error": str(exc)})
    except ValueError as exc:
        return JSONResponse(status_code=401, content={"error": str(exc)})

    resp = JSONResponse(
        status_code=200,
        content={"status": "success", "token": token, "user": user},
    )
    _set_session_cookie(resp, token, request)
    return resp


@router.post("/api/auth/register")
async def register_account(request: Request):
    """Public self-registration for external customers (always creates role='user')."""
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Dữ liệu đăng ký không hợp lệ."})
    if not isinstance(payload, dict):
        return JSONResponse(status_code=400, content={"error": "Dữ liệu đăng ký không hợp lệ."})

    username = str(payload.get("username") or "").strip()
    name = str(payload.get("name") or "").strip()
    password = str(payload.get("password") or "")
    try:
        user, token = register_customer_user(username=username, name=name, password=password)
    except FileExistsError as exc:
        return JSONResponse(status_code=409, content={"error": str(exc)})
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})

    resp = JSONResponse(
        status_code=201,
        content={"status": "success", "token": token, "user": user},
    )
    _set_session_cookie(resp, token, request)
    return resp


@router.post("/api/auth/logout")
def logout_session(request: Request):
    resp = JSONResponse(status_code=200, content={"status": "success"})
    resp.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
    )
    return resp


@router.post("/api/auth/google")
def google_login_disabled():
    return JSONResponse(
        status_code=403,
        content={
            "error": "Đăng nhập Google tạm thời đang tắt. Vui lòng sử dụng tên tài khoản và mật khẩu."
        },
    )


@router.get("/api/auth/me")
def get_current_user(request: Request):
    user = require_authenticated_user(request)
    fresh = get_user_by_username(user["username"]) or user
    return {"status": "success", "user": fresh}


@router.put("/api/auth/profile")
async def update_current_user_profile(request: Request):
    user = require_authenticated_user(request)
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Payload JSON không hợp lệ.")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Payload phải là JSON object.")

    try:
        updated = update_own_profile(
            user["username"],
            name=payload.get("name") if "name" in payload else None,
            drive_folder_id=payload.get("drive_folder_id") if "drive_folder_id" in payload else None,
            sheet_id=payload.get("sheet_id") if "sheet_id" in payload else None,
        )
        return {"status": "success", "user": updated}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/api/auth/change-password")
async def change_current_user_password(request: Request):
    user = require_authenticated_user(request)
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Payload JSON không hợp lệ.")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Payload phải là JSON object.")

    current_password = str(payload.get("current_password") or "")
    new_password = str(payload.get("new_password") or "")
    try:
        updated_user, new_token = change_own_password(
            user["username"], current_password, new_password
        )
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
    except KeyError as exc:
        return JSONResponse(status_code=404, content={"error": str(exc)})

    resp = JSONResponse(
        status_code=200,
        content={"status": "success", "token": new_token, "user": updated_user},
    )
    _set_session_cookie(resp, new_token, request)
    return resp


@router.get("/api/auth/users")
def get_users_list(request: Request):
    require_admin_user(request)
    users, channel_owners = list_users_safe()
    all_channels = discover_all_system_channels(supabase_client)
    return {
        "users": users,
        "all_channels": all_channels,
        "channel_owners": channel_owners,
    }


@router.post("/api/auth/users")
async def admin_create_user(request: Request):
    require_admin_user(request)
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Payload JSON không hợp lệ.")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Payload phải là JSON object.")

    raw_channels = payload.get("channels")
    channels = raw_channels if isinstance(raw_channels, list) else None
    try:
        created = create_user_by_admin(
            username=str(payload.get("username") or ""),
            name=str(payload.get("name") or ""),
            password=str(payload.get("password") or ""),
            role=str(payload.get("role") or "user"),
            channels=channels,
            drive_folder_id=str(payload.get("drive_folder_id") or ""),
            sheet_id=str(payload.get("sheet_id") or ""),
            is_active=bool(payload.get("is_active", True)),
        )
        return JSONResponse(status_code=201, content={"status": "success", "user": created})
    except FileExistsError as exc:
        return JSONResponse(status_code=409, content={"error": str(exc)})
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})


@router.put("/api/auth/users/{username}")
async def admin_update_user(username: str, request: Request):
    actor = require_admin_user(request)
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Payload JSON không hợp lệ.")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Payload phải là JSON object.")

    raw_channels = payload.get("channels") if "channels" in payload else None
    channels = raw_channels if isinstance(raw_channels, list) else None
    try:
        updated = update_user_by_admin(
            username,
            actor_username=actor["username"],
            name=payload.get("name") if "name" in payload else None,
            role=payload.get("role") if "role" in payload else None,
            is_active=payload.get("is_active") if "is_active" in payload else None,
            new_password=payload.get("new_password") if "new_password" in payload else None,
            channels=channels,
            drive_folder_id=payload.get("drive_folder_id") if "drive_folder_id" in payload else None,
            sheet_id=payload.get("sheet_id") if "sheet_id" in payload else None,
        )
        return {"status": "success", "user": updated}
    except KeyError as exc:
        return JSONResponse(status_code=404, content={"error": str(exc)})
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})


@router.post("/api/auth/users/role")
async def update_user_role_compat(request: Request):
    actor = require_admin_user(request)
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Payload JSON không hợp lệ."})
    target = str((payload or {}).get("username") or (payload or {}).get("email") or "").strip().lower()
    new_role = str((payload or {}).get("role") or "user").strip().lower()
    try:
        updated = update_user_by_admin(
            target,
            actor_username=actor["username"],
            role=new_role,
        )
        return {"status": "success", "username": updated["username"], "role": updated["role"], "user": updated}
    except KeyError as exc:
        return JSONResponse(status_code=404, content={"error": str(exc)})
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})


@router.delete("/api/auth/users/{username}")
def admin_delete_user(username: str, request: Request):
    actor = require_admin_user(request)
    try:
        result = delete_user_by_admin(username, actor_username=actor["username"])
        return {"status": "success", **result}
    except KeyError as exc:
        return JSONResponse(status_code=404, content={"error": str(exc)})
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
