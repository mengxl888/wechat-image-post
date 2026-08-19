#!/usr/bin/env python3
"""Safely generate and edit raster assets through the QianFlow image API."""

from __future__ import annotations

import argparse
import base64
import binascii
import contextlib
import hashlib
import http.client
import ipaddress
import json
import math
import os
import re
import threading
import socket
import ssl
import sys
import tempfile
import time
import uuid
import warnings
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

try:
    from PIL import Image, ImageFile, ImageOps, UnidentifiedImageError
except ImportError as exc:  # pragma: no cover - environment-specific
    raise SystemExit("Pillow is required: install the 'Pillow' package before using this Skill.") from exc


API_BASE = "https://img.bestsvps.com/v1"
API_HOST = "img.bestsvps.com"
STATE_SCHEMA = 2
RESULT_SCHEMA = 1
MAX_JSON_BYTES = 40 * 1024 * 1024
MAX_PROMPT_CHARS = 20_000
MAX_DIMENSION = 16_384
MAX_STATUS_CHARS = 64
REPARSE_POINT = 0x400

ALLOWED_SIZES = {
    "1024x1024", "1216x832", "832x1216", "1152x864", "864x1152",
    "1120x896", "896x1120", "1344x768", "768x1344", "1536x640",
    "1248x1248", "1536x1024", "1024x1536", "1440x1088", "1088x1440",
    "1392x1120", "1120x1392", "1664x928", "928x1664", "1904x816",
    "2480x2480", "3056x2032", "2032x3056", "2880x2160", "2160x2880",
    "2784x2224", "2224x2784", "3312x1872", "1872x3312", "3808x1632",
}

PENDING_STATUSES = {"queued", "pending", "submitted", "running", "processing", "in_progress"}
SUCCESS_STATUSES = {"succeeded", "success", "completed", "complete", "done"}
FAILURE_STATUSES = {"failed", "error", "cancelled", "canceled", "expired"}
RETRYABLE_HTTP = {408, 425, 429, 500, 502, 503, 504}
TASK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
SECRET_PATTERNS = (
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{8,}"),
    re.compile(r"(?i)(?<![A-Za-z0-9])(?:sk|rk|pk)-[A-Za-z0-9_-]{12,}"),
)
GENERATED_TEXT_PATTERNS = (
    re.compile(r"(?:排版|渲染|生成|写上|写入|显示|添加|放入|包含).{0,16}(?:中文|文字|标题|文案|字幕|字样)"),
    re.compile(r"(?:中文|文字|标题|文案|字幕|字样).{0,16}(?:排版|渲染|写在|写入|放在|显示|添加|生成)"),
    re.compile(r"(?:把|将).{1,48}(?:写到|写在|写上|印到|印在|印上).{0,16}(?:图|图片|画面|海报|封面)(?:上|中|里)?"),
    re.compile(r"(?:在)?(?:图|图片|画面|海报|封面)(?:上|中|里).{0,12}(?:写上|写着|写有|印上).{1,80}"),
    re.compile(r"(?:写到|写在|写上|印到|印在|印上).{0,16}(?:图|图片|画面|海报|封面)(?:上|中|里)?"),
    re.compile(r"(?:把|将)?(?:中文|文字|标题|文案|字幕|字样).{0,16}(?:标到|标在|标上|加到|加在|加上|放到|放在|贴到|贴在|嵌入).{0,16}(?:图|图片|画面|海报|封面)(?:上|中|里)?"),
    re.compile(r"(?:把|将)(?:[\"'“‘][^\"'”’]{1,80}[\"'”’]|[A-Z0-9][A-Z0-9 &!?.-]{1,48}).{0,8}(?:画到|画在|画上|标到|标在|标上|加到|加在|加上|放到|放在|贴到|贴在|嵌入).{0,16}(?:图|图片|画面|海报|封面)(?:上|中|里)?"),
    re.compile(r"(?:在)?(?:图|图片|画面|海报|封面)(?:上|中|里).{0,12}(?:加上|放上|贴上|嵌入).{0,8}(?:[\"'“‘][^\"'”’]{1,80}[\"'”’]|[A-Z0-9][A-Z0-9 &!?.-]{1,48})"),
    re.compile(r"最终.{0,8}(?:中文|标题|文案|文字)"),
    re.compile(r"(?:标题|文案|文字内容)\s*[：:]"),
    re.compile(r"(?i)\b(?:generate|render|typeset|write|display|add|include|place)\b.{0,48}\b(?:chinese|text|words|headline|copy|caption|lettering)\b"),
    re.compile(r"(?i:\b(?:generate|render|typeset|write|display|print|show)\b).{0,16}(?:[\"'“‘][^\"'”’]{1,80}[\"'”’]|[A-Z0-9][A-Z0-9 &!?.-]{1,48}|[\u4e00-\u9fff]{2,})"),
    re.compile(r"(?i:\b(?:sign|poster|banner|label)\s+(?:saying|reading)\b).{0,8}(?:[\"'“‘][^\"'”’]{1,80}[\"'”’]|[A-Z0-9][A-Z0-9 &!?.-]{1,48}|[\u4e00-\u9fff]{2,})"),
)
VOLATILE_ASSET_QUERY_KEYS = {
    "access_token", "auth", "authorization", "expires", "expiry", "exp",
    "policy", "signature", "sig", "token",
}
HEX_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
RFC3339_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
LOCAL_STATUSES = {
    "prepared", "submitting", "accepted", "processing",
    "downloading", "timeout", "incomplete", "complete", "failed",
    "unknown_status", "shape_error", "ambiguous", "rejected",
}
DEFINITIVE_REJECTION_HTTP = {400, 401, 403, 404, 405, 415, 422}


class SkillError(Exception):
    def __init__(
        self,
        kind: str,
        message: str,
        *,
        exit_code: int = 2,
        http_status: int | None = None,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.exit_code = exit_code
        self.http_status = http_status
        self.retryable = retryable
        self.details = details or {}


class JsonArgumentParser(argparse.ArgumentParser):
    """Turn argparse failures into the CLI's single JSON error contract."""

    def error(self, message: str) -> None:
        raise SkillError("input", message, exit_code=2)


@dataclass
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def print_json(value: Any, pretty: bool = False) -> None:
    json.dump(value, sys.stdout, ensure_ascii=False, indent=2 if pretty else None, sort_keys=pretty)
    sys.stdout.write("\n")


def error_envelope(operation: str, exc: SkillError) -> dict[str, Any]:
    error: dict[str, Any] = {
        "kind": exc.kind,
        "message": exc.message,
        "retryable": exc.retryable,
    }
    if exc.http_status is not None:
        error["http_status"] = exc.http_status
    if exc.details:
        error["details"] = exc.details
    return {"schema_version": 1, "ok": False, "operation": operation, "error": error}


def strip_url_query(raw_url: str) -> str:
    try:
        parsed = urlsplit(raw_url)
    except ValueError:
        return "<invalid-url>"
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))


def stable_asset_url_identity(raw_url: str) -> str:
    """Keep stable identity parameters while removing only known signing material."""
    try:
        parsed = urlsplit(raw_url)
        stable_pairs = []
        for key, value in parse_qsl(parsed.query, keep_blank_values=True):
            lowered = key.lower()
            if (
                lowered in VOLATILE_ASSET_QUERY_KEYS
                or lowered.startswith("x-amz-")
                or lowered.startswith("x-goog-")
            ):
                continue
            stable_pairs.append((key, value))
        stable_pairs.sort()
        query = urlencode(stable_pairs, doseq=True)
        return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path, query, ""))
    except (TypeError, ValueError):
        return raw_url


def validate_model(model: str | None) -> str:
    model = (model or os.environ.get("QIANFLOW_IMAGE_MODEL") or "").strip()
    if not model:
        raise SkillError("input", "Provide --model or set QIANFLOW_IMAGE_MODEL.")
    if len(model) > 200 or any(ord(char) < 32 for char in model):
        raise SkillError("input", "The model ID is invalid.")
    return model


def read_prompt(args: argparse.Namespace, *, active_key: str = "") -> tuple[str, str]:
    if args.prompt_file:
        path = Path(args.prompt_file).expanduser()
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise SkillError("input", f"Cannot read prompt file: {path}") from exc
        if len(raw) > MAX_PROMPT_CHARS * 4 + 4:
            raise SkillError("input", f"Prompt file exceeds the {MAX_PROMPT_CHARS}-character limit.")
        try:
            prompt = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise SkillError("input", "Prompt file must be UTF-8.") from exc
    else:
        prompt = args.prompt or ""
    prompt = prompt.strip()
    if not prompt:
        raise SkillError("input", "The prompt cannot be empty.")
    if len(prompt) > MAX_PROMPT_CHARS:
        raise SkillError("input", f"Prompt exceeds the {MAX_PROMPT_CHARS}-character limit.")

    if active_key and active_key in prompt:
        raise SkillError("privacy", "The prompt contains the active API key; redact it before sending.")
    for pattern in SECRET_PATTERNS:
        if pattern.search(prompt):
            raise SkillError("privacy", "The prompt appears to contain a credential; redact it before sending.")
    if prompt_requests_generated_text(prompt) and not getattr(args, "allow_generated_text", False):
        raise SkillError(
            "privacy",
            "The prompt asks the image model to render final text. Use a deterministic text layer, or explicitly acknowledge standalone generated lettering with --allow-generated-text.",
        )
    return prompt, sha256_bytes(prompt.encode("utf-8"))


def prompt_requests_generated_text(prompt: str) -> bool:
    negative_tail = re.compile(r"(?i)(?:不要|不得|禁止|避免|不含|无|no|not|without|avoid|do\s+not|don't)\s*$")
    negative_inside = re.compile(
        r"(?i)(?:不要|不得|禁止|避免|不含|无|no|not|without|avoid|do\s+not|don't).{0,12}(?:中文|文字|标题|文案|字幕|字样|chinese|text|words|headline|copy|caption|lettering)"
    )
    for pattern in GENERATED_TEXT_PATTERNS:
        for match in pattern.finditer(prompt):
            before = prompt[max(0, match.start() - 18):match.start()]
            if negative_tail.search(before) or negative_inside.search(match.group(0)):
                continue
            return True
    return False


def load_api_key(*, fixture: bool) -> str:
    if fixture:
        return "fixture-key-not-sent"
    raw_key = os.environ.get("QIANFLOW_API_KEY", "")
    if raw_key != raw_key.strip():
        raise SkillError("credential", "QIANFLOW_API_KEY must not contain leading or trailing whitespace.", exit_code=3)
    key = raw_key
    if not key or key.lower() in {"sk-xxx", "your-api-key", "placeholder"}:
        raise SkillError("credential", "Set QIANFLOW_API_KEY before calling QianFlow.", exit_code=3)
    if any(ord(char) < 33 for char in key):
        raise SkillError("credential", "QIANFLOW_API_KEY contains invalid whitespace.", exit_code=3)
    return key


def is_reparse_point(path: Path) -> bool:
    try:
        stat_result = os.lstat(path)
    except OSError:
        return False
    attrs = getattr(stat_result, "st_file_attributes", 0)
    return bool(attrs & REPARSE_POINT) or path.is_symlink()


