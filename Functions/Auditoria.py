import asyncio
import json
import os
import random
import string
import time
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

import disnake


_CONFIG_PATH = "Database/Server/auditoria.json"
_LOG_PATH = "Database/Auditoria/logs.json"

_DEFAULT_CONFIG: Dict[str, Any] = {
    "enabled": True,
    "log_to_channel": True,
    "log_to_file": True,
    "channel_id": None,
    "max_entries": 2000,
    "retention_days": 30,
    "include_changes": True,
    "include_extra": True,
    "compact": True,
    "redact_fields": [
        "token",
        "secret",
        "access_key",
        "client_secret",
        "client_id",
        "clientsecret",
        "clientid",
        "authorization",
        "api_key",
        "adminkey",
        "masterkey",
        "pix",
    ],
    "categories": {
        "produtos": True,
        "pagamentos": True,
        "giveaways": True,
        "tickets": True,
        "sistema": True,
    },
    "event_overrides": {},
    "embed": {
        "title": "Registro de auditoria",
        "color": "F0B429",
    },
}

_LOCK = asyncio.Lock()


def _ensure_dir(path: str) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)


def _read_json(path: str, default: Any) -> Any:
    _ensure_dir(path)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return default


def _write_json(path: str, payload: Any) -> None:
    _ensure_dir(path)
    temp_path = f"{path}.tmp"
    with open(temp_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=4, ensure_ascii=True)
    try:
        os.replace(temp_path, path)
    except Exception:
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=4, ensure_ascii=True)
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except Exception:
            pass


def _merge_defaults(defaults: Dict[str, Any], current: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(defaults)
    for key, value in current.items():
        if isinstance(merged.get(key), dict) and isinstance(value, dict):
            merged[key] = _merge_defaults(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_audit_config() -> Dict[str, Any]:
    data = _read_json(_CONFIG_PATH, {})
    if not isinstance(data, dict):
        data = {}
    merged = _merge_defaults(_DEFAULT_CONFIG, data)
    if merged != data:
        _write_json(_CONFIG_PATH, merged)
    return merged


def save_audit_config(payload: Dict[str, Any]) -> Dict[str, Any]:
    merged = _merge_defaults(_DEFAULT_CONFIG, payload if isinstance(payload, dict) else {})
    _write_json(_CONFIG_PATH, merged)
    return merged


def _load_logs() -> List[Dict[str, Any]]:
    data = _read_json(_LOG_PATH, [])
    if not isinstance(data, list):
        data = []
    return [item for item in data if isinstance(item, dict)]


def _write_logs(entries: List[Dict[str, Any]]) -> None:
    _write_json(_LOG_PATH, entries)


def _generate_id(length: int = 8) -> str:
    alphabet = string.ascii_uppercase + string.digits
    return "AUD-" + "".join(random.choice(alphabet) for _ in range(length))


def _resolve_channel_id(config: Dict[str, Any]) -> Optional[int]:
    channel_id = config.get("channel_id")
    try:
        if channel_id:
            return int(channel_id)
    except Exception:
        pass
    canais = _read_json("Database/Server/canais.json", {})
    if isinstance(canais, dict):
        try:
            value = canais.get("registroauditoria")
            return int(value) if value else None
        except Exception:
            return None
    return None


def _should_redact(key: str, tokens: Iterable[str]) -> bool:
    key_lower = str(key).lower()
    for token in tokens:
        if token and str(token).lower() in key_lower:
            return True
    return False


def _sanitize_payload(
    payload: Any,
    *,
    redactions: Iterable[str],
    depth: int = 0,
    max_depth: int = 4,
    max_items: int = 15,
) -> Any:
    if depth > max_depth:
        return "<depth_limit>"
    if isinstance(payload, dict):
        sanitized: Dict[str, Any] = {}
        for key, value in payload.items():
            if _should_redact(str(key), redactions):
                sanitized[str(key)] = "***"
            else:
                sanitized[str(key)] = _sanitize_payload(
                    value,
                    redactions=redactions,
                    depth=depth + 1,
                    max_depth=max_depth,
                    max_items=max_items,
                )
        return sanitized
    if isinstance(payload, list):
        output: List[Any] = []
        for item in payload[:max_items]:
            output.append(
                _sanitize_payload(
                    item,
                    redactions=redactions,
                    depth=depth + 1,
                    max_depth=max_depth,
                    max_items=max_items,
                )
            )
        if len(payload) > max_items:
            output.append("...")
        return output
    if isinstance(payload, str):
        return payload if len(payload) <= 400 else payload[:397] + "..."
    if payload is None or isinstance(payload, (int, float, bool)):
        return payload
    return str(payload)


def _stringify(value: Any, limit: int = 180) -> str:
    if value is None:
        text = "null"
    elif isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, (int, float)):
        text = str(value)
    elif isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=True, sort_keys=True)
        except Exception:
            text = str(value)
    if len(text) > limit:
        return text[: limit - 3] + "..."
    return text


