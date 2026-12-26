"""Multi-key Gemini API credential pool with automatic quota failover & Hermes sync.

Pure-stdlib module (safe for ``shared.infra`` boundary rules).

Features:
- Discovers multiple Gemini API keys in priority order (``fill_first``):
  1. ``GEMINI_API_KEYS`` (comma / semicolon / newline separated)
  2. ``GEMINI_API_KEY``, ``GEMINI_API_KEY_1`` .. ``GEMINI_API_KEY_20``
  3. ``GOOGLE_API_KEY``, ``GOOGLE_API_KEY_1`` .. ``GOOGLE_API_KEY_20``
  from ``TiktokNews/.env`` (live-reloaded so running workers immediately pick up
  newly added keys without restart) and ``os.environ``.
- Automatically rotates from Key #1 -> Key #2 -> Key #3... when an API call returns
  HTTP 429 (``RESOURCE_EXHAUSTED`` / quota / rate limit), HTTP 403 (quota / billing /
  blocked key), or HTTP 400/401 ``API_KEY_INVALID``.
- Persists per-key cooldown state in ``data/gemini_key_pool_state.json`` across
  processes so subsequent calls start immediately with the healthy key.
- Syncs ``GEMINI_API_KEY``, ``GEMINI_API_KEY_2``, ``GEMINI_API_KEY_3``... into
  Hermes Agent's ``.env`` so Hermes's native ``CredentialPool`` rotates across the
  exact same keys during the 09:00 daily self-learning cron.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import threading
import time
import urllib.error
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence, TypeVar

T = TypeVar("T")

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ENV_PATH = _PROJECT_ROOT / ".env"
DEFAULT_POOL_STATE_PATH = _PROJECT_ROOT / "data" / "gemini_key_pool_state.json"

DEFAULT_HERMES_HOMES: tuple[Path, ...] = (
    Path("/home/giang-adsup/Documents/AI_Assistant/hermes"),
    Path.home() / ".hermes",
)

MAX_NUMBERED_KEYS = 20
COOLDOWN_QUOTA_SECONDS = 60 * 60        # 1 hour bench for 429 / quota exhaustion
COOLDOWN_SOLE_KEY_SECONDS = 60          # 60s bench when only 1 key is configured
COOLDOWN_INVALID_KEY_SECONDS = 24 * 3600  # 24h bench for invalid / revoked API key

_STATE_LOCK = threading.Lock()


class GeminiKeyRotatableError(RuntimeError):
    """Raised by callers when an HTTP response indicates the current Gemini key
    is quota-exhausted, rate-limited, or invalid and the pool should try the next key."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        reason: str = "quota_exceeded",
        cooldown_seconds: int = COOLDOWN_QUOTA_SECONDS,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.reason = reason
        self.cooldown_seconds = cooldown_seconds


@dataclass(frozen=True)
class GeminiKeySlot:
    index: int
    env_name: str
    api_key: str
    fingerprint: str
    masked: str
    status: str = "active"  # "active" | "cooldown" | "invalid"
    cooldown_until: float = 0.0
    cooldown_remaining_sec: int = 0
    last_error: str = ""
    last_reason: str = ""
    fail_count: int = 0
    success_count: int = 0
    last_used_at: str = ""

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "env_name": self.env_name,
            "fingerprint": self.fingerprint,
            "masked": self.masked,
            "status": self.status,
            "cooldown_until": self.cooldown_until,
            "cooldown_remaining_sec": self.cooldown_remaining_sec,
            "last_error": self.last_error,
            "last_reason": self.last_reason,
            "fail_count": self.fail_count,
            "success_count": self.success_count,
            "last_used_at": self.last_used_at,
        }


def mask_api_key(raw_key: str) -> str:
    clean = str(raw_key or "").strip()
    if len(clean) <= 12:
        return clean[:3] + "..." if clean else ""
    return f"{clean[:8]}...{clean[-4:]}"