def assert_no_reparse_ancestors(path: Path) -> None:
    cursor = path.absolute()
    while True:
        if is_reparse_point(cursor):
            raise SkillError("filesystem", f"Refusing a symlink or reparse-point path: {cursor}")
        if cursor == cursor.parent:
            break
        cursor = cursor.parent


def ensure_safe_directory(path: Path) -> Path:
    path = path.expanduser().absolute()
    assert_no_reparse_ancestors(path)
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise SkillError("filesystem", f"Cannot create output directory: {path}") from exc
    # Recheck every component after mkdir to catch a junction inserted during creation.
    assert_no_reparse_ancestors(path)
    if not path.is_dir():
        raise SkillError("filesystem", f"Output path is not a directory: {path}")
    return path.resolve()


@contextlib.contextmanager
def exclusive_file_lock(lock_path: Path, *, busy_message: str) -> Iterator[None]:
    if lock_path.exists() and is_reparse_point(lock_path):
        raise SkillError("state", "Refusing a symlink or reparse-point task lock.", exit_code=5)
    flags = os.O_RDWR | os.O_CREAT
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(lock_path, flags, 0o600)
    except OSError as exc:
        raise SkillError("state", "Cannot open the QianFlow task lock.", exit_code=5) from exc

    handle = os.fdopen(descriptor, "r+b", buffering=0)
    locked = False
    try:
        if os.fstat(handle.fileno()).st_size == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            locked = True
        except (BlockingIOError, OSError) as exc:
            raise SkillError(
                "state",
                busy_message,
                exit_code=5,
            ) from exc
        yield
    finally:
        if locked:
            try:
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        handle.close()


@contextlib.contextmanager
def exclusive_task_lock(private_dir: Path) -> Iterator[None]:
    """Hold a non-blocking lock for one task directory."""

    with exclusive_file_lock(
        private_dir / ".qianflow.lock",
        busy_message="Another process is already using this QianFlow task directory; wait and resume it instead of submitting again.",
    ):
        yield


@contextlib.contextmanager
def exclusive_creation_lock() -> Iterator[None]:
    """Serialize creation POSTs independently of process temp settings."""

    busy = "Another QianFlow creation request is being submitted; wait before retrying this prepared task."
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.ReleaseMutex.argtypes = [wintypes.HANDLE]
        kernel32.ReleaseMutex.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.CreateMutexW(None, False, "Global\\QianFlowImagegenCreate-v1")
        if not handle:
            raise SkillError("state", "Cannot create the QianFlow global creation lock.", exit_code=5)
        acquired = False
        try:
            wait_result = kernel32.WaitForSingleObject(handle, 0)
            if wait_result in {0x00000000, 0x00000080}:  # acquired or abandoned
                acquired = True
            elif wait_result == 0x00000102:  # WAIT_TIMEOUT
                raise SkillError("state", busy, exit_code=5)
            else:
                raise SkillError("state", "Cannot acquire the QianFlow global creation lock.", exit_code=5)
            yield
        finally:
            if acquired:
                kernel32.ReleaseMutex(handle)
            kernel32.CloseHandle(handle)
        return

    # POSIX: use the fixed system temp root, not TMPDIR or tempfile.gettempdir().
    uid = os.geteuid() if hasattr(os, "geteuid") else os.getuid()
    lock_dir = ensure_safe_directory(Path("/tmp") / f"qianflow-imagegen-locks-{uid}")
    if lock_dir.stat().st_uid != uid:
        raise SkillError("state", "The QianFlow global lock directory has an unsafe owner.", exit_code=5)
    try:
        lock_dir.chmod(0o700)
    except OSError as exc:
        raise SkillError("state", "Cannot secure the QianFlow global lock directory.", exit_code=5) from exc
    with exclusive_file_lock(lock_dir / "global-create.lock", busy_message=busy):
        yield


