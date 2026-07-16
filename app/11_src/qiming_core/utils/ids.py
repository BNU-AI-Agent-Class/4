"""Identifier helpers."""

from __future__ import annotations

import secrets


def new_id(prefix: str) -> str:
    safe_prefix = "".join(ch for ch in prefix if ch.isalnum() or ch in {"_", "-"}).strip("_-")
    safe_prefix = safe_prefix or "id"
    return f"{safe_prefix}_{secrets.token_hex(8)}"