def fingerprint_api_key(raw_key: str) -> str:
    clean = str(raw_key or "").strip()
    if not clean:
        return ""
    return hashlib.sha256(clean.encode("utf-8")).hexdigest()[:12]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_dotenv_map(env_path: str | Path | None) -> dict[str, str]:
    if not env_path:
        return {}
    p = Path(env_path)
    if not p.is_file():
        return {}
    result: dict[str, str] = {}
    try:
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            key_name = k.strip()
            if key_name.startswith("export "):
                key_name = key_name[len("export ") :].strip()
            val = v.strip().strip('"').strip("'")
            if key_name:
                result[key_name] = val
    except Exception:
        return {}
    return result


def parse_raw_keys_input(raw: str | Sequence[str]) -> list[str]:
    """Parse newline/comma/semicolon-separated keys or a list of keys, preserving order & deduplicating."""
    tokens: list[str] = []
    if isinstance(raw, str):
        for line in raw.splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            # Support pasting `GEMINI_API_KEY_2=AIza...` lines directly
            if "=" in s and re.match(r"^[A-Za-z_][A-Za-z0-9_]*\s*=", s):
                s = s.split("=", 1)[1].strip().strip('"').strip("'")
            for part in re.split(r"[,;\s]+", s):
                clean = part.strip().strip('"').strip("'")
                if clean:
                    tokens.append(clean)
    else:
        for item in raw:
            tokens.extend(parse_raw_keys_input(str(item or "")))

    deduped: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        if len(tok) < 12:
            continue
        # Ignore Google Cloud project IDs accidentally pasted alongside API keys
        if tok.lower().startswith("gen-lang-client-"):
            continue
        if tok not in seen:
            seen.add(tok)
            deduped.append(tok)
    return deduped


def _discover_raw_key_pairs(
    *,
    env_path: str | Path | None = DEFAULT_ENV_PATH,
    include_os_environ: bool = True,
) -> list[tuple[str, str]]:
    """Return ordered `(env_name, api_key)` pairs deduplicated by key value."""
    dotenv_map = _parse_dotenv_map(env_path)

    def _get_var(name: str) -> str:
        # Prefer dotenv on disk when present & non-empty so newly saved keys take
        # effect immediately across worker processes without restart; fall back to os.environ.
        file_val = dotenv_map.get(name, "").strip()
        if file_val:
            return file_val
        if include_os_environ:
            return str(os.environ.get(name) or "").strip()
        return ""

    candidates: list[tuple[str, str]] = []

    # 1. Explicit list in GEMINI_API_KEYS (comma/semicolon/newline separated)
    multi_raw = _get_var("GEMINI_API_KEYS")
    if multi_raw:
        for idx, k in enumerate(parse_raw_keys_input(multi_raw), start=1):
            slot = "GEMINI_API_KEY" if idx == 1 else f"GEMINI_API_KEY_{idx}"
            candidates.append((slot, k))

    # 2. Primary + numbered GEMINI_API_KEY / GOOGLE_API_KEY variables
    var_names: list[str] = ["GEMINI_API_KEY", "GEMINI_API_KEY_1"]
    for n in range(2, MAX_NUMBERED_KEYS + 1):
        var_names.append(f"GEMINI_API_KEY_{n}")
    var_names.extend(["GOOGLE_API_KEY", "GOOGLE_API_KEY_1"])
    for n in range(2, MAX_NUMBERED_KEYS + 1):
        var_names.append(f"GOOGLE_API_KEY_{n}")

    for var_name in var_names:
        val = _get_var(var_name)
        if val:
            candidates.append((var_name, val))

    # 3. Also pick up any extra os.environ override if not in dotenv
    if include_os_environ:
        for var_name in var_names:
            env_val = str(os.environ.get(var_name) or "").strip()
            if env_val:
                candidates.append((var_name, env_val))

    deduped: list[tuple[str, str]] = []
    seen_keys: set[str] = set()
    for var_name, key_val in candidates:
        if key_val in seen_keys:
            continue
        seen_keys.add(key_val)
        canonical_name = (
            "GEMINI_API_KEY"
            if len(deduped) == 0 and var_name in {"GEMINI_API_KEY", "GEMINI_API_KEY_1"}
            else var_name
        )
        deduped.append((canonical_name, key_val))
    return deduped


