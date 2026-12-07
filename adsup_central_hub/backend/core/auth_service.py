"""Local username/password authentication, HMAC session tokens, and multi-tenant channel ownership.

Stores accounts and channel ownership mappings in git-ignored `data/hub_users.json`
(atomic writes, mode 0600) with PBKDF2-SHA256 salted password hashes and HMAC-SHA256
signed session tokens.

Ownership rule:
- Any channel NOT explicitly mapped in `channel_owners` defaults to `admin`.
- Admin (`role == "admin"`) owns all existing channels/configs and has full access.
- External customers (`role == "user"`) can register themselves and only view/edit
  channels they own (created by them or assigned by Admin).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import threading
import time
from typing import Any

from fastapi import HTTPException, Request

from adsup_central_hub.backend.core.deps import PROJECT_ROOT

SESSION_COOKIE_NAME = "adsup_session"
SESSION_TTL_SECONDS = 7 * 24 * 3600  # 7 days
PBKDF2_ITERATIONS = 260_000

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")

_LOCK = threading.RLock()


def _users_db_path() -> str:
    override = os.getenv("HUB_USERS_DB_PATH", "").strip()
    if override:
        return override
    return os.path.join(PROJECT_ROOT, "data", "hub_users.json")


def _auth_secret_path() -> str:
    override = os.getenv("HUB_AUTH_SECRET_PATH", "").strip()
    if override:
        return override
    return os.path.join(PROJECT_ROOT, "data", ".hub_auth_secret")


def _default_admin_username() -> str:
    raw = (os.getenv("ADMIN_USERNAME") or "admin").strip().lower()
    return raw if USERNAME_RE.match(raw) else "admin"


def _default_admin_password() -> str:
    return os.getenv("ADMIN_PASSWORD") or "admin123"


def _now_str() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def normalize_username(raw: Any) -> str:
    return str(raw or "").strip().lower()


def normalize_channel_id(raw: Any) -> str:
    return str(raw or "").strip().lstrip("@").lower()


def _chmod_0600(path: str) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _get_signing_secret() -> bytes:
    env_secret = os.getenv("AUTH_SECRET_KEY", "").strip()
    if env_secret:
        return env_secret.encode("utf-8")

    secret_path = _auth_secret_path()
    with _LOCK:
        if os.path.isfile(secret_path):
            try:
                with open(secret_path, "r", encoding="utf-8") as fh:
                    existing = fh.read().strip()
                if len(existing) >= 32:
                    return existing.encode("utf-8")
            except OSError:
                pass

        os.makedirs(os.path.dirname(secret_path), exist_ok=True)
        generated = secrets.token_urlsafe(48)
        fd, tmp_path = tempfile.mkstemp(
            prefix=".secret_", suffix=".tmp", dir=os.path.dirname(secret_path)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(generated)
            _chmod_0600(tmp_path)
            os.replace(tmp_path, secret_path)
            _chmod_0600(secret_path)
        finally:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
        return generated.encode("utf-8")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS,
    )
    return (
        f"pbkdf2_sha256${PBKDF2_ITERATIONS}$"
        f"{_b64url_encode(salt)}${_b64url_encode(dk)}"
    )


def verify_password(password: str, stored_hash: str) -> bool:
    if not password or not stored_hash:
        return False
    parts = str(stored_hash).split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
        salt = _b64url_decode(parts[2])
        expected_dk = _b64url_decode(parts[3])
    except Exception:
        return False
    actual_dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
    )
    return hmac.compare_digest(actual_dk, expected_dk)


def _atomic_write_json(path: str, payload: dict[str, Any]) -> None:
    parent = os.path.dirname(path)
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".hub_users_", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        _chmod_0600(tmp_path)
        os.replace(tmp_path, path)
        _chmod_0600(path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def _load_store_unlocked() -> dict[str, Any]:
    db_path = _users_db_path()
    data: dict[str, Any] = {"users": {}, "channel_owners": {}}
    dirty = False

    if os.path.isfile(db_path):
        try:
            with open(db_path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                users = loaded.get("users")
                owners = loaded.get("channel_owners")
                data["users"] = users if isinstance(users, dict) else {}
                data["channel_owners"] = owners if isinstance(owners, dict) else {}
        except Exception:
            dirty = True
    else:
        dirty = True

    admin_user = _default_admin_username()
    if admin_user not in data["users"]:
        data["users"][admin_user] = {
            "username": admin_user,
            "name": "Administrator",
            "role": "admin",
            "is_active": True,
            "password_hash": hash_password(_default_admin_password()),
            "token_version": 1,
            "drive_folder_id": "",
            "sheet_id": "",
            "created_at": _now_str(),
            "updated_at": _now_str(),
            "last_login": "",
        }
        dirty = True

    # Ensure normalized channel_owners keys and valid owner references
    normalized_owners: dict[str, str] = {}
    for ch_key, owner in data["channel_owners"].items():
        norm_ch = normalize_channel_id(ch_key)
        norm_owner = normalize_username(owner)
        if norm_ch and norm_owner in data["users"]:
            normalized_owners[norm_ch] = norm_owner
    if normalized_owners != data["channel_owners"]:
        data["channel_owners"] = normalized_owners
        dirty = True

    if dirty:
        _atomic_write_json(db_path, data)
    return data


def _save_store_unlocked(data: dict[str, Any]) -> None:
    _atomic_write_json(_users_db_path(), data)


def ensure_auth_store() -> dict[str, Any]:
    with _LOCK:
        return _load_store_unlocked()


def serialize_user(
    record: dict[str, Any],
    channel_owners: dict[str, str] | None = None,
) -> dict[str, Any]:
    username = normalize_username(record.get("username"))
    role = "admin" if record.get("role") == "admin" else "user"
    owners_map = channel_owners or {}
    owned = sorted(
        ch for ch, owner in owners_map.items() if normalize_username(owner) == username
    )
    return {
        "username": username,
        "name": str(record.get("name") or username),
        "role": role,
        "is_active": bool(record.get("is_active", True)),
        "drive_folder_id": str(record.get("drive_folder_id") or ""),
        "sheet_id": str(record.get("sheet_id") or ""),
        "owned_channels": owned,
        "created_at": str(record.get("created_at") or ""),
        "updated_at": str(record.get("updated_at") or ""),
        "last_login": str(record.get("last_login") or ""),
    }


def _validate_username(raw: Any) -> str:
    username = normalize_username(raw)
    if not USERNAME_RE.match(username):
        raise ValueError(
            "Tên tài khoản phải từ 3–32 ký tự, bắt đầu bằng chữ hoặc số, "
            "chỉ gồm chữ thường, số, dấu chấm (.), gạch dưới (_) hoặc gạch ngang (-)."
        )
    return username


def _validate_password(raw: Any) -> str:
    password = str(raw or "")
    if len(password) < 6:
        raise ValueError("Mật khẩu phải có ít nhất 6 ký tự.")
    if len(password) > 128:
        raise ValueError("Mật khẩu tối đa 128 ký tự.")
    return password


def create_session_token(
    username: str,
    *,
    role: str | None = None,
    token_version: int | None = None,
    ttl_seconds: int = SESSION_TTL_SECONDS,
) -> str:
    norm_user = normalize_username(username)
    if role is None or token_version is None:
        with _LOCK:
            store = _load_store_unlocked()
            rec = store["users"].get(norm_user)
            if not rec:
                raise ValueError("User not found")
            role = "admin" if rec.get("role") == "admin" else "user"
            token_version = int(rec.get("token_version", 1))

    payload = {
        "u": norm_user,
        "r": role,
        "v": int(token_version),
        "exp": int(time.time()) + int(ttl_seconds),
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64url_encode(payload_bytes)
    sig = hmac.new(_get_signing_secret(), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}"


def verify_session_token(token: str) -> dict[str, Any] | None:
    raw = str(token or "").strip()
    if "." not in raw:
        return None
    parts = raw.split(".")
    if len(parts) != 2:
        return None
    payload_b64, sig_b64 = parts
    expected_sig = hmac.new(
        _get_signing_secret(), payload_b64.encode("ascii"), hashlib.sha256
    ).digest()
    try:
        provided_sig = _b64url_decode(sig_b64)
    except Exception:
        return None
    if not hmac.compare_digest(expected_sig, provided_sig):
        return None

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    if int(payload.get("exp") or 0) < int(time.time()):
        return None

    username = normalize_username(payload.get("u"))
    token_ver = int(payload.get("v") or 0)
    with _LOCK:
        store = _load_store_unlocked()
        rec = store["users"].get(username)
        if not rec or not rec.get("is_active", True):
            return None
        if int(rec.get("token_version", 1)) != token_ver:
            return None
        return serialize_user(rec, store["channel_owners"])


def extract_token_from_request(request: Request) -> str:
    auth_header = request.headers.get("authorization") or ""
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME) or ""
    return cookie_token.strip()


def authenticate_user(username: str, password: str) -> tuple[dict[str, Any], str]:
    norm_user = normalize_username(username)
    if not norm_user or not password:
        raise ValueError("Vui lòng nhập đầy đủ tên tài khoản và mật khẩu.")
    with _LOCK:
        store = _load_store_unlocked()
        rec = store["users"].get(norm_user)
        if not rec or not verify_password(password, str(rec.get("password_hash") or "")):
            raise ValueError("Tên tài khoản hoặc mật khẩu không chính xác.")
        if not rec.get("is_active", True):
            raise PermissionError("Tài khoản đã bị khóa. Vui lòng liên hệ quản trị viên.")
        rec["last_login"] = _now_str()
        _save_store_unlocked(store)
        user_obj = serialize_user(rec, store["channel_owners"])
        token = create_session_token(
            norm_user,
            role=user_obj["role"],
            token_version=int(rec.get("token_version", 1)),
        )
        return user_obj, token


def register_customer_user(
    username: str,
    name: str,
    password: str,
) -> tuple[dict[str, Any], str]:
    clean_username = _validate_username(username)
    clean_password = _validate_password(password)
    clean_name = str(name or "").strip()[:80] or clean_username

    with _LOCK:
        store = _load_store_unlocked()
        if clean_username in store["users"]:
            raise FileExistsError("Tên tài khoản đã tồn tại. Vui lòng chọn tên khác.")

        now = _now_str()
        rec = {
            "username": clean_username,
            "name": clean_name,
            "role": "user",
            "is_active": True,
            "password_hash": hash_password(clean_password),
            "token_version": 1,
            "drive_folder_id": "",
            "sheet_id": "",
            "created_at": now,
            "updated_at": now,
            "last_login": now,
        }
        store["users"][clean_username] = rec
        _save_store_unlocked(store)
        user_obj = serialize_user(rec, store["channel_owners"])
        token = create_session_token(
            clean_username,
            role="user",
            token_version=1,
        )
        return user_obj, token


def create_user_by_admin(
    username: str,
    name: str,
    password: str,
    *,
    role: str = "user",
    channels: list[str] | None = None,
    drive_folder_id: str = "",
    sheet_id: str = "",
    is_active: bool = True,
) -> dict[str, Any]:
    clean_username = _validate_username(username)
    clean_password = _validate_password(password)
    clean_name = str(name or "").strip()[:80] or clean_username
    clean_role = "admin" if str(role or "").strip().lower() == "admin" else "user"

    with _LOCK:
        store = _load_store_unlocked()
        if clean_username in store["users"]:
            raise FileExistsError("Tên tài khoản đã tồn tại.")

        now = _now_str()
        rec = {
            "username": clean_username,
            "name": clean_name,
            "role": clean_role,
            "is_active": bool(is_active),
            "password_hash": hash_password(clean_password),
            "token_version": 1,
            "drive_folder_id": str(drive_folder_id or "").strip(),
            "sheet_id": str(sheet_id or "").strip(),
            "created_at": now,
            "updated_at": now,
            "last_login": "",
        }
        store["users"][clean_username] = rec
        if channels is not None:
            for ch in channels:
                norm_ch = normalize_channel_id(ch)
                if norm_ch:
                    store["channel_owners"][norm_ch] = clean_username
        _save_store_unlocked(store)
        return serialize_user(rec, store["channel_owners"])


def update_user_by_admin(
    target_username: str,
    *,
    actor_username: str,
    name: str | None = None,
    role: str | None = None,
    is_active: bool | None = None,
    new_password: str | None = None,
    channels: list[str] | None = None,
    drive_folder_id: str | None = None,
    sheet_id: str | None = None,
) -> dict[str, Any]:
    norm_target = normalize_username(target_username)
    norm_actor = normalize_username(actor_username)
    primary_admin = _default_admin_username()

    with _LOCK:
        store = _load_store_unlocked()
        rec = store["users"].get(norm_target)
        if not rec:
            raise KeyError("Không tìm thấy tài khoản.")

        if role is not None:
            clean_role = "admin" if str(role).strip().lower() == "admin" else "user"
            if norm_target == primary_admin and clean_role != "admin":
                raise ValueError("Không thể hạ quyền tài khoản quản trị mặc định.")
            if norm_target == norm_actor and clean_role != "admin":
                raise ValueError("Bạn không thể tự hạ quyền chính mình.")
            rec["role"] = clean_role

        if is_active is not None:
            flag = bool(is_active)
            if norm_target == primary_admin and not flag:
                raise ValueError("Không thể khóa tài khoản quản trị mặc định.")
            if norm_target == norm_actor and not flag:
                raise ValueError("Bạn không thể tự khóa tài khoản của chính mình.")
            rec["is_active"] = flag
            if not flag:
                rec["token_version"] = int(rec.get("token_version", 1)) + 1

        if name is not None:
            clean_name = str(name).strip()[:80]
            if clean_name:
                rec["name"] = clean_name

        if drive_folder_id is not None:
            rec["drive_folder_id"] = str(drive_folder_id).strip()

        if sheet_id is not None:
            rec["sheet_id"] = str(sheet_id).strip()

        if new_password is not None and str(new_password) != "":
            clean_pwd = _validate_password(new_password)
            rec["password_hash"] = hash_password(clean_pwd)
            rec["token_version"] = int(rec.get("token_version", 1)) + 1

        if channels is not None:
            desired = {
                normalize_channel_id(ch) for ch in channels if normalize_channel_id(ch)
            }
            # Remove channels previously owned by target that are no longer assigned
            for ch_key in list(store["channel_owners"].keys()):
                if (
                    normalize_username(store["channel_owners"][ch_key]) == norm_target
                    and ch_key not in desired
                ):
                    if norm_target == primary_admin:
                        store["channel_owners"].pop(ch_key, None)
                    else:
                        store["channel_owners"][ch_key] = primary_admin
            for ch_key in desired:
                store["channel_owners"][ch_key] = norm_target

        rec["updated_at"] = _now_str()
        _save_store_unlocked(store)
        return serialize_user(rec, store["channel_owners"])


def delete_user_by_admin(target_username: str, *, actor_username: str) -> dict[str, Any]:
    norm_target = normalize_username(target_username)
    norm_actor = normalize_username(actor_username)
    primary_admin = _default_admin_username()

    if norm_target == primary_admin:
        raise ValueError("Không thể xóa tài khoản quản trị mặc định.")
    if norm_target == norm_actor:
        raise ValueError("Bạn không thể tự xóa tài khoản của chính mình.")

    with _LOCK:
        store = _load_store_unlocked()
        if norm_target not in store["users"]:
            raise KeyError("Không tìm thấy tài khoản.")
        store["users"].pop(norm_target, None)
        reassigned = []
        for ch_key, owner in list(store["channel_owners"].items()):
            if normalize_username(owner) == norm_target:
                store["channel_owners"][ch_key] = primary_admin
                reassigned.append(ch_key)
        _save_store_unlocked(store)
        return {"deleted": norm_target, "reassigned_channels": sorted(reassigned)}


def update_own_profile(
    username: str,
    *,
    name: str | None = None,
    drive_folder_id: str | None = None,
    sheet_id: str | None = None,
) -> dict[str, Any]:
    norm_user = normalize_username(username)
    with _LOCK:
        store = _load_store_unlocked()
        rec = store["users"].get(norm_user)
        if not rec:
            raise KeyError("Không tìm thấy tài khoản.")
        if name is not None:
            clean_name = str(name).strip()[:80]
            if not clean_name:
                raise ValueError("Tên hiển thị không được để trống.")
            rec["name"] = clean_name
        if drive_folder_id is not None:
            rec["drive_folder_id"] = str(drive_folder_id).strip()
        if sheet_id is not None:
            rec["sheet_id"] = str(sheet_id).strip()
        rec["updated_at"] = _now_str()
        _save_store_unlocked(store)
        return serialize_user(rec, store["channel_owners"])


def change_own_password(
    username: str,
    current_password: str,
    new_password: str,
) -> tuple[dict[str, Any], str]:
    norm_user = normalize_username(username)
    clean_new = _validate_password(new_password)
    with _LOCK:
        store = _load_store_unlocked()
        rec = store["users"].get(norm_user)
        if not rec:
            raise KeyError("Không tìm thấy tài khoản.")
        if not verify_password(current_password, str(rec.get("password_hash") or "")):
            raise ValueError("Mật khẩu hiện tại không đúng.")
        rec["password_hash"] = hash_password(clean_new)
        rec["token_version"] = int(rec.get("token_version", 1)) + 1
        rec["updated_at"] = _now_str()
        _save_store_unlocked(store)
        user_obj = serialize_user(rec, store["channel_owners"])
        token = create_session_token(
            norm_user,
            role=user_obj["role"],
            token_version=int(rec["token_version"]),
        )
        return user_obj, token


def get_user_by_username(username: str) -> dict[str, Any] | None:
    norm_user = normalize_username(username)
    with _LOCK:
        store = _load_store_unlocked()
        rec = store["users"].get(norm_user)
        if not rec:
            return None
        return serialize_user(rec, store["channel_owners"])


def list_users_safe() -> tuple[list[dict[str, Any]], dict[str, str]]:
    with _LOCK:
        store = _load_store_unlocked()
        owners = dict(store["channel_owners"])
        users = [
            serialize_user(rec, owners)
            for rec in store["users"].values()
        ]
        users.sort(key=lambda u: (0 if u["role"] == "admin" else 1, u["username"]))
        return users, owners


def get_channel_owner(channel_id: str) -> str:
    norm_ch = normalize_channel_id(channel_id)
    if not norm_ch:
        return _default_admin_username()
    with _LOCK:
        store = _load_store_unlocked()
        return normalize_username(
            store["channel_owners"].get(norm_ch) or _default_admin_username()
        )


def get_user_owned_channels(username: str) -> set[str]:
    norm_user = normalize_username(username)
    with _LOCK:
        store = _load_store_unlocked()
        return {
            norm_ch
            for norm_ch, owner in store["channel_owners"].items()
            if normalize_username(owner) == norm_user
        }


def claim_channel_ownership(channel_id: str, owner_username: str) -> str:
    """Assign ownership of `channel_id` to `owner_username`."""
    norm_ch = normalize_channel_id(channel_id)
    norm_owner = normalize_username(owner_username) or _default_admin_username()
    if not norm_ch:
        return norm_owner
    with _LOCK:
        store = _load_store_unlocked()
        if norm_owner not in store["users"]:
            norm_owner = _default_admin_username()
        store["channel_owners"][norm_ch] = norm_owner
        _save_store_unlocked(store)
        return norm_owner


def is_admin_user(user: dict[str, Any] | None) -> bool:
    return bool(user and user.get("role") == "admin")


def is_customer_user(user: dict[str, Any] | None) -> bool:
    return bool(user and user.get("role") != "admin")


def get_request_user(request: Request | None) -> dict[str, Any] | None:
    if request is None:
        return None
    return getattr(request.state, "user", None)


def require_authenticated_user(request: Request) -> dict[str, Any]:
    user = get_request_user(request)
    if user is None:
        token = extract_token_from_request(request)
        if token:
            user = verify_session_token(token)
            if user is not None:
                request.state.user = user
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Vui lòng đăng nhập để tiếp tục.",
        )
    return user


def require_admin_user(request: Request) -> dict[str, Any]:
    user = require_authenticated_user(request)
    if not is_admin_user(user):
        raise HTTPException(
            status_code=403,
            detail="Chỉ quản trị viên (Admin) mới có quyền thực hiện thao tác này.",
        )
    return user


def can_access_channel(user: dict[str, Any] | None, channel_id: str) -> bool:
    """Return True if `user` can view/manage `channel_id`.

    Note: In production (`main.app`), HTTP middleware always attaches an authenticated
    `request.state.user` (or returns 401 before reaching route handlers). When `user`
    is `None` (e.g. direct standalone router unit tests without `main.app`), access is
    unfiltered.
    """
    if user is None or is_admin_user(user):
        return True
    norm_ch = normalize_channel_id(channel_id)
    if not norm_ch:
        return False
    return get_channel_owner(norm_ch) == normalize_username(user.get("username"))


def assert_channel_access(user: dict[str, Any] | None, channel_id: str) -> None:
    if not can_access_channel(user, channel_id):
        raise HTTPException(
            status_code=403,
            detail=f"Bạn không có quyền truy cập hoặc chỉnh sửa kênh '{channel_id}'.",
        )


def allowed_channels_for_user(user: dict[str, Any] | None) -> set[str] | None:
    """Return `None` for admin (unrestricted) or the set of normalized channel IDs owned by a customer."""
    if user is None or is_admin_user(user):
        return None
    return get_user_owned_channels(str(user.get("username") or ""))


def discover_all_system_channels(supabase_client: Any = None) -> list[str]:
    """Discover all known channel IDs across local assets, defaults, ownership map, and Supabase."""
    found: dict[str, str] = {}

    def _add(raw: Any) -> None:
        clean = str(raw or "").strip().lstrip("@")
        norm = clean.lower()
        if norm and norm not in ("_global", "unknown"):
            found.setdefault(norm, clean)

    try:
        from shared.core.runtime.production_stats import DEFAULT_CHANNELS

        for ch in DEFAULT_CHANNELS:
            _add(ch)
    except Exception:
        pass

    channels_dir = os.path.join(PROJECT_ROOT, "assets", "channels")
    if os.path.isdir(channels_dir):
        try:
            for entry in os.listdir(channels_dir):
                if os.path.isdir(os.path.join(channels_dir, entry)) and not entry.startswith("."):
                    _add(entry)
        except OSError:
            pass

    if supabase_client is not None:
        for table_name, col in (
            ("accounts", "tiktok_id"),
            ("article_sources", "id_tiktok"),
            ("facebook_sources", "id_tiktok"),
            ("facebook_group_sources", "id_tiktok"),
        ):
            try:
                res = supabase_client.table(table_name).select(col).execute()
                for row in res.data or []:
                    _add((row or {}).get(col))
            except Exception:
                pass

    with _LOCK:
        store = _load_store_unlocked()
        for ch_key in store["channel_owners"].keys():
            _add(ch_key)

    return sorted(found.values(), key=lambda s: s.lower())


def channel_exists_in_system(channel_id: str, supabase_client: Any = None) -> bool:
    """Return True if `channel_id` already exists in ownership map, local assets, defaults, or Supabase."""
    norm_ch = normalize_channel_id(channel_id)
    if not norm_ch:
        return False
    all_existing = {
        normalize_channel_id(ch)
        for ch in discover_all_system_channels(supabase_client)
    }
    return norm_ch in all_existing


def ensure_channel_claimable_or_owned(
    user: dict[str, Any] | None,
    channel_id: str,
    supabase_client: Any = None,
    *,
    claim_if_new: bool = True,
) -> None:
    """Verify `user` either owns `channel_id` or is creating a brand-new unclaimed channel.

    Prevents customers from overwriting or hijacking existing Admin or other-customer channels.
    """
    if user is None or is_admin_user(user):
        return

    norm_ch = normalize_channel_id(channel_id)
    if not norm_ch:
        raise HTTPException(status_code=400, detail="Thiếu mã kênh (channel_id).")

    norm_user = normalize_username(user.get("username"))
    with _LOCK:
        store = _load_store_unlocked()
        explicit_owner = store["channel_owners"].get(norm_ch)
        if explicit_owner is not None:
            if normalize_username(explicit_owner) == norm_user:
                return
            raise HTTPException(
                status_code=403,
                detail=f"Kênh '{channel_id}' đã thuộc về tài khoản khác.",
            )

    if channel_exists_in_system(norm_ch, supabase_client):
        raise HTTPException(
            status_code=403,
            detail=f"Kênh '{channel_id}' đã thuộc quyền quản lý của Admin/hệ thống.",
        )

    if claim_if_new:
        claim_channel_ownership(norm_ch, norm_user)


def get_user_library_dirs(
    user: dict[str, Any] | None,
    kind: str,
    *,
    project_root: str = PROJECT_ROOT,
) -> list[str]:
    """Return isolated frame/logo library directories for `user`.

    All initial assets in `assets/frame`, `shared/assets/frame`, `assets/logo`,
    `shared/assets/logo` belong exclusively to Admin. External customers get
    their own private directories under `assets/users/<username>/<kind>`.
    """
    clean_kind = "frame" if kind == "frame" else "logo"
    if user is None or is_admin_user(user):
        return [
            os.path.join(project_root, "assets", clean_kind),
            os.path.join(project_root, "shared", "assets", clean_kind),
        ]
    username = normalize_username(user.get("username"))
    if not username or not USERNAME_RE.match(username):
        return []
    return [os.path.join(project_root, "assets", "users", username, clean_kind)]


def list_user_library_files(
    user: dict[str, Any] | None,
    kind: str,
    *,
    extensions: tuple[str, ...] = (".png",),
    project_root: str = PROJECT_ROOT,
) -> list[str]:
    found: set[str] = set()
    for directory in get_user_library_dirs(user, kind, project_root=project_root):
        if not os.path.isdir(directory):
            continue
        try:
            for name in os.listdir(directory):
                if name.startswith("."):
                    continue
                if os.path.splitext(name)[1].lower() in extensions:
                    found.add(name)
        except OSError:
            continue
    return sorted(found)


def get_user_voice_settings_path(
    user: dict[str, Any] | None,
    *,
    project_root: str = PROJECT_ROOT,
) -> str:
    """Return voice settings path: Admin owns global_voice_settings.json; customers get an isolated file."""
    if user is None or is_admin_user(user):
        return os.path.join(
            project_root, "apps", "creator_facebook", "data", "global_voice_settings.json"
        )
    username = normalize_username(user.get("username"))
    return os.path.join(
        project_root, "assets", "users", username, "voice_settings.json"
    )


