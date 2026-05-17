"""
storage/db.py
Atomic read-modify-write per group via asyncio.Lock.
All file I/O is synchronous (JSON files are tiny; locks make it safe).
"""

import json
import time
import asyncio
from pathlib import Path
from contextlib import asynccontextmanager

from config import DATA_DIR, MAX_TRANSACTIONS

_locks: dict[str, asyncio.Lock] = {}


def _get_lock(group_id) -> asyncio.Lock:
    key = str(group_id)
    if key not in _locks:
        _locks[key] = asyncio.Lock()
    return _locks[key]


def _path(group_id) -> Path:
    return Path(DATA_DIR) / f"{group_id}.json"


def _default_group(owner_id: int) -> dict:
    return {
        "settings": {
            "currency_name": "золото",
            "currency_emoji": "🪙",
            "owner_id": owner_id,
            "admins": [],
            "transfer_fee_percent": 0,
            "transfer_min": 1,
            "transfer_max": None,
        },
        "users": {},
        "transactions": [],
    }


def _read(group_id) -> dict | None:
    p = _path(group_id)
    if not p.exists():
        return None
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def _write(group_id, data: dict) -> None:
    p = _path(group_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def ensure_user(data: dict, user_id: int, username: str | None = None) -> None:
    """Register user in group if not present; update username if changed."""
    uid = str(user_id)
    if uid not in data["users"]:
        data["users"][uid] = {
            "username": username or str(user_id),
            "balance": 0,
            "last_earn": {"quick": 0, "long": 0},
            "stats": {"total_earned": 0, "total_spent": 0, "total_received": 0},
            "banned": False,
        }
    elif username:
        data["users"][uid]["username"] = username


def log_tx(data: dict, from_id, to_id, amount: int, type_: str) -> None:
    """Append a transaction record; prune oldest if over limit."""
    data["transactions"].append({
        "from": from_id,
        "to": to_id,
        "amount": amount,
        "type": type_,
        "ts": int(time.time()),
    })
    if len(data["transactions"]) > MAX_TRANSACTIONS:
        data["transactions"] = data["transactions"][-MAX_TRANSACTIONS:]


def find_by_username(data: dict, username: str) -> tuple[str, dict] | tuple[None, None]:
    """Case-insensitive username lookup. Returns (uid_str, user_dict) or (None, None)."""
    target = username.lstrip("@").lower()
    for uid, udata in data["users"].items():
        if udata.get("username", "").lower() == target:
            return uid, udata
    return None, None


def is_privileged(data: dict, user_id: int) -> bool:
    """True if user is owner or in admins list."""
    s = data["settings"]
    return user_id == s["owner_id"] or user_id in s.get("admins", [])



async def group_exists(group_id) -> bool:
    return _path(group_id).exists()


@asynccontextmanager
async def group_session(group_id, *, create_if_missing: bool = False, owner_id: int = 0):
    """
    Async context manager: locks the group, yields its data dict,
    saves ONLY on clean exit (re-raises without saving on exception).

    Usage:
        async with group_session(chat_id) as data:
            data["users"]["123"]["balance"] += 100
        # saved automatically

    Raises LookupError("group_not_found") if group missing and create_if_missing=False.
    """
    async with _get_lock(group_id):
        data = _read(group_id)
        if data is None:
            if create_if_missing:
                data = _default_group(owner_id)
            else:
                raise LookupError("group_not_found")
        try:
            yield data
        except Exception:
            raise
        else:
            _write(group_id, data)