def _flatten_payload(
    payload: Any,
    *,
    prefix: str = "",
    depth: int = 0,
    max_depth: int = 3,
) -> Dict[str, str]:
    if depth > max_depth:
        return {prefix or "value": "<depth_limit>"}
    if isinstance(payload, dict):
        if not payload:
            return {prefix or "value": "{}"}
        output: Dict[str, str] = {}
        for key in sorted(payload.keys(), key=lambda k: str(k)):
            path = f"{prefix}.{key}" if prefix else str(key)
            output.update(_flatten_payload(payload[key], prefix=path, depth=depth + 1, max_depth=max_depth))
        return output
    if isinstance(payload, list):
        label = prefix or "value"
        return {label: f"[{len(payload)} items]"}
    return {prefix or "value": _stringify(payload)}


def _diff_payload(before: Any, after: Any) -> List[Dict[str, str]]:
    if before is None and after is None:
        return []
    if not isinstance(before, dict) or not isinstance(after, dict):
        if before == after:
            return []
        return [{"path": "value", "before": _stringify(before), "after": _stringify(after)}]
    flat_before = _flatten_payload(before)
    flat_after = _flatten_payload(after)
    changes: List[Dict[str, str]] = []
    keys = set(flat_before.keys()) | set(flat_after.keys())
    for key in sorted(keys):
        if flat_before.get(key) != flat_after.get(key):
            changes.append(
                {
                    "path": key,
                    "before": flat_before.get(key, "<unset>"),
                    "after": flat_after.get(key, "<unset>"),
                }
            )
    return changes


def _truncate(text: str, limit: int) -> str:
    if text is None:
        return ""
    text = str(text)
    if len(text) > limit:
        return text[: limit - 3] + "..."
    return text


def _format_target(target: Optional[Dict[str, Any]]) -> str:
    if not target:
        return ""
    if isinstance(target, dict):
        label = target.get("name") or target.get("label") or target.get("title") or ""
        target_id = target.get("id")
        target_type = target.get("type") or ""
        parts = []
        if label:
            parts.append(str(label))
        if target_type:
            parts.append(f"[{target_type}]")
        if target_id:
            parts.append(f"({target_id})")
        return " ".join(parts).strip()
    return _stringify(target)


def _build_embed(entry: Dict[str, Any], config: Dict[str, Any]) -> disnake.Embed:
    embed_cfg = config.get("embed", {}) if isinstance(config.get("embed", {}), dict) else {}
    title_base = embed_cfg.get("title") or "Registro de auditoria"
    label = entry.get("label") or entry.get("action") or "Evento"
    color_hex = str(embed_cfg.get("color") or "F0B429").lstrip("#")
    try:
        color_value = int(color_hex, 16)
    except Exception:
        color_value = 0xF0B429

    embed = disnake.Embed(
        title=f"{title_base} • {label}",
        color=disnake.Colour(color_value),
        timestamp=datetime.fromtimestamp(int(entry.get("timestamp", time.time())), tz=timezone.utc),
    )

    user_id = entry.get("user_id")
    user_tag = entry.get("user_tag") or "Desconhecido"
    user_line = f"<@{user_id}>" if user_id else user_tag
    if user_id:
        user_line = f"{user_line} (`{user_id}`)"

    embed.add_field(name="Acao", value=_truncate(entry.get("action") or "-", 1024), inline=True)
    embed.add_field(name="Categoria", value=_truncate(entry.get("category") or "-", 1024), inline=True)
    embed.add_field(name="Usuario", value=_truncate(user_line, 1024), inline=False)

    target_text = _format_target(entry.get("target"))
    if target_text:
        embed.add_field(name="Alvo", value=_truncate(target_text, 1024), inline=False)

    context = entry.get("context") or {}
    channel_id = context.get("channel_id")
    if channel_id:
        embed.add_field(name="Canal", value=f"<#{channel_id}> (`{channel_id}`)", inline=False)

    changes = entry.get("changes") or []
    if config.get("include_changes", True) and changes:
        lines = []
        for item in changes[:8]:
            path = item.get("path") or "campo"
            before = item.get("before", "<unset>")
            after = item.get("after", "<unset>")
            line = f"- {path}: {before} -> {after}"
            lines.append(_truncate(line, 180))
        if len(changes) > 8:
            lines.append(f"... +{len(changes) - 8} mudancas")
        embed.add_field(name="Mudancas", value=_truncate("\n".join(lines), 1024), inline=False)

    extra = entry.get("extra") or {}
    if config.get("include_extra", True) and extra:
        extra_text = _truncate(_stringify(extra, limit=900), 900)
        embed.add_field(name="Detalhes", value=extra_text or "-", inline=False)

    embed.set_footer(text=f"ID: {entry.get('id', '-')}")
    return embed