def atomic_write_json(path: Path, value: Any) -> None:
    assert_no_reparse_ancestors(path.parent)
    path.parent.mkdir(parents=True, exist_ok=True)
    assert_no_reparse_ancestors(path.parent)
    if path.exists() and is_reparse_point(path):
        raise SkillError("filesystem", f"Refusing to replace a symlink or reparse-point file: {path}", exit_code=5)
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    fd, temp_name = tempfile.mkstemp(prefix=".qianflow-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        assert_no_reparse_ancestors(path.parent)
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def read_json_file(path: Path, *, max_bytes: int = 2 * 1024 * 1024) -> Any:
    if is_reparse_point(path):
        raise SkillError("filesystem", f"Refusing a symlink or reparse-point JSON file: {path}", exit_code=5)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise SkillError("filesystem", f"Cannot read JSON file: {path}") from exc
    if len(raw) > max_bytes:
        raise SkillError("shape", f"JSON file is too large: {path}", exit_code=5)
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SkillError("shape", f"Invalid JSON file: {path}", exit_code=5) from exc


def safe_task_id(value: Any) -> str:
    if not isinstance(value, str) or not TASK_ID_RE.fullmatch(value):
        raise SkillError("shape", "The API returned an invalid or missing task_id.", exit_code=5)
    return value


def normalize_status(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    token = value.strip()
    if not token:
        return None
    if len(token) > MAX_STATUS_CHARS or not re.fullmatch(r"[A-Za-z0-9 _-]+", token):
        raise SkillError("shape", "QianFlow returned an invalid or oversized task status.", exit_code=5)
    return re.sub(r"[\s-]+", "_", token.lower())


def value_at(data: Any, path: tuple[str, ...]) -> Any:
    current = data
    for key in path:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def parse_models(data: Any) -> list[str]:
    candidates = [
        value_at(data, ("data",)),
        value_at(data, ("models",)),
        value_at(data, ("result", "data")),
        value_at(data, ("result", "models")),
        data if isinstance(data, list) else None,
    ]
    collection = next((item for item in candidates if isinstance(item, list)), None)
    if collection is None:
        raise SkillError("shape", "The model response has no recognized model list.", exit_code=5)
    result: list[str] = []
    for item in collection:
        model_id: Any = item if isinstance(item, str) else None
        if isinstance(item, dict):
            for key in ("id", "model_id", "model", "name"):
                if isinstance(item.get(key), str):
                    model_id = item[key]
                    break
        if isinstance(model_id, str):
            model_id = model_id.strip()
            if model_id and model_id not in result:
                result.append(model_id)
    if not result:
        raise SkillError("shape", "The model response contains no usable model IDs.", exit_code=5)
    return result


def parse_task_id(data: Any) -> str | None:
    candidates = [
        value_at(data, ("task_id",)),
        value_at(data, ("data", "task_id")),
        value_at(data, ("task", "id")),
        value_at(data, ("result", "task_id")),
    ]
    for value in candidates:
        if value is not None:
            return safe_task_id(value)
    return None


def parse_status(data: Any) -> str | None:
    for path in (
        ("status",), ("state",), ("task", "status"), ("task", "state"),
        ("data", "status"), ("data", "state"), ("result", "status"), ("result", "state"),
    ):
        status = normalize_status(value_at(data, path))
        if status:
            return status
    return None


@dataclass(frozen=True)
class ImageCandidate:
    kind: str
    value: str
    mime: str | None = None


def candidate_fingerprint(candidate: ImageCandidate) -> str:
    value = stable_asset_url_identity(candidate.value) if candidate.kind == "url" else candidate.value
    return sha256_bytes((candidate.kind + "\0" + value).encode("utf-8"))


def candidate_fingerprints(candidates: list[ImageCandidate]) -> list[str]:
    """Preserve signed-URL stability, but never merge ambiguous same-identity items."""
    stable = [candidate_fingerprint(candidate) for candidate in candidates]
    counts: dict[str, int] = {}
    for value in stable:
        counts[value] = counts.get(value, 0) + 1
    result: list[str] = []
    for candidate, value in zip(candidates, stable):
        if counts[value] > 1 and candidate.kind == "url":
            value = sha256_bytes((candidate.kind + "\0" + candidate.value).encode("utf-8"))
        result.append(value)
    return result


def candidates_from_container(container: Any, *, limit: int) -> list[ImageCandidate]:
    items = container if isinstance(container, list) else [container]
    found: list[ImageCandidate] = []
    seen: set[tuple[str, str]] = set()
    for item in items:
        candidate: ImageCandidate | None = None
        if isinstance(item, str):
            if item.startswith("data:image/"):
                candidate = ImageCandidate("data_url", item)
            elif item.startswith("https://"):
                candidate = ImageCandidate("url", item)
        elif isinstance(item, dict):
            if isinstance(item.get("url"), str):
                candidate = ImageCandidate("url", item["url"])
            elif isinstance(item.get("image_url"), str):
                candidate = ImageCandidate("url", item["image_url"])
            elif isinstance(item.get("b64_json"), str):
                candidate = ImageCandidate("base64", item["b64_json"])
            elif isinstance(item.get("base64"), str):
                candidate = ImageCandidate("base64", item["base64"])
            elif isinstance(item.get("data_url"), str):
                candidate = ImageCandidate("data_url", item["data_url"])
        if candidate and (candidate.kind, candidate.value) not in seen:
            seen.add((candidate.kind, candidate.value))
            found.append(candidate)
            if len(found) > limit:
                break
    return found


def parse_image_candidates(data: Any, *, limit: int = 4) -> list[ImageCandidate]:
    paths = (
        ("data",), ("images",), ("output",),
        ("result", "data"), ("result", "images"), ("result", "output"),
        ("data", "images"), ("data", "output"),
    )
    for path in paths:
        container = value_at(data, path)
        found = candidates_from_container(container, limit=limit) if container is not None else []
        if found:
            return found
    return []


def resolve_host(host: str, *, deadline: float | None) -> list[Any]:
    if deadline is None:
        try:
            return socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise SkillError("network", f"Cannot resolve host: {host}", exit_code=4) from exc
    result: list[Any] = []
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            result.extend(socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM))
        except BaseException as exc:  # captured and converted in the calling thread
            errors.append(exc)

    thread = threading.Thread(target=worker, name="qianflow-dns", daemon=True)
    thread.start()
    thread.join(deadline_timeout(deadline, 300.0))
    if thread.is_alive():
        raise SkillError("timeout", "DNS resolution exceeded the operation deadline.", exit_code=6, retryable=True)
    if errors:
        raise SkillError("network", f"Cannot resolve host: {host}", exit_code=4) from errors[0]
    return result


def validate_public_https_url(
    raw_url: str,
    *,
    fixture: bool,
    purpose: str,
    deadline: float | None = None,
) -> tuple[str, str, list[tuple[int, int, int, Any]]]:
    try:
        parsed = urlsplit(raw_url)
        parsed_port = parsed.port
        parsed_host = parsed.hostname
    except ValueError as exc:
        raise SkillError("input", f"Invalid {purpose} URL.", exit_code=2) from exc
    if parsed.scheme.lower() != "https":
        raise SkillError("input", f"{purpose.capitalize()} URLs must use HTTPS.")
    if parsed.username or parsed.password or parsed.fragment:
        raise SkillError("input", f"{purpose.capitalize()} URLs cannot contain credentials or fragments.")
    if parsed_port not in (None, 443):
        raise SkillError("input", f"{purpose.capitalize()} URLs must use port 443.")
    host = (parsed_host or "").rstrip(".").lower()
    if not host or host == "localhost" or host.endswith(".localhost"):
        raise SkillError("input", f"Invalid {purpose} host.")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise SkillError("input", f"IP-literal {purpose} URLs are not allowed.")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise SkillError("input", f"Invalid {purpose} host.") from exc
    if fixture:
        return raw_url, host, []
    infos = resolve_host(host, deadline=deadline)
    addresses: list[tuple[int, int, int, Any]] = []
    seen: set[tuple[int, str]] = set()
    for family, socktype, proto, _canonname, sockaddr in infos:
        address = sockaddr[0]
        identity = (family, address)
        if identity in seen:
            continue
        seen.add(identity)
        ip = ipaddress.ip_address(address)
        if not ip.is_global:
            raise SkillError("network", f"Unsafe {purpose} host address rejected: {host}", exit_code=4)
        addresses.append((family, socktype, proto, sockaddr))
    if not addresses:
        raise SkillError("network", f"No addresses returned for {purpose} host: {host}", exit_code=4)
    return raw_url, host, addresses


class ResolvedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS connection pinned to a prevalidated DNS snapshot and deadline."""

    def __init__(
        self,
        host: str,
        addresses: list[tuple[int, int, int, Any]],
        *,
        timeout: float,
        context: ssl.SSLContext,
        deadline: float | None,
    ) -> None:
        super().__init__(host, 443, timeout=timeout, context=context)
        self._resolved_addresses = addresses
        self._operation_deadline = deadline

    def connect(self) -> None:
        last_error: OSError | None = None
        for family, socktype, proto, sockaddr in self._resolved_addresses:
            raw_socket: socket.socket | None = None
            tls_socket: ssl.SSLSocket | None = None
            try:
                raw_socket = socket.socket(family, socktype, proto)
                raw_socket.settimeout(deadline_timeout(self._operation_deadline, float(self.timeout)))
                raw_socket.connect(sockaddr)
                raw_socket.settimeout(deadline_timeout(self._operation_deadline, float(self.timeout)))
                tls_socket = self._context.wrap_socket(raw_socket, server_hostname=self.host)
                tls_socket.settimeout(deadline_timeout(self._operation_deadline, float(self.timeout)))
                self.sock = tls_socket
                return
            except SkillError:
                if tls_socket is not None:
                    try:
                        tls_socket.close()
                    except OSError:
                        pass
                elif raw_socket is not None:
                    try:
                        raw_socket.close()
                    except OSError:
                        pass
                raise
            except (OSError, TimeoutError) as exc:
                last_error = exc
                if tls_socket is not None:
                    try:
                        tls_socket.close()
                    except OSError:
                        pass
                elif raw_socket is not None:
                    try:
                        raw_socket.close()
                    except OSError:
                        pass
        if last_error is not None:
            raise last_error
        raise OSError("No validated address is available for the HTTPS connection.")


class LiveTransport:
    def __init__(self, api_key: str, *, timeout: float = 30.0) -> None:
        self.api_key = api_key
        self.timeout = timeout
        self.context = ssl.create_default_context()

    def api_request(
        self,
        method: str,
        path: str,
        body: bytes | None = None,
        idempotency_key: str | None = None,
        deadline: float | None = None,
    ) -> HttpResponse:
        if not path.startswith("/v1/") and path != "/v1/models":
            raise SkillError("network", "Refusing an API path outside /v1.", exit_code=4)
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.api_key}",
            "User-Agent": "qianflow-imagegen-skill/1",
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
            headers["Content-Length"] = str(len(body))
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        request_timeout = deadline_timeout(deadline, self.timeout)
        _, _, addresses = validate_public_https_url(
            API_BASE + "/models",
            fixture=False,
            purpose="API",
            deadline=deadline,
        )
        connection = ResolvedHTTPSConnection(
            API_HOST,
            addresses,
            timeout=request_timeout,
            context=self.context,
            deadline=deadline,
        )
        try:
            connection.request(method, path, body=body, headers=headers)
            refresh_connection_timeout(connection, deadline, self.timeout)
            response = connection.getresponse()
            response_headers = {key.lower(): value for key, value in response.getheaders()}
            if response_headers.get("content-encoding", "identity").lower() not in {"", "identity"}:
                raise SkillError("http", "Compressed API responses are not accepted.", exit_code=4)
            response_body = read_limited(
                response,
                MAX_JSON_BYTES,
                deadline=deadline,
                connection=connection,
                configured_timeout=self.timeout,
            )
            return HttpResponse(response.status, response_headers, response_body)
        except (OSError, TimeoutError, http.client.HTTPException) as exc:
            raise SkillError("transport", "QianFlow API transport failed; the task state may be ambiguous.", exit_code=4, retryable=True) from exc
        finally:
            connection.close()

    def asset_request(
        self,
        raw_url: str,
        max_bytes: int,
        *,
        deadline: float | None = None,
        resolved_addresses: list[tuple[int, int, int, Any]] | None = None,
    ) -> HttpResponse:
        parsed = urlsplit(raw_url)
        host = (parsed.hostname or "").rstrip(".").lower().encode("idna").decode("ascii")
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        request_timeout = deadline_timeout(deadline, self.timeout)
        addresses = resolved_addresses
        if not addresses:
            _, validated_host, addresses = validate_public_https_url(
                raw_url,
                fixture=False,
                purpose="asset",
                deadline=deadline,
            )
            if validated_host != host:
                raise SkillError("download", "Asset hostname changed during validation.", exit_code=8)
        connection = ResolvedHTTPSConnection(
            host,
            addresses,
            timeout=request_timeout,
            context=self.context,
            deadline=deadline,
        )
        try:
            connection.connect()
            if connection.sock is None:
                raise SkillError("download", "Unable to verify the asset connection peer.", exit_code=8)
            peer = ipaddress.ip_address(connection.sock.getpeername()[0])
            if not peer.is_global:
                raise SkillError("download", f"Unsafe connected peer rejected for asset host: {host}", exit_code=8)
            connection.request("GET", path, headers={"Accept": "image/png,image/jpeg,image/webp", "User-Agent": "qianflow-imagegen-skill/1"})
            refresh_connection_timeout(connection, deadline, self.timeout)
            response = connection.getresponse()
            headers = {key.lower(): value for key, value in response.getheaders()}
            if 300 <= response.status < 400:
                raise SkillError("download", f"Asset redirects are not allowed for host: {host}", exit_code=8)
            if response.status != 200:
                raise SkillError("download", f"Asset host returned HTTP {response.status}: {host}", exit_code=8)
            if headers.get("content-encoding", "identity").lower() not in {"", "identity"}:
                raise SkillError("download", f"Compressed asset responses are not accepted: {host}", exit_code=8)
            length_header = headers.get("content-length")
            if length_header:
                try:
                    length = int(length_header)
                except ValueError as exc:
                    raise SkillError("download", f"Invalid Content-Length from asset host: {host}", exit_code=8) from exc
                if length <= 0 or length > max_bytes:
                    raise SkillError("download", f"Asset exceeds the byte limit or is empty: {host}", exit_code=8)
            body = read_limited(
                response,
                max_bytes,
                deadline=deadline,
                connection=connection,
                configured_timeout=self.timeout,
            )
            result = HttpResponse(response.status, headers, body)
            validate_asset_http_response(result, host, max_bytes)
            return result
        except SkillError:
            raise
        except (OSError, TimeoutError, http.client.HTTPException, ssl.SSLError) as exc:
            raise SkillError("download", f"Asset download failed from host: {host}", exit_code=8, retryable=True) from exc
        finally:
            connection.close()


class FixtureTransport:
    def __init__(self, fixture_path: Path) -> None:
        assert_no_reparse_ancestors(fixture_path.expanduser().absolute().parent)
        if is_reparse_point(fixture_path):
            raise SkillError("fixture", "Refusing a symlink or reparse-point fixture file.", exit_code=5)
        try:
            raw_fixture = fixture_path.read_bytes()
        except OSError as exc:
            raise SkillError("fixture", f"Cannot read fixture file: {fixture_path}", exit_code=5) from exc
        if len(raw_fixture) > MAX_JSON_BYTES:
            raise SkillError("fixture", "Fixture exceeds the configured JSON byte limit.", exit_code=5)
        self.fixture_sha256 = sha256_bytes(raw_fixture)
        try:
            data = json.loads(raw_fixture.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SkillError("fixture", f"Invalid fixture JSON: {fixture_path}", exit_code=5) from exc
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("responses"), list):
            raise SkillError("fixture", "Fixture must contain version 1 and a responses list.")
        self.responses = list(data["responses"])
        self.index = 0
        self.consumed_asset_urls: set[str] = set()
        fixture_id = data.get("fixture_id")
        if fixture_id is not None and (not isinstance(fixture_id, str) or not TASK_ID_RE.fullmatch(fixture_id)):
            raise SkillError("fixture", "fixture_id must be a short ASCII identifier.", exit_code=5)
        self.fixture_id = fixture_id or sha256_bytes(canonical_json(data))

    def _next(
        self,
        method: str,
        identifier: str,
        *,
        body: bytes | None = None,
        idempotency_key: str | None = None,
        deadline: float | None = None,
    ) -> HttpResponse:
        def request_rank(candidate_method: Any, candidate_identifier: Any) -> int:
            if candidate_method == "GET" and candidate_identifier == "/v1/models":
                return 0
            if candidate_method == "POST" and candidate_identifier in {
                "/v1/images/generations/async", "/v1/images/edits/async",
            }:
                return 1
            if candidate_method == "GET" and isinstance(candidate_identifier, str) and candidate_identifier.startswith("/v1/images/tasks/"):
                return 2
            if candidate_method == "GET" and isinstance(candidate_identifier, str) and candidate_identifier.startswith("https://"):
                return 3
            return 99

        target_rank = request_rank(method, identifier)
        matched_index: int | None = None
        for index in range(self.index, len(self.responses)):
            probe = self.responses[index]
            if not isinstance(probe, dict) or not isinstance(probe.get("expect"), dict):
                raise SkillError("fixture", f"Invalid fixture response at index {index}.", exit_code=5)
            expected = probe["expect"]
            expected_identifier = expected.get("url") if "url" in expected else expected.get("path")
            if expected.get("method") == method and expected_identifier == identifier:
                matched_index = index
                break
            if (
                expected.get("method") == "GET"
                and isinstance(expected_identifier, str)
                and expected_identifier.startswith("https://")
                and expected_identifier in self.consumed_asset_urls
            ):
                continue
            if request_rank(expected.get("method"), expected_identifier) >= target_rank:
                raise SkillError("fixture", f"Fixture request mismatch at index {index}.", exit_code=5)
        if matched_index is None:
            raise SkillError("fixture", f"Fixture has no remaining response for {method} {identifier}.", exit_code=5)
        item = self.responses[matched_index]
        self.index = matched_index + 1
        if not isinstance(item, dict) or not isinstance(item.get("expect"), dict):
            raise SkillError("fixture", f"Invalid fixture response at index {matched_index}.", exit_code=5)
        expected = item["expect"]
        delay = item.get("delay_seconds", 0)
        if not isinstance(delay, (int, float)) or isinstance(delay, bool) or not 0 <= delay <= 5:
            raise SkillError("fixture", f"Invalid fixture delay at index {matched_index}.", exit_code=5)
        if delay:
            if deadline is None:
                time.sleep(float(delay))
            else:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise SkillError("timeout", "The operation deadline was reached.", exit_code=6)
                if float(delay) >= remaining:
                    raise SkillError("timeout", "The operation deadline was reached.", exit_code=6)
                time.sleep(float(delay))
        deadline_timeout(deadline, 300.0)
        expected_body_hash = expected.get("body_sha256")
        if expected_body_hash is not None and expected_body_hash != sha256_bytes(body or b""):
            raise SkillError("fixture", f"Fixture request-body hash mismatch at index {matched_index}.", exit_code=5)
        if expected.get("idempotency_key_present") is True and not idempotency_key:
            raise SkillError("fixture", f"Fixture expected an Idempotency-Key at index {matched_index}.", exit_code=5)
        if expected.get("idempotency_key_present") is False and idempotency_key:
            raise SkillError("fixture", f"Fixture rejected an unexpected Idempotency-Key at index {matched_index}.", exit_code=5)
        status = item.get("status", 200)
        if not isinstance(status, int) or isinstance(status, bool) or not 100 <= status <= 599:
            raise SkillError("fixture", f"Invalid fixture HTTP status at index {matched_index}.", exit_code=5)
        raw_headers = item.get("headers") or {}
        if not isinstance(raw_headers, dict):
            raise SkillError("fixture", f"Invalid fixture headers at index {matched_index}.", exit_code=5)
        headers = {str(key).lower(): str(value) for key, value in raw_headers.items()}
        if "json" in item:
            body = json.dumps(item["json"], ensure_ascii=False).encode("utf-8")
            headers.setdefault("content-type", "application/json")
        elif "body_base64" in item:
            try:
                body = base64.b64decode(item["body_base64"], validate=True)
            except (ValueError, binascii.Error) as exc:
                raise SkillError("fixture", f"Invalid fixture base64 at index {matched_index}.", exit_code=5) from exc
        else:
            body = b""
        if len(body) > MAX_JSON_BYTES:
            raise SkillError("http", "Fixture response exceeds the configured byte limit.", exit_code=4, http_status=status)
        return HttpResponse(status, headers, body)

    def api_request(
        self,
        method: str,
        path: str,
        body: bytes | None = None,
        idempotency_key: str | None = None,
        deadline: float | None = None,
    ) -> HttpResponse:
        return self._next(method, path, body=body, idempotency_key=idempotency_key, deadline=deadline)

    def asset_request(self, raw_url: str, max_bytes: int, *, deadline: float | None = None) -> HttpResponse:
        response = self._next("GET", raw_url, deadline=deadline)
        validate_asset_http_response(response, "fixture", max_bytes)
        return response

    def mark_consumed_asset_url(self, raw_url: str) -> None:
        self.consumed_asset_urls.add(raw_url)


def deadline_timeout(deadline: float | None, configured: float) -> float:
    if deadline is None:
        return configured
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise SkillError("timeout", "The operation deadline was reached.", exit_code=6, retryable=True)
    return max(0.05, min(configured, remaining))


def bounded_request_deadline(deadline: float | None, configured: float) -> float:
    cap = time.monotonic() + configured
    return min(deadline, cap) if deadline is not None else cap


def refresh_connection_timeout(connection: Any, deadline: float | None, configured: float) -> None:
    timeout = deadline_timeout(deadline, configured)
    sock = getattr(connection, "sock", None)
    if sock is not None:
        sock.settimeout(timeout)


def read_limited(
    response: Any,
    max_bytes: int,
    *,
    deadline: float | None = None,
    connection: Any | None = None,
    configured_timeout: float = 300.0,
) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        deadline_timeout(deadline, configured_timeout)
        if connection is not None:
            refresh_connection_timeout(connection, deadline, configured_timeout)
        chunk = response.read(min(64 * 1024, max_bytes + 1 - total))
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise SkillError("http", "Response exceeds the configured byte limit.", exit_code=4)
        chunks.append(chunk)
    return b"".join(chunks)


def validate_asset_http_response(response: HttpResponse, host: str, max_bytes: int) -> None:
    if 300 <= response.status < 400:
        raise SkillError("download", f"Asset redirects are not allowed for host: {host}", exit_code=8)
    if response.status != 200:
        raise SkillError("download", f"Asset host returned HTTP {response.status}: {host}", exit_code=8)
    if response.headers.get("content-encoding", "identity").lower() not in {"", "identity"}:
        raise SkillError("download", f"Compressed asset responses are not accepted: {host}", exit_code=8)
    length_header = response.headers.get("content-length")
    if length_header:
        try:
            length = int(length_header)
        except ValueError as exc:
            raise SkillError("download", f"Invalid Content-Length from asset host: {host}", exit_code=8) from exc
        if length <= 0 or length > max_bytes or length != len(response.body):
            raise SkillError("download", f"Asset Content-Length is invalid or outside the byte limit: {host}", exit_code=8)
    if not response.body or len(response.body) > max_bytes:
        raise SkillError("download", f"Asset exceeds the byte limit or is empty: {host}", exit_code=8)


def parse_json_response(response: HttpResponse, *, operation: str, allow_202: bool = True) -> Any:
    if response.headers.get("content-encoding", "identity").lower() not in {"", "identity"}:
        raise SkillError(
            "http",
            f"Compressed QianFlow response is not accepted for {operation}.",
            exit_code=4,
            http_status=response.status,
        )
    if response.status in {401, 403}:
        raise SkillError("auth", "QianFlow rejected the API credential.", exit_code=3, http_status=response.status)
    if not 200 <= response.status < 300:
        raise SkillError(
            "http",
            f"QianFlow returned HTTP {response.status} for {operation}; the response body was not exposed.",
            exit_code=4,
            http_status=response.status,
            retryable=response.status in RETRYABLE_HTTP,
        )
    if response.status == 202 and not allow_202:
        raise SkillError("http", f"Unexpected HTTP 202 for {operation}.", exit_code=4, http_status=202)
    content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type and content_type not in {"application/json", "text/json"}:
        raise SkillError("shape", f"QianFlow returned non-JSON content for {operation}.", exit_code=5)
    try:
        return json.loads(response.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SkillError("shape", f"QianFlow returned malformed JSON for {operation}.", exit_code=5) from exc


def api_get_with_retry(
    transport: Any,
    path: str,
    *,
    operation: str,
    attempts: int = 3,
    deadline: float | None = None,
) -> tuple[Any, int]:
    last_error: SkillError | None = None
    for attempt in range(attempts):
        try:
            deadline_timeout(deadline, 300.0)
            response = transport.api_request("GET", path, deadline=deadline)
            data = parse_json_response(response, operation=operation)
            deadline_timeout(deadline, 300.0)
            return data, response.status
        except SkillError as exc:
            last_error = exc
            if deadline is not None and time.monotonic() >= deadline:
                raise SkillError("timeout", "The operation deadline was reached.", exit_code=6, retryable=True) from exc
            if not exc.retryable or attempt + 1 >= attempts:
                raise
            delay = min(2 ** attempt, 4)
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise SkillError("timeout", "The operation deadline was reached.", exit_code=6, retryable=True)
                delay = min(delay, remaining)
            time.sleep(delay if not isinstance(transport, FixtureTransport) else 0)
    assert last_error is not None
    raise last_error


def verify_model(transport: Any, model: str, *, deadline: float | None = None) -> list[str]:
    data, _ = api_get_with_retry(transport, "/v1/models", operation="models", deadline=deadline)
    models = parse_models(data)
    if model not in models:
        raise SkillError("model", "The selected model is not present in the current key's /v1/models response.")
    return models


def decode_candidate(candidate: ImageCandidate, max_bytes: int) -> tuple[bytes, str | None]:
    if candidate.kind == "base64":
        encoded = candidate.value
        if len(encoded) > (max_bytes * 4 // 3) + 16:
            raise SkillError("download", "Base64 image exceeds the configured byte limit.", exit_code=8)
        try:
            data = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise SkillError("download", "Invalid base64 image data.", exit_code=8) from exc
        if not data or len(data) > max_bytes:
            raise SkillError("download", "Decoded image is empty or oversized.", exit_code=8)
        return data, None
    if candidate.kind == "data_url":
        match = re.fullmatch(r"data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=\r\n]+)", candidate.value, re.IGNORECASE)
        if not match:
            raise SkillError("download", "Unsupported or malformed image data URL.", exit_code=8)
        encoded = match.group(2)
        if len(encoded) > (max_bytes * 4 // 3) + 16:
            raise SkillError("download", "Data URL image exceeds the configured byte limit.", exit_code=8)
        try:
            data = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise SkillError("download", "Invalid base64 in image data URL.", exit_code=8) from exc
        if not data or len(data) > max_bytes:
            raise SkillError("download", "Decoded data URL image is empty or oversized.", exit_code=8)
        return data, match.group(1).lower()
    raise SkillError("download", "URL candidates must be fetched by the download transport.", exit_code=8)


def magic_format(data: bytes) -> tuple[str, str, str]:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG", "image/png", ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return "JPEG", "image/jpeg", ".jpg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP", "image/webp", ".webp"
    raise SkillError("download", "Downloaded bytes are not PNG, JPEG, or WebP.", exit_code=8)


def clean_and_write_image(
    data: bytes,
    declared_mime: str | None,
    output_dir: Path,
    name: str,
    index: int,
    *,
    max_pixels: int,
    source_fingerprint: str,
    on_precommit: Callable[[dict[str, Any]], None] | None = None,
    on_commit: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    image_format, expected_mime, extension = magic_format(data)
    if declared_mime:
        declared = declared_mime.split(";", 1)[0].strip().lower()
        if declared != expected_mime:
            raise SkillError("download", "Image MIME type does not match its byte signature.", exit_code=8)

    ImageFile.LOAD_TRUNCATED_IMAGES = False
    warnings.simplefilter("error", Image.DecompressionBombWarning)
    try:
        with Image.open(BytesIO(data)) as source:
            if source.format != image_format:
                raise SkillError("download", "Image decoder format disagrees with the byte signature.", exit_code=8)
            frame_count = getattr(source, "n_frames", 1)
            if frame_count != 1:
                raise SkillError("download", "Animated or multi-frame images are not accepted.", exit_code=8)
            width, height = source.size
            if width <= 0 or height <= 0 or width > MAX_DIMENSION or height > MAX_DIMENSION or width * height > max_pixels:
                raise SkillError("download", "Image dimensions exceed the configured safety limit.", exit_code=8)
            source.load()
            clean = ImageOps.exif_transpose(source)
            if image_format == "JPEG":
                clean = clean.convert("RGB")
            elif image_format == "PNG" and clean.mode not in {"RGB", "RGBA", "L", "LA", "P"}:
                clean = clean.convert("RGBA" if "A" in clean.getbands() else "RGB")
            elif image_format == "WEBP" and clean.mode not in {"RGB", "RGBA"}:
                clean = clean.convert("RGBA" if "A" in clean.getbands() else "RGB")

            width, height = clean.size
            if width <= 0 or height <= 0 or width > MAX_DIMENSION or height > MAX_DIMENSION or width * height > max_pixels:
                raise SkillError("download", "Final image dimensions exceed the configured safety limit.", exit_code=8)

            final_path = (output_dir / f"{name}-{index:02d}{extension}").resolve(strict=False)
            if final_path.parent != output_dir.resolve() or not SAFE_NAME_RE.fullmatch(name):
                raise SkillError("filesystem", "Refusing an unsafe final image path.", exit_code=8)
            if final_path.exists():
                raise SkillError("filesystem", f"Refusing to overwrite existing image: {final_path.name}", exit_code=8)
            part_prefix = f".qianflow-image-{name}-{index:02d}-{source_fingerprint[:12]}-"
            for orphan in output_dir.glob(part_prefix + "*.part"):
                if is_reparse_point(orphan) or not orphan.is_file():
                    raise SkillError("filesystem", "Refusing an unsafe orphaned image part.", exit_code=8)
                orphan.unlink()
            fd, temp_name = tempfile.mkstemp(prefix=part_prefix, suffix=".part", dir=str(output_dir))
            os.close(fd)
            temp_path = Path(temp_name)
            try:
                save_options: dict[str, Any]
                if image_format == "PNG":
                    save_options = {"format": "PNG", "optimize": True}
                elif image_format == "JPEG":
                    save_options = {"format": "JPEG", "quality": 95, "optimize": True, "progressive": True}
                else:
                    save_options = {"format": "WEBP", "quality": 95, "method": 6}
                clean.save(temp_path, **save_options)
                with temp_path.open("rb+") as handle:
                    os.fsync(handle.fileno())
                final_hash, final_bytes = sha256_file(temp_path)
                record = {
                    "index": index,
                    "file": str(final_path),
                    "format": image_format,
                    "mime_type": expected_mime,
                    "width": width,
                    "height": height,
                    "bytes": final_bytes,
                    "sha256": final_hash,
                    "source_fingerprint": source_fingerprint,
                }
                if on_precommit:
                    on_precommit(record)
                assert_no_reparse_ancestors(output_dir)
                try:
                    if os.name == "nt":
                        # Windows rename is atomic and refuses an existing target.
                        os.rename(temp_path, final_path)
                    else:
                        # A same-filesystem hard link provides atomic no-replace
                        # semantics without exposing a zero-byte final file.
                        os.link(temp_path, final_path)
                        temp_path.unlink()
                except FileExistsError as exc:
                    raise SkillError("filesystem", f"Refusing to overwrite existing image: {final_path.name}", exit_code=8) from exc
                except OSError as exc:
                    raise SkillError("filesystem", f"Cannot atomically publish image: {final_path.name}", exit_code=8) from exc
                if on_commit:
                    on_commit(record)
            except BaseException:
                try:
                    temp_path.unlink()
                except OSError:
                    pass
                if final_path.exists() and final_path.stat().st_size == 0:
                    try:
                        final_path.unlink()
                    except OSError:
                        pass
                raise
    except SkillError:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombWarning,
        Image.DecompressionBombError,
    ) as exc:
        raise SkillError("download", "Image decoder rejected the downloaded file.", exit_code=8) from exc

    return record


def download_candidates(
    candidates: list[ImageCandidate],
    transport: Any,
    output_dir: Path,
    name: str,
    *,
    allowed_hosts: set[str],
    fixture: bool,
    max_bytes: int,
    max_pixels: int,
    expected_count: int,
    deadline: float,
    existing_files: list[dict[str, Any]] | None = None,
    pending_file: dict[str, Any] | None = None,
    on_precommit: Callable[[dict[str, Any]], None] | None = None,
    on_commit: Callable[[dict[str, Any]], None] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if len(candidates) != expected_count:
        raise SkillError("shape", "Completed task candidate count does not match the requested image count.", exit_code=5)
    completed = {
        item.get("source_fingerprint"): item
        for item in (existing_files or [])
        if isinstance(item, dict) and isinstance(item.get("source_fingerprint"), str)
    }
    files: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    fingerprints = candidate_fingerprints(candidates)
    for index, (candidate, fingerprint) in enumerate(zip(candidates, fingerprints), start=1):
        record = completed.get(fingerprint)
        if record is not None:
            if record.get("index") != index:
                raise SkillError("state", "Recorded image index no longer matches the frozen candidate order.", exit_code=5)
            path = state_file_path(record, output_dir, name, expected_count)
            if path.exists():
                verify_recorded_file(record, output_dir, name, expected_count, max_pixels=max_pixels)
                if isinstance(transport, FixtureTransport) and candidate.kind == "url":
                    transport.mark_consumed_asset_url(candidate.value)
                files.append(record)
                continue
        if pending_file is not None and pending_file.get("source_fingerprint") == fingerprint:
            if pending_file.get("index") != index:
                raise SkillError("state", "Pending image index no longer matches the frozen candidate order.", exit_code=5)
            pending_path = state_file_path(pending_file, output_dir, name, expected_count)
            if pending_path.exists():
                try:
                    verify_recorded_file(pending_file, output_dir, name, expected_count, max_pixels=max_pixels)
                except SkillError:
                    if pending_path.is_file() and not is_reparse_point(pending_path) and pending_path.stat().st_size == 0:
                        pending_path.unlink()
                    else:
                        raise
                else:
                    if isinstance(transport, FixtureTransport) and candidate.kind == "url":
                        transport.mark_consumed_asset_url(candidate.value)
                    if on_commit:
                        on_commit(pending_file)
                    files.append(pending_file)
                    pending_file = None
                    continue
        try:
            deadline_timeout(deadline, 300.0)
            if candidate.kind == "url":
                raw_url, host, resolved_addresses = validate_public_https_url(
                    candidate.value,
                    fixture=fixture,
                    purpose="asset",
                    deadline=deadline,
                )
                if host not in allowed_hosts:
                    raise SkillError(
                        "download",
                        f"Asset host requires explicit approval: {host}",
                        exit_code=8,
                        details={"required_host": host},
                    )
                if isinstance(transport, LiveTransport):
                    response = transport.asset_request(
                        raw_url,
                        max_bytes,
                        deadline=deadline,
                        resolved_addresses=resolved_addresses,
                    )
                else:
                    response = transport.asset_request(raw_url, max_bytes, deadline=deadline)
                content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                if content_type not in {"image/png", "image/jpeg", "image/webp"}:
                    raise SkillError("download", f"Asset host returned an unsupported MIME type: {host}", exit_code=8)
                data, mime = response.body, content_type
            else:
                data, mime = decode_candidate(candidate, max_bytes)
            record = clean_and_write_image(
                data,
                mime,
                output_dir,
                name,
                index,
                max_pixels=max_pixels,
                source_fingerprint=fingerprint,
                on_precommit=on_precommit,
                on_commit=on_commit,
            )
            files.append(record)
        except SkillError as exc:
            if exc.kind == "timeout":
                raise
            failure = {"index": index, "kind": exc.kind, "message": exc.message}
            if exc.details:
                failure["details"] = exc.details
            failures.append(failure)
    return sorted(files, key=lambda item: item["index"]), failures


def state_paths(output_dir: Path) -> tuple[Path, Path]:
    private_dir = ensure_safe_directory(output_dir / ".qianflow-private")
    return private_dir / "qianflow-task.json", private_dir / "qianflow-result.json"


def archive_existing_state(state_path: Path, result_path: Path) -> None:
    if not state_path.exists() and not result_path.exists():
        return
    suffix = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    if state_path.exists():
        archive_path = state_path.with_name(f"qianflow-task.previous-{suffix}.json")
        os.replace(state_path, archive_path)
    if result_path.exists():
        archive_path = result_path.with_name(f"qianflow-result.previous-{suffix}.json")
        os.replace(result_path, archive_path)


def preflight_output_names(output_dir: Path, name: str, count: int) -> None:
    conflicts: list[str] = []
    for index in range(1, count + 1):
        for extension in (".png", ".jpg", ".webp"):
            candidate = output_dir / f"{name}-{index:02d}{extension}"
            if candidate.exists():
                conflicts.append(candidate.name)
    if conflicts:
        raise SkillError(
            "filesystem",
            "Refusing a paid request because planned output filenames already exist; choose another --name or output directory.",
            details={"conflicts": conflicts},
        )


def make_transport(args: argparse.Namespace, api_key: str) -> Any:
    if args.fixture:
        return FixtureTransport(Path(args.fixture).expanduser())
    return LiveTransport(api_key, timeout=float(args.request_timeout))


def fixture_sha256(path_value: str) -> str:
    path = Path(path_value).expanduser()
    if is_reparse_point(path):
        raise SkillError("fixture", "Refusing a symlink or reparse-point fixture file.", exit_code=5)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise SkillError("fixture", f"Cannot read fixture file: {path}", exit_code=5) from exc
    if len(raw) > MAX_JSON_BYTES:
        raise SkillError("fixture", "Fixture exceeds the configured JSON byte limit.", exit_code=5)
    return sha256_bytes(raw)


def assert_transport_matches_state(args: argparse.Namespace, state: dict[str, Any], transport: Any | None = None) -> None:
    mode = state.get("transport_mode")
    if mode == "fixture":
        if not args.fixture:
            raise SkillError("state", "This offline fixture task must be resumed with its original --fixture file.", exit_code=5)
        if transport is not None and (
            not isinstance(transport, FixtureTransport)
            or transport.fixture_sha256 != state.get("fixture_sha256")
        ):
            raise SkillError("state", "The fixture file does not match the task state.", exit_code=5)
    elif mode == "live":
        if args.fixture:
            raise SkillError("state", "A live QianFlow task cannot be resumed through an offline fixture.", exit_code=5)
    else:
        raise SkillError("state", "The task state has no valid transport mode.", exit_code=5)


def common_success(operation: str, **values: Any) -> dict[str, Any]:
    result = {"schema_version": 1, "ok": True, "operation": operation}
    result.update(values)
    return result


def command_models(args: argparse.Namespace) -> dict[str, Any]:
    api_key = load_api_key(fixture=bool(args.fixture))
    transport = make_transport(args, api_key)
    deadline = bounded_request_deadline(None, float(args.request_timeout))
    data, status = api_get_with_retry(transport, "/v1/models", operation="models", deadline=deadline)
    models = parse_models(data)
    return common_success("models", http_status=status, model_count=len(models), models=models)


def build_payload(args: argparse.Namespace, operation: str, prompt: str, model: str) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "n": args.n,
        "size": args.size,
        "quality": args.quality,
    }
    if operation == "edit":
        references = list(args.image)
        resolution_deadline = None if args.fixture or args.dry_run else time.monotonic() + args.request_timeout
        for raw_url in references:
            validate_public_https_url(
                raw_url,
                fixture=bool(args.fixture or args.dry_run),
                purpose="reference",
                deadline=resolution_deadline,
            )
        if len(references) == 1:
            payload["image"] = references[0]
        else:
            payload["images"] = references
    return payload


def dry_run_result(operation: str, payload: dict[str, Any], prompt_hash: str, output_dir: Path, name: str) -> dict[str, Any]:
    sanitized = dict(payload)
    sanitized["prompt"] = f"<redacted; sha256={prompt_hash}>"
    if "image" in sanitized:
        sanitized["image"] = strip_url_query(str(sanitized["image"]))
    if "images" in sanitized:
        sanitized["images"] = [strip_url_query(str(value)) for value in sanitized["images"]]
    endpoint = "/v1/images/generations/async" if operation == "generate" else "/v1/images/edits/async"
    return common_success(
        operation,
        dry_run=True,
        network_performed=False,
        credential_read=False,
        endpoint=API_BASE + endpoint.removeprefix("/v1"),
        request=sanitized,
        request_sha256=sha256_bytes(canonical_json(payload)),
        output_dir=str(output_dir),
        planned_name=name,
        warning="Model routing and image capability are not verified in dry-run mode.",
    )


def state_file_path(record: dict[str, Any], output_dir: Path, name: str, n: int) -> Path:
    index = record.get("index")
    if not isinstance(index, int) or isinstance(index, bool) or not 1 <= index <= n:
        raise SkillError("state", "Task state contains an invalid file index.", exit_code=5)
    image_format = record.get("format")
    extension = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}.get(image_format)
    expected_mime = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}.get(image_format)
    if extension is None:
        raise SkillError("state", "Task state contains an invalid image format.", exit_code=5)
    if record.get("mime_type") != expected_mime:
        raise SkillError("state", "Task state contains an invalid image MIME type.", exit_code=5)
    expected = (output_dir / f"{name}-{index:02d}{extension}").resolve(strict=False)
    raw_file = record.get("file")
    if not isinstance(raw_file, str) or Path(raw_file).expanduser().absolute().resolve(strict=False) != expected:
        raise SkillError("state", "Task state contains an out-of-directory or mismatched image path.", exit_code=5)
    if not isinstance(record.get("sha256"), str) or not HEX_SHA256_RE.fullmatch(record["sha256"]):
        raise SkillError("state", "Task state contains an invalid image SHA-256.", exit_code=5)
    if not isinstance(record.get("source_fingerprint"), str) or not HEX_SHA256_RE.fullmatch(record["source_fingerprint"]):
        raise SkillError("state", "Task state contains an invalid candidate fingerprint.", exit_code=5)
    for key in ("width", "height", "bytes"):
        value = record.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise SkillError("state", f"Task state contains invalid image {key}.", exit_code=5)
    if record["width"] > MAX_DIMENSION or record["height"] > MAX_DIMENSION:
        raise SkillError("state", "Task state image dimensions exceed the safety limit.", exit_code=5)
    return expected


def validate_state(data: Any, *, expected_output_dir: Path) -> dict[str, Any]:
    if not isinstance(data, dict) or data.get("schema_version") != STATE_SCHEMA:
        raise SkillError("state", "Unsupported or malformed QianFlow state file.", exit_code=5)
    if data.get("provider") != "QianFlow" or data.get("api_origin") != API_BASE:
        raise SkillError("state", "Task state provider or API origin is invalid.", exit_code=5)
    if data.get("operation") not in {"generate", "edit"}:
        raise SkillError("state", "Task state operation is invalid.", exit_code=5)
    model = data.get("model")
    if not isinstance(model, str) or not model or len(model) > 200 or any(ord(char) < 32 for char in model):
        raise SkillError("state", "Task state model is invalid.", exit_code=5)
    n = data.get("n")
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 4:
        raise SkillError("state", "Task state image count is invalid.", exit_code=5)
    if data.get("size") not in ALLOWED_SIZES or data.get("quality") not in {"standard", "high"}:
        raise SkillError("state", "Task state size or quality is invalid.", exit_code=5)
    name = data.get("name")
    if not isinstance(name, str) or not SAFE_NAME_RE.fullmatch(name):
        raise SkillError("state", "Task state output name is invalid.", exit_code=5)
    declared = data.get("output_dir")
    if not isinstance(declared, str) or Path(declared).expanduser().absolute().resolve(strict=False) != expected_output_dir:
        raise SkillError("state", "Task state output directory does not match its filesystem location.", exit_code=5)
    for key in ("prompt_sha256", "request_sha256"):
        if not isinstance(data.get(key), str) or not HEX_SHA256_RE.fullmatch(data[key]):
            raise SkillError("state", f"Task state {key} is invalid.", exit_code=5)
    try:
        idempotency = uuid.UUID(str(data.get("idempotency_key")))
    except (ValueError, AttributeError) as exc:
        raise SkillError("state", "Task state idempotency key is invalid.", exit_code=5) from exc
    if str(idempotency) != data.get("idempotency_key") or idempotency.version != 4:
        raise SkillError("state", "Task state idempotency key is not canonical.", exit_code=5)
    if data.get("status") not in LOCAL_STATUSES:
        raise SkillError("state", "Task state status is invalid.", exit_code=5)
    task_id = data.get("task_id")
    if task_id is not None:
        safe_task_id(task_id)
    provider_status = data.get("provider_status")
    if provider_status is not None and provider_status not in PENDING_STATUSES | SUCCESS_STATUSES | FAILURE_STATUSES | {"unknown"}:
        raise SkillError("state", "Task state provider status is invalid.", exit_code=5)
    if data.get("transport_mode") not in {"live", "fixture"}:
        raise SkillError("state", "Task state transport mode is invalid.", exit_code=5)
    fixture_hash = data.get("fixture_sha256")
    if data["transport_mode"] == "fixture":
        if not isinstance(fixture_hash, str) or not HEX_SHA256_RE.fullmatch(fixture_hash):
            raise SkillError("state", "Task state fixture digest is invalid.", exit_code=5)
    elif fixture_hash is not None:
        raise SkillError("state", "Live task state must not contain a fixture digest.", exit_code=5)
    for key in ("created_at", "updated_at"):
        if not isinstance(data.get(key), str) or not RFC3339_UTC_RE.fullmatch(data[key]):
            raise SkillError("state", f"Task state {key} timestamp is invalid.", exit_code=5)
    if data["status"] in {"prepared", "submitting", "ambiguous", "rejected"} and task_id is not None:
        raise SkillError("state", "Pre-acceptance task state must not contain a task ID.", exit_code=5)
    if data["status"] in {"accepted", "processing", "downloading", "timeout", "incomplete", "failed"} and task_id is None:
        raise SkillError("state", "Accepted task state is missing its task ID.", exit_code=5)
    candidate_fingerprints = data.get("candidate_fingerprints")
    if not isinstance(candidate_fingerprints, list) or len(candidate_fingerprints) > n:
        raise SkillError("state", "Task state candidate fingerprint list is invalid.", exit_code=5)
    if any(not isinstance(value, str) or not HEX_SHA256_RE.fullmatch(value) for value in candidate_fingerprints):
        raise SkillError("state", "Task state candidate fingerprint is invalid.", exit_code=5)
    if len(set(candidate_fingerprints)) != len(candidate_fingerprints):
        raise SkillError("state", "Task state candidate fingerprints are not unique.", exit_code=5)
    state_warnings = data.get("warnings")
    if not isinstance(state_warnings, list) or len(state_warnings) > n:
        raise SkillError("state", "Task state warnings collection is invalid.", exit_code=5)
    if any(not isinstance(value, str) or len(value) > 256 for value in state_warnings):
        raise SkillError("state", "Task state contains an invalid warning.", exit_code=5)
    files = data.get("files")
    if not isinstance(files, list) or len(files) > n:
        raise SkillError("state", "Task state files collection is invalid.", exit_code=5)
    indices: set[int] = set()
    fingerprints: set[str] = set()
    for record in files:
        if not isinstance(record, dict):
            raise SkillError("state", "Task state contains a malformed file record.", exit_code=5)
        state_file_path(record, expected_output_dir, name, n)
        if record["index"] in indices or record["source_fingerprint"] in fingerprints:
            raise SkillError("state", "Task state contains duplicate file records.", exit_code=5)
        indices.add(record["index"])
        fingerprints.add(record["source_fingerprint"])
    pending = data.get("pending_file")
    if pending is not None:
        if not isinstance(pending, dict):
            raise SkillError("state", "Task state pending file record is invalid.", exit_code=5)
        state_file_path(pending, expected_output_dir, name, n)
        if pending["index"] in indices or pending["source_fingerprint"] in fingerprints:
            raise SkillError("state", "Task state pending file duplicates a committed record.", exit_code=5)
    return data


def load_state(state_path: Path, *, expected_output_dir: Path) -> dict[str, Any]:
    if is_reparse_point(state_path):
        raise SkillError("state", "Refusing a symlink or reparse-point task state file.", exit_code=5)
    data = read_json_file(state_path)
    return validate_state(data, expected_output_dir=expected_output_dir)


def sha256_file(path: Path, *, max_bytes: int = 512 * 1024 * 1024) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise SkillError("state", "Recorded image exceeds the local verification byte limit.", exit_code=5)
            digest.update(chunk)
    return digest.hexdigest(), total


def verify_recorded_file(record: dict[str, Any], output_dir: Path, name: str, n: int, *, max_pixels: int) -> None:
    path = state_file_path(record, output_dir, name, n)
    if not path.is_file() or is_reparse_point(path):
        raise SkillError("state", f"Recorded image is missing or unsafe: {path.name}", exit_code=5)
    assert_no_reparse_ancestors(path.parent)
    actual_hash, actual_bytes = sha256_file(path)
    if actual_hash != record["sha256"] or actual_bytes != record["bytes"]:
        raise SkillError("state", f"Recorded image hash or size changed: {path.name}", exit_code=5)
    try:
        ImageFile.LOAD_TRUNCATED_IMAGES = False
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(path) as image:
            if image.format != record["format"] or getattr(image, "n_frames", 1) != 1:
                raise SkillError("state", f"Recorded image format changed: {path.name}", exit_code=5)
            width, height = image.size
            if width * height > max_pixels or width > MAX_DIMENSION or height > MAX_DIMENSION:
                raise SkillError("state", f"Recorded image dimensions are unsafe: {path.name}", exit_code=5)
            image.load()
    except SkillError:
        raise
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise SkillError("state", f"Recorded image cannot be decoded: {path.name}", exit_code=5) from exc
    if [width, height] != [record["width"], record["height"]]:
        raise SkillError("state", f"Recorded image dimensions changed: {path.name}", exit_code=5)


def verify_complete_state(state: dict[str, Any], output_dir: Path, *, max_pixels: int) -> list[dict[str, Any]]:
    files = state["files"]
    if len(files) != state["n"] or state.get("pending_file") is not None:
        raise SkillError("state", "Complete task state has an incomplete file set.", exit_code=5)
    if {record["index"] for record in files} != set(range(1, state["n"] + 1)):
        raise SkillError("state", "Complete task state has non-contiguous file indices.", exit_code=5)
    for record in files:
        verify_recorded_file(record, output_dir, state["name"], state["n"], max_pixels=max_pixels)
    return sorted(files, key=lambda item: item["index"])


def verify_result_manifest(result_path: Path, state: dict[str, Any], files: list[dict[str, Any]]) -> None:
    if not result_path.is_file() or is_reparse_point(result_path):
        raise SkillError("state", "Complete task is missing its safe result manifest.", exit_code=5)
    result = read_json_file(result_path)
    if not isinstance(result, dict) or result.get("schema_version") != RESULT_SCHEMA:
        raise SkillError("state", "Result manifest schema is invalid.", exit_code=5)
    if result.get("provider") != "QianFlow" or result.get("api_origin") != API_BASE:
        raise SkillError("state", "Result manifest provider or origin is invalid.", exit_code=5)
    if result.get("operation") != state["operation"] or result.get("task_id") != state.get("task_id"):
        raise SkillError("state", "Result manifest does not match the task.", exit_code=5)
    request = result.get("request")
    if not isinstance(request, dict) or request.get("request_sha256") != state["request_sha256"]:
        raise SkillError("state", "Result manifest request digest does not match the task.", exit_code=5)
    if result.get("complete") is not True or result.get("failures") != [] or result.get("files") != files:
        raise SkillError("state", "Result manifest file records do not match the complete task.", exit_code=5)


def save_state(state_path: Path, state: dict[str, Any]) -> None:
    state["updated_at"] = utc_now()
    validate_state(state, expected_output_dir=state_path.parent.parent.resolve(strict=False))
    atomic_write_json(state_path, state)


def task_result_manifest(state: dict[str, Any], failures: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schema_version": RESULT_SCHEMA,
        "provider": "QianFlow",
        "api_origin": API_BASE,
        "transport_mode": state.get("transport_mode"),
        "operation": state.get("operation"),
        "model": state.get("model"),
        "task_id": state.get("task_id"),
        "provider_status": state.get("provider_status"),
        "request": {
            "n": state.get("n"),
            "size": state.get("size"),
            "quality": state.get("quality"),
            "prompt_sha256": state.get("prompt_sha256"),
            "request_sha256": state.get("request_sha256"),
        },
        "complete": not failures and state.get("pending_file") is None and len(state.get("files", [])) == state.get("n"),
        "files": state.get("files", []),
        "failures": failures,
        "warnings": state.get("warnings", []),
        "human_review": "pending",
        "created_at": state.get("created_at"),
        "updated_at": utc_now(),
    }


def finalize_images(
    args: argparse.Namespace,
    state: dict[str, Any],
    state_path: Path,
    result_path: Path,
    transport: Any,
    data: Any,
    *,
    deadline: float,
) -> dict[str, Any]:
    requested_count = state["n"]
    candidates = parse_image_candidates(data, limit=requested_count)
    if len(candidates) != requested_count:
        state["status"] = "shape_error"
        save_state(state_path, state)
        raise SkillError("shape", "Completed task candidate count does not match the requested image count.", exit_code=5)
    fingerprints = candidate_fingerprints(candidates)
    if len(set(fingerprints)) != len(fingerprints):
        state["status"] = "shape_error"
        save_state(state_path, state)
        raise SkillError("shape", "Completed task contains duplicate image candidates.", exit_code=5)
    if state.get("candidate_fingerprints"):
        frozen = state["candidate_fingerprints"]
        if set(frozen) != set(fingerprints):
            state["status"] = "shape_error"
            save_state(state_path, state)
            raise SkillError("shape", "Completed task candidates changed during recovery; refusing to misassociate files.", exit_code=5)
        by_fingerprint = dict(zip(fingerprints, candidates))
        candidates = [by_fingerprint[value] for value in frozen]
        fingerprints = list(frozen)
    else:
        state["candidate_fingerprints"] = fingerprints
        state["status"] = "downloading"
        save_state(state_path, state)
    output_dir = ensure_safe_directory(state_path.parent.parent)

    def persist_precommit(record: dict[str, Any]) -> None:
        state["pending_file"] = record
        state["status"] = "downloading"
        save_state(state_path, state)

    def persist_commit(record: dict[str, Any]) -> None:
        records = {item["index"]: item for item in state.get("files", [])}
        existing = records.get(record["index"])
        if existing is not None and existing != record:
            raise SkillError("state", "Refusing to replace a conflicting committed image record.", exit_code=5)
        records[record["index"]] = record
        state["files"] = [records[index] for index in sorted(records)]
        state["pending_file"] = None
        state["status"] = "downloading"
        save_state(state_path, state)

    allowed_hosts = {host.rstrip(".").lower() for host in (args.allow_asset_host or [])}
    files, failures = download_candidates(
        candidates,
        transport,
        output_dir,
        state["name"],
        allowed_hosts=allowed_hosts,
        fixture=bool(args.fixture),
        max_bytes=int(args.max_download_mib * 1024 * 1024),
        max_pixels=args.max_pixels,
        expected_count=requested_count,
        deadline=deadline,
        existing_files=state.get("files"),
        pending_file=state.get("pending_file"),
        on_precommit=persist_precommit,
        on_commit=persist_commit,
    )
    state["files"] = files
    state["pending_file"] = None
    expected_width, expected_height = (int(value) for value in state["size"].split("x", 1))
    state["warnings"] = [
        f"Image {record['index']} dimensions {record['width']}x{record['height']} do not match requested {state['size']}."
        for record in files
        if (record["width"], record["height"]) != (expected_width, expected_height)
    ]
    state["status"] = "complete" if not failures and len(files) == state["n"] else "incomplete"
    save_state(state_path, state)
    manifest = task_result_manifest(state, failures)
    atomic_write_json(result_path, manifest)
    envelope = common_success(
        state["operation"],
        provider="QianFlow",
        model=state["model"],
        task_id=state.get("task_id"),
        provider_status=state.get("provider_status"),
        complete=manifest["complete"],
        files=files,
        failures=failures,
        warnings=state["warnings"],
        state_file=str(state_path),
        result_file=str(result_path),
    )
    if failures or len(files) != state["n"]:
        raise SkillError(
            "download",
            "The task completed, but one or more images were not safely downloaded.",
            exit_code=8,
            details={
                "task_id": state.get("task_id"),
                "state_file": str(state_path),
                "result_file": str(result_path),
                "files": files,
                "failures": failures,
            },
        )
    return envelope


def poll_task(
    args: argparse.Namespace,
    state: dict[str, Any],
    state_path: Path,
    result_path: Path,
    transport: Any,
) -> dict[str, Any]:
    task_id = safe_task_id(state.get("task_id"))
    deadline = time.monotonic() + args.timeout
    path = "/v1/images/tasks/" + quote(task_id, safe="")
    last_status: str | None = None
    while time.monotonic() <= deadline:
        try:
            data, _ = api_get_with_retry(transport, path, operation="poll", deadline=deadline)
            status = parse_status(data)
        except SkillError as exc:
            if exc.kind == "timeout":
                state["status"] = "timeout"
                state["provider_status"] = last_status
                save_state(state_path, state)
            elif exc.kind == "shape":
                state["status"] = "shape_error"
                state["provider_status"] = "unknown"
                save_state(state_path, state)
            raise
        if status is None:
            state["status"] = "shape_error"
            state["provider_status"] = "unknown"
            save_state(state_path, state)
            raise SkillError("shape", "Image task response has no recognized status field.", exit_code=5)
        last_status = status
        state["provider_status"] = status
        if status in PENDING_STATUSES:
            state["status"] = "processing"
            save_state(state_path, state)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(args.poll_interval, remaining) if not args.fixture else 0)
            continue
        if status in FAILURE_STATUSES:
            state["status"] = "failed"
            save_state(state_path, state)
            raise SkillError(
                "task",
                f"QianFlow image task reached terminal status: {status}",
                exit_code=7,
                details={"task_id": task_id, "state_file": str(state_path)},
            )
        if status in SUCCESS_STATUSES:
            try:
                return finalize_images(args, state, state_path, result_path, transport, data, deadline=deadline)
            except SkillError as exc:
                if exc.kind == "timeout":
                    state["status"] = "timeout"
                    save_state(state_path, state)
                raise
        state["status"] = "unknown_status"
        state["provider_status"] = "unknown"
        save_state(state_path, state)
        raise SkillError(
            "shape",
            "QianFlow returned an unknown task status; the raw value was withheld.",
            exit_code=5,
            details={"task_id": task_id, "state_file": str(state_path)},
        )
    state["status"] = "timeout"
    state["provider_status"] = last_status
    save_state(state_path, state)
    raise SkillError(
        "timeout",
        "Polling deadline reached; resume the same task instead of creating a replacement.",
        exit_code=6,
        retryable=True,
        details={"task_id": task_id, "state_file": str(state_path), "provider_status": last_status},
    )


def submit_or_resume(args: argparse.Namespace, operation: str) -> dict[str, Any]:
    model = validate_model(args.model)
    if not args.dry_run and not args.fixture and not args.confirm_spend:
        raise SkillError("authorization", "Paid image creation requires --confirm-spend after user authorization.")
    api_key = ""
    if not args.dry_run:
        api_key = load_api_key(fixture=bool(args.fixture))
    prompt, prompt_hash = read_prompt(args, active_key=api_key if not args.fixture else "")
    output_dir = Path(args.output_dir).expanduser().absolute()
    if not SAFE_NAME_RE.fullmatch(args.name):
        raise SkillError("input", "--name must be 1–64 ASCII letters, digits, underscores, or hyphens.")
    payload = build_payload(args, operation, prompt, model)
    request_bytes = canonical_json(payload)
    request_digest = sha256_bytes(request_bytes)

    if args.dry_run:
        return dry_run_result(operation, payload, prompt_hash, output_dir, args.name)

    output_dir = ensure_safe_directory(output_dir)
    transport = make_transport(args, api_key)
    state_path, result_path = state_paths(output_dir)
    with exclusive_task_lock(state_path.parent):
        if result_path.exists() and not state_path.exists():
            raise SkillError(
                "state",
                "A result manifest exists without its task state; use a separate output directory instead of risking a duplicate request.",
                details={"result_file": str(result_path)},
            )

        state: dict[str, Any] | None = None
        if state_path.exists():
            existing = load_state(state_path, expected_output_dir=output_dir)
            assert_transport_matches_state(args, existing, transport)
            if args.new_task:
                preflight_output_names(output_dir, args.name, args.n)
                archive_existing_state(state_path, result_path)
            elif existing["request_sha256"] == request_digest and existing["operation"] == operation:
                status = existing["status"]
                if status == "complete":
                    files = verify_complete_state(existing, output_dir, max_pixels=args.max_pixels)
                    verify_result_manifest(result_path, existing, files)
                    return common_success(
                        operation,
                        provider="QianFlow",
                        resumed=True,
                        complete=True,
                        task_id=existing.get("task_id"),
                        files=files,
                        warnings=existing.get("warnings", []),
                        state_file=str(state_path),
                        result_file=str(result_path),
                    )
                if existing.get("task_id") and status in {"accepted", "processing", "downloading", "timeout", "incomplete"}:
                    return poll_task(args, existing, state_path, result_path, transport)
                if status == "prepared":
                    state = existing
                elif status == "submitting":
                    existing["status"] = "ambiguous"
                    save_state(state_path, existing)
                    raise SkillError(
                        "ambiguous",
                        "The prior process stopped after submission began; do not create a replacement task.",
                        exit_code=4,
                        details={"state_file": str(state_path), "request_sha256": request_digest},
                    )
                else:
                    raise SkillError(
                        "state",
                        "Existing task state is ambiguous or terminal; use poll when possible or --new-task only with explicit authorization.",
                        details={"state_file": str(state_path), "status": status},
                    )
            else:
                raise SkillError(
                    "state",
                    "Output directory already contains a different QianFlow task. Use a separate directory or --new-task with explicit authorization.",
                    details={"state_file": str(state_path)},
                )

        preflight_output_names(output_dir, args.name, args.n)
        verify_model(
            transport,
            model,
            deadline=bounded_request_deadline(None, float(args.request_timeout)),
        )
        if state is None:
            state = {
                "schema_version": STATE_SCHEMA,
                "provider": "QianFlow",
                "api_origin": API_BASE,
                "operation": operation,
                "model": model,
                "n": args.n,
                "size": args.size,
                "quality": args.quality,
                "name": args.name,
                "output_dir": str(output_dir),
                "prompt_sha256": prompt_hash,
                "request_sha256": request_digest,
                "idempotency_key": str(uuid.uuid4()),
                "transport_mode": "fixture" if args.fixture else "live",
                "fixture_sha256": transport.fixture_sha256 if args.fixture else None,
                "status": "prepared",
                "task_id": None,
                "provider_status": None,
                "candidate_fingerprints": [],
                "pending_file": None,
                "files": [],
                "warnings": [],
                "created_at": utc_now(),
                "updated_at": utc_now(),
            }
            save_state(state_path, state)

        endpoint = "/v1/images/generations/async" if operation == "generate" else "/v1/images/edits/async"
        data: Any = None
        task_id: str | None = None
        with exclusive_creation_lock():
            state["status"] = "submitting"
            save_state(state_path, state)
            try:
                response = transport.api_request(
                    "POST",
                    endpoint,
                    body=request_bytes,
                    idempotency_key=state["idempotency_key"],
                    deadline=bounded_request_deadline(None, float(args.request_timeout)),
                )
                data = parse_json_response(response, operation=operation)
                task_id = parse_task_id(data)
            except SkillError as exc:
                definitive = exc.http_status in DEFINITIVE_REJECTION_HTTP
                state["status"] = "rejected" if definitive else "ambiguous"
                save_state(state_path, state)
                exc.details.update({"state_file": str(state_path), "request_sha256": request_digest})
                if not definitive:
                    exc.kind = "ambiguous"
                    exc.message = "QianFlow may have accepted the paid task, but no safe task locator was recovered; do not resubmit automatically."
                    exc.retryable = False
                raise

            if task_id:
                state["task_id"] = task_id
                state["status"] = "accepted"
                save_state(state_path, state)
            else:
                state["status"] = "ambiguous"
                save_state(state_path, state)
                raise SkillError(
                    "ambiguous",
                    "QianFlow returned a successful creation response without a safe task locator; do not resubmit automatically.",
                    exit_code=4,
                    details={"state_file": str(state_path), "request_sha256": request_digest},
                )

        return poll_task(args, state, state_path, result_path, transport)


def command_poll(args: argparse.Namespace) -> dict[str, Any]:
    raw_state_path = Path(args.state_file).expanduser().absolute()
    if is_reparse_point(raw_state_path):
        raise SkillError("state", "Refusing a symlink or reparse-point task state file.", exit_code=5)
    assert_no_reparse_ancestors(raw_state_path.parent)
    state_path = raw_state_path.resolve(strict=False)
    if state_path.name != "qianflow-task.json" or state_path.parent.name != ".qianflow-private":
        raise SkillError("state", "State file is not in the task's expected private directory.", exit_code=5)
    output_dir = ensure_safe_directory(state_path.parent.parent)
    result_path = state_path.parent / "qianflow-result.json"
    with exclusive_task_lock(state_path.parent):
        state = load_state(state_path, expected_output_dir=output_dir)
        assert_transport_matches_state(args, state)
        api_key = load_api_key(fixture=bool(args.fixture))
        transport = make_transport(args, api_key)
        assert_transport_matches_state(args, state, transport)
        if state["status"] == "complete":
            files = verify_complete_state(state, output_dir, max_pixels=args.max_pixels)
            verify_result_manifest(result_path, state, files)
            return common_success(
                "poll",
                provider="QianFlow",
                complete=True,
                task_id=state.get("task_id"),
                files=files,
                warnings=state.get("warnings", []),
                state_file=str(state_path),
                result_file=str(result_path),
            )
        if state["status"] == "submitting":
            state["status"] = "ambiguous"
            save_state(state_path, state)
        if not state.get("task_id"):
            raise SkillError(
                "state",
                "This task has no safe task ID to poll; do not submit a replacement automatically.",
                exit_code=5,
                details={"state_file": str(state_path), "status": state["status"]},
            )
        return poll_task(args, state, state_path, result_path, transport)


def add_transport_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--fixture", help="Offline version-1 response fixture; no key, network, spend authorization, or live provenance.")
    parser.add_argument("--request-timeout", type=float, default=30.0, help="Per-request timeout in seconds (default: 30).")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print the JSON result.")


def add_polling_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--timeout", type=int, default=600, help="Total poll deadline, 1–3600 seconds (default: 600).")
    parser.add_argument("--poll-interval", type=float, default=3.0, help="Poll interval, 1–60 seconds (default: 3).")
    parser.add_argument("--allow-asset-host", action="append", default=[], help="Approved HTTPS asset host; repeat for multiple hosts.")
    parser.add_argument("--max-download-mib", type=int, default=25, help="Maximum encoded bytes per image in MiB (default: 25).")
    parser.add_argument("--max-pixels", type=int, default=40_000_000, help="Maximum decoded pixels per image (default: 40000000).")


def add_creation_args(parser: argparse.ArgumentParser, *, edit: bool) -> None:
    parser.add_argument("--model", help="Exact model ID returned by GET /v1/models; defaults to QIANFLOW_IMAGE_MODEL.")
    prompt_group = parser.add_mutually_exclusive_group(required=True)
    prompt_group.add_argument("--prompt", help="Prompt text; prefer --prompt-file to avoid shell history.")
    prompt_group.add_argument("--prompt-file", help="UTF-8 prompt file.")
    if edit:
        parser.add_argument("--image", action="append", required=True, help="User-authorized public HTTPS reference URL; repeat for multiple refs.")
    parser.add_argument("--n", type=int, default=1, help="Number of images, local safety range 1–4 (default: 1).")
    parser.add_argument("--size", default="1024x1024", choices=sorted(ALLOWED_SIZES), help="Documented output size (default: 1024x1024).")
    parser.add_argument("--quality", default="standard", choices=["standard", "high"], help="Image quality (default: standard).")
    parser.add_argument("--output-dir", required=True, help="Directory for clean images; private task state uses a .qianflow-private child.")
    parser.add_argument("--name", default="image", help="Safe ASCII output basename (default: image).")
    parser.add_argument("--dry-run", action="store_true", help="Inspect a sanitized request without credentials, state writes, or network calls.")
    parser.add_argument("--allow-generated-text", action="store_true", help="Explicitly allow model-rendered lettering for a standalone image; never use for final WeChat Chinese typography.")
    parser.add_argument("--confirm-spend", action="store_true", help="Assert user authorization for this real-network paid task; forbidden with --dry-run/--fixture.")
    parser.add_argument("--new-task", action="store_true", help="Archive existing state and intentionally create a new paid task.")
    add_polling_args(parser)
    add_transport_args(parser)


def build_parser() -> argparse.ArgumentParser:
    parser = JsonArgumentParser(description="Generate and safely download images through the QianFlow async image API.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    models = subparsers.add_parser("models", help="List exact model IDs routed for the current API key.")
    add_transport_args(models)

    generate = subparsers.add_parser("generate", help="Submit and poll an asynchronous text-to-image task.")
    add_creation_args(generate, edit=False)

    edit = subparsers.add_parser("edit", help="Submit and poll an asynchronous URL-reference image edit task.")
    add_creation_args(edit, edit=True)

    poll = subparsers.add_parser("poll", help="Resume polling an existing task state without resubmitting.")
    poll.add_argument("--state-file", required=True, help="Path to .qianflow-private/qianflow-task.json.")
    add_polling_args(poll)
    add_transport_args(poll)
    return parser


def validate_args(args: argparse.Namespace) -> None:
    request_timeout = float(getattr(args, "request_timeout", 0))
    if not math.isfinite(request_timeout) or request_timeout <= 0 or request_timeout > 300:
        raise SkillError("input", "--request-timeout must be greater than 0 and at most 300 seconds.")
    if args.command in {"generate", "edit", "poll"}:
        if not 1 <= args.timeout <= 3600:
            raise SkillError("input", "--timeout must be between 1 and 3600 seconds.")
        if not math.isfinite(args.poll_interval) or not 1 <= args.poll_interval <= 60:
            raise SkillError("input", "--poll-interval must be between 1 and 60 seconds.")
        if not 1 <= args.max_download_mib <= 100:
            raise SkillError("input", "--max-download-mib must be between 1 and 100.")
        if not 1_000_000 <= args.max_pixels <= 100_000_000:
            raise SkillError("input", "--max-pixels must be between 1000000 and 100000000.")
        normalized_hosts: list[str] = []
        for host in args.allow_asset_host:
            value = host.strip().rstrip(".").lower()
            if not value or any(char in value for char in "/:@?#"):
                raise SkillError("input", f"Invalid --allow-asset-host value: {host}")
            try:
                value = value.encode("idna").decode("ascii")
            except UnicodeError as exc:
                raise SkillError("input", f"Invalid --allow-asset-host value: {host}") from exc
            if value.startswith("*.") or not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?", value):
                raise SkillError("input", f"Invalid --allow-asset-host value: {host}")
            normalized_hosts.append(value)
        args.allow_asset_host = normalized_hosts
    if args.command in {"generate", "edit"}:
        if not 1 <= args.n <= 4:
            raise SkillError("input", "--n must be between 1 and 4.")
        if args.dry_run and args.fixture:
            raise SkillError("input", "--dry-run and --fixture are mutually exclusive.")
        if args.fixture and args.confirm_spend:
            raise SkillError("input", "--fixture is offline test transport and must not be combined with --confirm-spend.")
        if args.dry_run and args.confirm_spend:
            raise SkillError("input", "--dry-run does not spend and must not be combined with --confirm-spend.")
        if args.new_task and not (args.confirm_spend or args.fixture):
            raise SkillError("authorization", "--new-task also requires --confirm-spend.")
        if args.command == "edit" and not 1 <= len(args.image) <= 8:
            raise SkillError("input", "--image must be provided between 1 and 8 times.")


def main(argv: list[str] | None = None) -> int:
    args: argparse.Namespace | None = None
    operation = "unknown"
    try:
        parser = build_parser()
        args = parser.parse_args(argv)
        operation = args.command
        validate_args(args)
        if args.command == "models":
            result = command_models(args)
        elif args.command == "generate":
            result = submit_or_resume(args, "generate")
        elif args.command == "edit":
            result = submit_or_resume(args, "edit")
        else:
            result = command_poll(args)
        print_json(result, pretty=args.pretty)
        return 0
    except SkillError as exc:
        print_json(error_envelope(operation, exc), pretty=getattr(args, "pretty", False) if args else False)
        return exc.exit_code
    except KeyboardInterrupt:
        exc = SkillError("interrupted", "Interrupted; resume an existing task instead of resubmitting.", exit_code=130)
        print_json(error_envelope(operation, exc), pretty=getattr(args, "pretty", False) if args else False)
        return exc.exit_code
    except Exception:
        exc = SkillError(
            "internal",
            "Unexpected internal failure; raw exception details were withheld to protect prompts and credentials.",
            exit_code=9,
        )
        print_json(error_envelope(operation, exc), pretty=getattr(args, "pretty", False) if args else False)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
