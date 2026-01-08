import time
from typing import Any, Dict, List, Optional

from Functions.Tickets.helpers import _read_json, _write_json

_META_PATH = "Database/Tickets/tickets_meta.json"

_DEFAULT_META: Dict[str, Any] = {
    "version": 1,
    "tickets": {},
    "ai_silenced": {},
}


def _merge_defaults(defaults: Dict[str, Any], current: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(defaults)
    for key, value in current.items():
        if isinstance(merged.get(key), dict) and isinstance(value, dict):
            merged[key] = _merge_defaults(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_meta() -> Dict[str, Any]:
    data = _read_json(_META_PATH, {})
    if not isinstance(data, dict):
        data = {}
    merged = _merge_defaults(_DEFAULT_META, data)
    if merged != data:
        _write_json(_META_PATH, merged)
    return merged


def save_meta(payload: Dict[str, Any]) -> Dict[str, Any]:
    merged = _merge_defaults(_DEFAULT_META, payload if isinstance(payload, dict) else {})
    _write_json(_META_PATH, merged)
    return merged


def get_ticket_meta(channel_id: int) -> Optional[Dict[str, Any]]:
    data = load_meta()
    tickets = data.get("tickets", {})
    entry = tickets.get(str(channel_id))
    return entry if isinstance(entry, dict) else None


def ensure_ticket_meta(
    record: Dict[str, Any],
    *,
    form_answers: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    data = load_meta()
    tickets = data.setdefault("tickets", {})
    channel_id = int(record.get("channel_id") or 0)
    now = time.time()
    entry = tickets.get(str(channel_id), {})
    if not isinstance(entry, dict):
        entry = {}

    entry.setdefault("ticket_id", record.get("ticketID"))
    entry.setdefault("category_id", record.get("categoriaID"))
    entry.setdefault("guild_id", record.get("guild_id"))
    entry.setdefault("channel_id", channel_id)
    entry.setdefault("message_id", record.get("message_id"))
    entry.setdefault("user_id", record.get("user_id"))
    entry.setdefault("created_at", record.get("created_at", now))
    entry.setdefault("last_activity", record.get("last_activity", now))
    entry.setdefault("closed_at", None)
    entry.setdefault("status", "open")
    entry.setdefault("priority", None)
    entry.setdefault("assumed_by", None)
    entry.setdefault("archived", False)
    entry.setdefault("added_users", [])
    entry.setdefault("call_channel_id", None)
    entry.setdefault("call_requested", False)
    entry.setdefault("notes", [])
    entry.setdefault("reviews", [])
    entry.setdefault("history", [])
    if form_answers:
        entry["form_answers"] = form_answers

    tickets[str(channel_id)] = entry
    data["tickets"] = tickets
    save_meta(data)
    return entry


def update_ticket_meta(channel_id: int, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    data = load_meta()
    tickets = data.get("tickets", {})
    entry = tickets.get(str(channel_id))
    if not isinstance(entry, dict):
        return None
    entry.update(updates)
    tickets[str(channel_id)] = entry
    data["tickets"] = tickets
    save_meta(data)
    return entry


def set_ticket_closed(channel_id: int, closed_by: Optional[int], reason: Optional[str]) -> None:
    updates = {
        "status": "closed",
        "closed_at": int(time.time()),
        "closed_by": closed_by,
        "close_reason": reason,
    }
    update_ticket_meta(channel_id, updates)


def set_ai_silenced(channel_id: int, value: bool) -> None:
    data = load_meta()
    silenced = data.setdefault("ai_silenced", {})
    if value:
        silenced[str(channel_id)] = True
    else:
        silenced.pop(str(channel_id), None)
    data["ai_silenced"] = silenced
    save_meta(data)


def is_ai_silenced(channel_id: int) -> bool:
    data = load_meta()
    silenced = data.get("ai_silenced", {})
    if not isinstance(silenced, dict):
        return False
    return bool(silenced.get(str(channel_id)))


def log_ticket_event(
    channel_id: int,
    event_type: str,
    author_id: int,
    details: Optional[Dict[str, Any]] = None,
) -> None:
    data = load_meta()
    tickets = data.setdefault("tickets", {})
    entry = tickets.get(str(channel_id))
    if not isinstance(entry, dict):
        entry = {}
    history = entry.setdefault("history", [])
    history.append(
        {
            "type": str(event_type),
            "author_id": int(author_id),
            "timestamp": int(time.time()),
            "details": details or {},
        }
    )
    entry["history"] = history
    tickets[str(channel_id)] = entry
    data["tickets"] = tickets
    save_meta(data)


def list_user_tickets(user_id: int) -> List[Dict[str, Any]]:
    data = load_meta()
    tickets = data.get("tickets", {})
    if not isinstance(tickets, dict):
        return []
    user_entries: List[Dict[str, Any]] = []
    for entry in tickets.values():
        if not isinstance(entry, dict):
            continue
        if str(entry.get("user_id")) == str(user_id):
            user_entries.append(entry)
    return user_entries