def _prune_logs(entries: List[Dict[str, Any]], config: Dict[str, Any]) -> List[Dict[str, Any]]:
    max_entries = int(config.get("max_entries") or 0)
    retention_days = int(config.get("retention_days") or 0)
    now_ts = int(time.time())
    if retention_days > 0:
        cutoff = now_ts - int(retention_days * 86400)
        entries = [e for e in entries if int(e.get("timestamp") or 0) >= cutoff]
    if max_entries > 0 and len(entries) > max_entries:
        entries = entries[-max_entries:]
    return entries


async def log_audit_event(
    *,
    inter: Optional[disnake.Interaction] = None,
    bot: Optional[disnake.Client] = None,
    guild: Optional[disnake.Guild] = None,
    user: Optional[disnake.abc.User] = None,
    action: str,
    category: str,
    label: Optional[str] = None,
    target: Optional[Dict[str, Any]] = None,
    before: Optional[Any] = None,
    after: Optional[Any] = None,
    extra: Optional[Dict[str, Any]] = None,
    severity: str = "info",
    source: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    config = load_audit_config()
    if not config.get("enabled", True):
        return None

    overrides = config.get("event_overrides", {})
    if isinstance(overrides, dict) and action in overrides:
        if not overrides.get(action):
            return None
    else:
        categories = config.get("categories", {})
        if isinstance(categories, dict) and not categories.get(category, True):
            return None

    if inter:
        if not guild:
            guild = getattr(inter, "guild", None)
        if not user:
            user = getattr(inter, "user", None)
        if not bot:
            bot = getattr(inter, "bot", None) or getattr(inter, "client", None)
        if not source:
            source = inter.__class__.__name__

    redact = config.get("redact_fields", [])
    sanitized_before = _sanitize_payload(before, redactions=redact)
    sanitized_after = _sanitize_payload(after, redactions=redact)
    sanitized_extra = _sanitize_payload(extra or {}, redactions=redact)
    sanitized_target = _sanitize_payload(target or {}, redactions=redact)

    changes = _diff_payload(sanitized_before, sanitized_after) if config.get("include_changes", True) else []

    entry: Dict[str, Any] = {
        "id": _generate_id(),
        "timestamp": int(time.time()),
        "severity": severity,
        "action": str(action),
        "category": str(category),
        "label": str(label) if label else None,
        "guild_id": guild.id if guild else None,
        "guild_name": guild.name if guild else None,
        "user_id": user.id if user else None,
        "user_tag": str(user) if user else None,
        "target": sanitized_target or None,
        "before": sanitized_before if before is not None else None,
        "after": sanitized_after if after is not None else None,
        "changes": changes,
        "extra": sanitized_extra if sanitized_extra else None,
    }

    context: Dict[str, Any] = {}
    if inter:
        if getattr(inter, "id", None):
            context["interaction_id"] = inter.id
        if getattr(inter, "channel", None):
            context["channel_id"] = inter.channel.id
        if getattr(inter, "message", None):
            context["message_id"] = inter.message.id
    if source:
        context["source"] = source
    if context:
        entry["context"] = context

    if config.get("log_to_file", True):
        async with _LOCK:
            logs = _load_logs()
            logs.append(entry)
            logs = _prune_logs(logs, config)
            _write_logs(logs)

    if config.get("log_to_channel", True) and bot:
        channel_id = _resolve_channel_id(config)
        if channel_id:
            channel = bot.get_channel(channel_id)
            if channel is None:
                try:
                    channel = await bot.fetch_channel(channel_id)
                except Exception:
                    channel = None
            if channel:
                try:
                    embed = _build_embed(entry, config)
                    await channel.send(embed=embed)
                except Exception:
                    pass

    return entry


def list_audit_logs() -> List[Dict[str, Any]]:
    return _load_logs()


def clear_audit_logs() -> None:
    _write_logs([])
