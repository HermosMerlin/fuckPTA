"""Windows-local encrypted storage helpers."""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
from typing import Any


_IS_WINDOWS = ctypes.sizeof(ctypes.c_void_p) > 0 and hasattr(ctypes, "windll")
_APP_ENTROPY = b"FuckPTA"
_CRYPTPROTECT_UI_FORBIDDEN = 0x01


if _IS_WINDOWS:
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_byte)),
        ]


def is_supported() -> bool:
    return _IS_WINDOWS


def _require_windows() -> None:
    if not _IS_WINDOWS:
        raise RuntimeError("Encrypted local storage is only supported on Windows.")


def _blob_from_bytes(data: bytes) -> tuple["DATA_BLOB", ctypes.Array[ctypes.c_char]]:
    if not data:
        data = b""
    buffer = ctypes.create_string_buffer(data, len(data))
    blob = DATA_BLOB(
        cbData=len(data),
        pbData=ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)),
    )
    return blob, buffer


def _optional_entropy() -> tuple["DATA_BLOB", ctypes.Array[ctypes.c_char]]:
    return _blob_from_bytes(_APP_ENTROPY)


def encrypt_bytes(data: bytes) -> bytes:
    _require_windows()
    input_blob, input_buffer = _blob_from_bytes(data)
    entropy_blob, entropy_buffer = _optional_entropy()
    output_blob = DATA_BLOB()

    del input_buffer, entropy_buffer

    ok = crypt32.CryptProtectData(
        ctypes.byref(input_blob),
        None,
        ctypes.byref(entropy_blob),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(output_blob),
    )
    if not ok:
        raise ctypes.WinError()

    try:
        return ctypes.string_at(output_blob.pbData, output_blob.cbData)
    finally:
        kernel32.LocalFree(output_blob.pbData)


def decrypt_bytes(data: bytes) -> bytes:
    _require_windows()
    input_blob, input_buffer = _blob_from_bytes(data)
    entropy_blob, entropy_buffer = _optional_entropy()
    output_blob = DATA_BLOB()

    del input_buffer, entropy_buffer

    ok = crypt32.CryptUnprotectData(
        ctypes.byref(input_blob),
        None,
        ctypes.byref(entropy_blob),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(output_blob),
    )
    if not ok:
        raise ctypes.WinError()

    try:
        return ctypes.string_at(output_blob.pbData, output_blob.cbData)
    finally:
        kernel32.LocalFree(output_blob.pbData)


def save_encrypted_json(path: str | Path, payload: Any) -> None:
    raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    encrypted = encrypt_bytes(raw)
    wrapped = {
        "kind": "dpapi-json",
        "data": base64.b64encode(encrypted).decode("ascii"),
    }
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(wrapped, indent=2), encoding="utf-8")


def load_encrypted_json(path: str | Path, default: Any) -> Any:
    target = Path(path)
    if not target.exists():
        return default

    wrapped = json.loads(target.read_text(encoding="utf-8"))
    encoded = wrapped.get("data")
    if not encoded:
        return default

    decrypted = decrypt_bytes(base64.b64decode(encoded))
    return json.loads(decrypted.decode("utf-8"))