def _load_pool_state(state_path: str | Path = DEFAULT_POOL_STATE_PATH) -> dict[str, dict[str, Any]]:
    p = Path(state_path)
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8", errors="replace"))
        entries = raw.get("keys") if isinstance(raw, Mapping) else None
        return dict(entries) if isinstance(entries, Mapping) else {}
    except Exception:
        return {}


def _save_pool_state(
    entries: Mapping[str, Mapping[str, Any]],
    state_path: str | Path = DEFAULT_POOL_STATE_PATH,
) -> None:
    p = Path(state_path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        payload = {
            "updated_at": _utc_now_iso(),
            "keys": {str(k): dict(v) for k, v in entries.items()},
        }
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(p)
    except Exception:
        pass


def load_gemini_key_pool(
    *,
    env_path: str | Path | None = DEFAULT_ENV_PATH,
    state_path: str | Path = DEFAULT_POOL_STATE_PATH,
    include_os_environ: bool = True,
    now_ts: float | None = None,
) -> list[GeminiKeySlot]:
    """Return all configured Gemini API keys in priority order with live cooldown metadata."""
    now = time.time() if now_ts is None else float(now_ts)
    pairs = _discover_raw_key_pairs(env_path=env_path, include_os_environ=include_os_environ)
    state_map = _load_pool_state(state_path)

    slots: list[GeminiKeySlot] = []
    for idx, (env_name, api_key) in enumerate(pairs, start=1):
        fp = fingerprint_api_key(api_key)
        st = state_map.get(fp) or {}
        cd_until = float(st.get("cooldown_until") or 0.0)
        rem = max(0, int(round(cd_until - now))) if cd_until > now else 0
        last_reason = str(st.get("last_reason") or "")
        if rem > 0:
            status = "invalid" if last_reason == "invalid_api_key" else "cooldown"
        else:
            status = "active"
        slots.append(
            GeminiKeySlot(
                index=idx,
                env_name=env_name,
                api_key=api_key,
                fingerprint=fp,
                masked=mask_api_key(api_key),
                status=status,
                cooldown_until=cd_until if rem > 0 else 0.0,
                cooldown_remaining_sec=rem,
                last_error=str(st.get("last_error") or ""),
                last_reason=last_reason,
                fail_count=int(st.get("fail_count") or 0),
                success_count=int(st.get("success_count") or 0),
                last_used_at=str(st.get("last_used_at") or ""),
            )
        )
    return slots


def get_ordered_gemini_keys(
    *,
    env_path: str | Path | None = DEFAULT_ENV_PATH,
    state_path: str | Path = DEFAULT_POOL_STATE_PATH,
    include_os_environ: bool = True,
    include_cooled_down_fallback: bool = True,
) -> list[GeminiKeySlot]:
    """Return healthy keys first (in priority order), followed optionally by cooled-down keys."""
    slots = load_gemini_key_pool(
        env_path=env_path,
        state_path=state_path,
        include_os_environ=include_os_environ,
    )
    active = [s for s in slots if s.status == "active"]
    if not include_cooled_down_fallback:
        return active
    cooled = sorted(
        (s for s in slots if s.status != "active"),
        key=lambda s: (1 if s.status == "invalid" else 0, s.cooldown_until, s.index),
    )
    return active + cooled


def get_primary_gemini_api_key(
    *,
    env_path: str | Path | None = DEFAULT_ENV_PATH,
    state_path: str | Path = DEFAULT_POOL_STATE_PATH,
) -> str:
    """Return the first currently healthy Gemini API key (or empty string if none configured)."""
    ordered = get_ordered_gemini_keys(env_path=env_path, state_path=state_path)
    return ordered[0].api_key if ordered else ""


def has_any_gemini_api_key(
    *,
    env_path: str | Path | None = DEFAULT_ENV_PATH,
) -> bool:
    return bool(_discover_raw_key_pairs(env_path=env_path))


def is_gemini_key_rotatable_error(
    status_code: int | None,
    message: str = "",
) -> tuple[bool, str, int]:
    """Classify whether an HTTP status / exception message means this API key is exhausted or invalid.

    Returns ``(should_rotate, reason_code, cooldown_seconds)``.
    """
    msg_low = str(message or "").lower()

    # Invalid / expired / revoked API key (400 API_KEY_INVALID, 401, 403 leaked/blocked)
    invalid_markers = (
        "api_key_invalid",
        "api key not valid",
        "api key expired",
        "invalid api key",
        "api_key_service_blocked",
        "reported as leaked",
        "key was reported as leaked",
        "consumer_suspended",
    )
    if status_code == 401 or any(m in msg_low for m in invalid_markers):
        return True, "invalid_api_key", COOLDOWN_INVALID_KEY_SECONDS

    # Quota / rate limit (429 or RESOURCE_EXHAUSTED)
    quota_markers = (
        "resource_exhausted",
        "quota exceeded",
        "exceeded your current quota",
        "rate limit",
        "rate_limit",
        "too many requests",
        "http 429",
        "http_429",
        "status: 429",
        "code: 429",
        '"code": 429',
    )
    if status_code == 429 or any(m in msg_low for m in quota_markers):
        return True, "quota_exceeded", COOLDOWN_QUOTA_SECONDS

    # 402 / 403 quota / prepayment credits depleted / permission / billing
    if status_code in {402, 403} or any(
        m in msg_low
        for m in (
            "prepayment credits",
            "credits are depleted",
            "payment required",
            "http 402",
            "http_402",
            "permission_denied",
            "daily limit",
            "billing",
            "http 403",
            "http_403",
        )
    ):
        return True, "billing_or_quota", COOLDOWN_QUOTA_SECONDS

    return False, "", 0


def _extract_error_info(exc: BaseException) -> tuple[int | None, str]:
    if isinstance(exc, GeminiKeyRotatableError):
        return exc.status_code, str(exc)
    if isinstance(exc, urllib.error.HTTPError):
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        return int(exc.code), f"HTTP {exc.code}: {body or exc.reason}"
    status_code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    try:
        code_int = int(status_code) if status_code is not None else None
    except Exception:
        code_int = None
    return code_int, str(exc)


def mark_gemini_key_ok(
    api_key: str,
    *,
    state_path: str | Path = DEFAULT_POOL_STATE_PATH,
) -> None:
    fp = fingerprint_api_key(api_key)
    if not fp:
        return
    with _STATE_LOCK:
        state_map = _load_pool_state(state_path)
        prev = dict(state_map.get(fp) or {})
        prev["cooldown_until"] = 0.0
        prev["last_reason"] = ""
        prev["last_error"] = ""
        prev["success_count"] = int(prev.get("success_count") or 0) + 1
        prev["last_used_at"] = _utc_now_iso()
        state_map[fp] = prev
        _save_pool_state(state_map, state_path)


def mark_gemini_key_exhausted(
    api_key: str,
    *,
    reason: str = "quota_exceeded",
    error_message: str = "",
    cooldown_seconds: int = COOLDOWN_QUOTA_SECONDS,
    total_keys: int = 2,
    state_path: str | Path = DEFAULT_POOL_STATE_PATH,
    now_ts: float | None = None,
) -> None:
    fp = fingerprint_api_key(api_key)
    if not fp:
        return
    now = time.time() if now_ts is None else float(now_ts)
    effective_cd = (
        COOLDOWN_SOLE_KEY_SECONDS
        if total_keys <= 1 and reason != "invalid_api_key"
        else max(10, int(cooldown_seconds))
    )
    # Redact raw key from error string before saving
    safe_err = str(error_message or "")[:260]
    if api_key and api_key in safe_err:
        safe_err = safe_err.replace(api_key, mask_api_key(api_key))

    with _STATE_LOCK:
        state_map = _load_pool_state(state_path)
        prev = dict(state_map.get(fp) or {})
        prev["cooldown_until"] = now + effective_cd
        prev["last_reason"] = reason
        prev["last_error"] = safe_err
        prev["fail_count"] = int(prev.get("fail_count") or 0) + 1
        prev["last_used_at"] = _utc_now_iso()
        state_map[fp] = prev
        _save_pool_state(state_map, state_path)


def reset_gemini_key_cooldowns(
    *,
    state_path: str | Path = DEFAULT_POOL_STATE_PATH,
    reset_hermes_pool: bool = True,
) -> dict[str, Any]:
    with _STATE_LOCK:
        state_map = _load_pool_state(state_path)
        cleared = 0
        for fp, entry in list(state_map.items()):
            d = dict(entry or {})
            if float(d.get("cooldown_until") or 0.0) > 0 or d.get("last_error"):
                cleared += 1
            d["cooldown_until"] = 0.0
            d["last_reason"] = ""
            d["last_error"] = ""
            state_map[fp] = d
        _save_pool_state(state_map, state_path)

    hermes_reset_ok = False
    if reset_hermes_pool:
        hermes_bin = Path("/home/giang-adsup/.local/bin/hermes")
        if hermes_bin.is_file():
            try:
                env = dict(os.environ)
                env.setdefault("HERMES_HOME", str(DEFAULT_HERMES_HOMES[0]))
                proc = subprocess.run(
                    [str(hermes_bin), "auth", "reset", "gemini"],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                hermes_reset_ok = proc.returncode == 0
            except Exception:
                hermes_reset_ok = False
    return {"cleared": cleared, "hermes_reset": hermes_reset_ok}


def execute_with_gemini_keys(
    fn: Callable[[str], T],
    *,
    explicit_api_key: str | None = None,
    purpose: str = "Gemini API",
    env_path: str | Path | None = DEFAULT_ENV_PATH,
    state_path: str | Path = DEFAULT_POOL_STATE_PATH,
    include_os_environ: bool = True,
    quiet: bool = False,
) -> T:
    """Execute ``fn(api_key)`` with automatic failover across all configured Gemini API keys.

    If Key #1 fails with quota exhaustion (HTTP 429 / RESOURCE_EXHAUSTED), HTTP 403 quota/blocked,
    or invalid API key, benches Key #1 and immediately retries with Key #2, Key #3, ...
    """
    ordered_slots = get_ordered_gemini_keys(
        env_path=env_path,
        state_path=state_path,
        include_os_environ=include_os_environ,
        include_cooled_down_fallback=True,
    )

    candidates: list[GeminiKeySlot] = []
    explicit_clean = str(explicit_api_key or "").strip()
    if explicit_clean:
        # Put explicit key first (or move matching slot to front), keeping backup slots behind it
        matched = next((s for s in ordered_slots if s.api_key == explicit_clean), None)
        if matched is not None:
            candidates.append(matched)
            candidates.extend(s for s in ordered_slots if s.api_key != explicit_clean)
        else:
            candidates.append(
                GeminiKeySlot(
                    index=0,
                    env_name="EXPLICIT_API_KEY",
                    api_key=explicit_clean,
                    fingerprint=fingerprint_api_key(explicit_clean),
                    masked=mask_api_key(explicit_clean),
                )
            )
            candidates.extend(ordered_slots)
    else:
        candidates = ordered_slots

    if not candidates:
        raise RuntimeError(
            "Chưa cấu hình GEMINI_API_KEY (hoặc GEMINI_API_KEY_2, ...) trong TiktokNews/.env."
        )

    total_keys = len(candidates)
    last_exc: BaseException | None = None

    for pos, slot in enumerate(candidates):
        try:
            result = fn(slot.api_key)
            mark_gemini_key_ok(slot.api_key, state_path=state_path)
            return result
        except BaseException as exc:
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            code, err_text = _extract_error_info(exc)
            if isinstance(exc, GeminiKeyRotatableError):
                should_rotate = True
                reason = exc.reason
                cooldown_sec = exc.cooldown_seconds
            else:
                should_rotate, reason, cooldown_sec = is_gemini_key_rotatable_error(code, err_text)

            if not should_rotate:
                raise

            last_exc = exc
            mark_gemini_key_exhausted(
                slot.api_key,
                reason=reason,
                error_message=err_text,
                cooldown_seconds=cooldown_sec,
                total_keys=total_keys,
                state_path=state_path,
            )
            if pos + 1 < total_keys:
                nxt = candidates[pos + 1]
                if not quiet:
                    print(
                        f"⚠️ [Gemini Key Pool] {purpose}: {slot.env_name} ({slot.masked}) "
                        f"hết quota/lỗi ({reason}) → tự động chuyển sang {nxt.env_name} ({nxt.masked})..."
                    )
                continue
            break

    if last_exc is not None:
        raise RuntimeError(
            f"Tất cả {total_keys} Gemini API Key đều hết quota hoặc lỗi ({purpose}). Lỗi cuối: {last_exc}"
        ) from last_exc
    raise RuntimeError(f"Không có Gemini API Key khả dụng ({purpose}).")


def _rewrite_dotenv_gemini_keys(
    env_file: Path,
    keys: Sequence[str],
    *,
    remove_google_api_key_duplicates: bool = False,
) -> None:
    """Update ``GEMINI_API_KEY``, ``GEMINI_API_KEY_2``, ... cleanly inside an ``.env`` file."""
    clean_keys = parse_raw_keys_input(keys)
    existing_lines: list[str] = []
    if env_file.is_file():
        existing_lines = env_file.read_text(encoding="utf-8", errors="replace").splitlines()

    managed_pattern = re.compile(
        r"^\s*(?:export\s+)?("
        r"GEMINI_API_KEYS|GEMINI_API_KEY(?:_\d+)?"
        + (r"|GOOGLE_API_KEY(?:_\d+)?" if remove_google_api_key_duplicates else r"")
        + r")\s*="
    )

    kept_lines: list[str] = []
    inserted = False
    new_block: list[str] = []
    for idx, k in enumerate(clean_keys, start=1):
        var_name = "GEMINI_API_KEY" if idx == 1 else f"GEMINI_API_KEY_{idx}"
        new_block.append(f"{var_name}={k}")

    for line in existing_lines:
        s = line.strip()
        if not s.startswith("#") and managed_pattern.match(line):
            if not inserted:
                kept_lines.extend(new_block)
                inserted = True
            continue
        kept_lines.append(line)

    if not inserted and new_block:
        if kept_lines and kept_lines[-1].strip():
            kept_lines.append("")
        kept_lines.extend(new_block)

    env_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = env_file.with_suffix(".env.tmp")
    tmp.write_text("\n".join(kept_lines).rstrip("\n") + "\n", encoding="utf-8")
    tmp.replace(env_file)


def sync_gemini_keys_to_hermes(
    keys: Sequence[str] | None = None,
    *,
    env_path: str | Path | None = DEFAULT_ENV_PATH,
    hermes_homes: Sequence[str | Path] = DEFAULT_HERMES_HOMES,
) -> dict[str, Any]:
    """Sync all configured Gemini keys into Hermes Agent's ``.env`` files.

    Hermes's native ``CredentialPool`` (``agent/credential_pool.py``) automatically ingests
    ``GEMINI_API_KEY``, ``GEMINI_API_KEY_2``, ``GEMINI_API_KEY_3``... from ``$HERMES_HOME/.env``
    and rotates across them in-session whenever HTTP 429 occurs.
    Duplicate ``GOOGLE_API_KEY`` lines in Hermes ``.env`` are stripped so Hermes never wastes a
    failover retry on the same key under two variable names.
    """
    if keys is None:
        clean_keys = [k for _, k in _discover_raw_key_pairs(env_path=env_path)]
    else:
        clean_keys = parse_raw_keys_input(keys)

    synced_paths: list[str] = []
    errors: list[str] = []

    for home in hermes_homes:
        home_path = Path(home)
        if not home_path.is_dir():
            continue
        target_env = home_path / ".env"
        # Sync to existing .env or primary Hermes home
        if not target_env.is_file() and home_path != Path(DEFAULT_HERMES_HOMES[0]):
            continue
        try:
            _rewrite_dotenv_gemini_keys(
                target_env,
                clean_keys,
                remove_google_api_key_duplicates=True,
            )
            synced_paths.append(str(target_env))
        except Exception as exc:
            errors.append(f"{target_env}: {exc}")

    return {
        "key_count": len(clean_keys),
        "synced_paths": synced_paths,
        "hermes_synced": len(synced_paths) > 0 and not errors,
        "errors": errors,
    }


def save_gemini_key_pool(
    keys: str | Sequence[str],
    *,
    env_path: str | Path = DEFAULT_ENV_PATH,
    state_path: str | Path = DEFAULT_POOL_STATE_PATH,
    sync_hermes: bool = True,
) -> dict[str, Any]:
    """Persist updated Gemini API keys list to ``TiktokNews/.env``, update ``os.environ``, and sync Hermes."""
    clean_keys = parse_raw_keys_input(keys)
    if not clean_keys:
        raise ValueError("Danh sách Gemini API Key trống hoặc không hợp lệ (mỗi key tối thiểu 12 ký tự).")

    target_env = Path(env_path)
    _rewrite_dotenv_gemini_keys(target_env, clean_keys, remove_google_api_key_duplicates=False)

    # Update current process os.environ immediately
    os.environ.pop("GEMINI_API_KEYS", None)
    os.environ.pop("GEMINI_API_KEY", None)
    os.environ.pop("GEMINI_API_KEY_1", None)
    for n in range(2, MAX_NUMBERED_KEYS + 1):
        os.environ.pop(f"GEMINI_API_KEY_{n}", None)
    for idx, k in enumerate(clean_keys, start=1):
        var_name = "GEMINI_API_KEY" if idx == 1 else f"GEMINI_API_KEY_{idx}"
        os.environ[var_name] = k

    hermes_info = (
        sync_gemini_keys_to_hermes(clean_keys, env_path=target_env)
        if sync_hermes
        else {"key_count": len(clean_keys), "synced_paths": [], "hermes_synced": False, "errors": []}
    )
    slots = load_gemini_key_pool(env_path=target_env, state_path=state_path)
    return {
        "keys": [s.to_public_dict() for s in slots],
        "total": len(slots),
        "active_count": sum(1 for s in slots if s.status == "active"),
        "hermes_sync": hermes_info,
    }


def get_gemini_key_pool_status(
    *,
    env_path: str | Path = DEFAULT_ENV_PATH,
    state_path: str | Path = DEFAULT_POOL_STATE_PATH,
    hermes_homes: Sequence[str | Path] = DEFAULT_HERMES_HOMES,
) -> dict[str, Any]:
    """Return full masked status of the Gemini key pool and whether Hermes `.env` matches."""
    slots = load_gemini_key_pool(env_path=env_path, state_path=state_path)
    local_fps = [s.fingerprint for s in slots]

    hermes_env_path = ""
    hermes_fps: list[str] = []
    for home in hermes_homes:
        cand = Path(home) / ".env"
        if cand.is_file():
            hermes_env_path = str(cand)
            hermes_pairs = _discover_raw_key_pairs(env_path=cand, include_os_environ=False)
            hermes_fps = [fingerprint_api_key(k) for _, k in hermes_pairs]
            break

    return {
        "keys": [s.to_public_dict() for s in slots],
        "total": len(slots),
        "active_count": sum(1 for s in slots if s.status == "active"),
        "cooldown_count": sum(1 for s in slots if s.status != "active"),
        "hermes_env_path": hermes_env_path,
        "hermes_key_count": len(hermes_fps),
        "hermes_in_sync": bool(hermes_env_path) and hermes_fps == local_fps,
    }
