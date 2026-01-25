import asyncio
import contextlib
import contextvars
import json
import os
import random
import string
import time
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

import disnake
from disnake import ui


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
        "sistema": True,
        "permissoes": True,
        "auditoria": True,
        "definicoes": True,
        "ecloud": True,
        "boasvindas": True,
        "protecao": True,
        "acoes_auto": True,
        "vendas": True,
        "pagamentos": True,
        "produtos": True,
        "saldo": True,
        "giveaways": True,
        "tickets": True,
    },
    "event_overrides": {},
    "embed": {
        "title": "Registro de auditoria",
        "color": "F0B429",
    },
}

_LOCK = asyncio.Lock()
_AUDIT_CONTEXT: contextvars.ContextVar[Optional[Dict[str, Any]]] = contextvars.ContextVar("audit_context", default=None)

_AUDIT_PATH_MAP = {
    "config.json": ("config.update", "sistema", "Configuracao principal"),
    "database/perms.json": ("perms.update", "permissoes", "Permissoes"),
    "database/auth/oauth.json": ("oauth.update", "ecloud", "OAuth2"),
    "database/server/canais.json": ("definicoes.canais.update", "definicoes", "Definicoes - Canais"),
    "database/server/cargos.json": ("definicoes.cargos.update", "definicoes", "Definicoes - Cargos"),
    "database/server/antifake.json": ("definicoes.antifake.update", "definicoes", "Definicoes - Anti Fake"),
    "database/server/boasvindas.json": ("boasvindas.update", "boasvindas", "Boas-vindas"),
    "database/server/protection.json": ("protecao.update", "protecao", "Protecao"),
    "database/server/acoesauto.json": ("acoes_auto.update", "acoes_auto", "Acoes automaticas"),
    "database/server/ai.json": ("tickets.ai.update", "tickets", "Ticket - IA"),
    "database/server/auditoria.json": ("auditoria.update", "auditoria", "Auditoria"),
    "database/vendas/vendas.json": ("vendas.config.update", "vendas", "Vendas - Configuracoes"),
    "database/vendas/pagamentos.json": ("pagamentos.update", "pagamentos", "Pagamentos"),
    "database/vendas/bancosbloqueados.json": ("pagamentos.bancos.update", "pagamentos", "Bancos bloqueados"),
    "database/vendas/produtos.json": ("produtos.update", "produtos", "Produtos"),
    "database/vendas/cupons.json": ("vendas.cupons.update", "vendas", "Cupons"),
    "database/vendas/carrinhos.json": ("vendas.carrinhos.update", "vendas", "Carrinhos"),
    "database/vendas/historicos.json": ("vendas.historicos.update", "vendas", "Historicos"),
    "database/giveaways/config.json": ("giveaways.config.update", "giveaways", "Giveaways - Configuracoes"),
    "database/giveaways/drafts.json": ("giveaways.drafts.update", "giveaways", "Giveaways - Rascunhos"),
    "database/giveaways/giveaways.json": ("giveaways.data.update", "giveaways", "Giveaways - Sorteios"),
    "database/tickets/compras_config.json": ("tickets.compras.update", "tickets", "Ticket - Compras"),
    "database/tickets/ticket.json": ("tickets.config.update", "tickets", "Ticket - Configuracoes"),
    "database/tickets/tickets_meta.json": ("tickets.meta.update", "tickets", "Ticket - Meta"),
    "database/tickets/ticketsabertos.json": ("tickets.abertos.update", "tickets", "Tickets - Abertos"),
    "database/saldo/config.json": ("saldo.config.update", "saldo", "Saldo - Configuracoes"),
}


def _normalize_path(path: str) -> str:
    return str(path or "").replace("\\", "/").lower().strip()


def _audit_defaults_for_path(path: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    key = _normalize_path(path)
    for mapped, meta in _AUDIT_PATH_MAP.items():
        if key.endswith(mapped):
            return meta
    return (None, None, None)


def _label_from_path(path: str) -> str:
    base = os.path.basename(str(path or ""))
    if base.lower().endswith(".json"):
        base = base[:-5]
    base = base.replace("_", " ").replace("-", " ").strip()
    if not base:
        return ""
    return " ".join(part.capitalize() for part in base.split())


def _infer_category_from_source(source: Optional[str]) -> Optional[str]:
    if not source:
        return None
    raw = str(source).lower().strip()
    if raw.startswith("panel."):
        key = raw.split(".", 1)[1]
        mapping = {
            "perms": "permissoes",
            "definicoes": "definicoes",
            "boasvindas": "boasvindas",
            "protecao": "protecao",
            "acoes_auto": "acoes_auto",
            "ecloud": "ecloud",
            "vendas": "vendas",
            "giveaways": "giveaways",
            "ticket": "tickets",
            "tickets": "tickets",
            "ticket_compras": "tickets",
            "saldo": "saldo",
            "auditoria": "auditoria",
            "personalizacao": "sistema",
        }
        return mapping.get(key, key)
    return None


def _infer_category_from_path(path: str) -> Optional[str]:
    key = _normalize_path(path)
    if key.endswith("config.json"):
        if key == "config.json":
            return "sistema"
    if "database/perms.json" in key:
        return "permissoes"
    if "database/auth/" in key:
        return "ecloud"
    if "database/giveaways/" in key:
        return "giveaways"
    if "database/tickets/" in key:
        return "tickets"
    if "database/saldo/" in key:
        return "saldo"
    if "database/vendas/pagamentos.json" in key:
        return "pagamentos"
    if "database/vendas/produtos.json" in key:
        return "produtos"
    if "database/vendas/" in key:
        return "vendas"
    if "database/server/boasvindas" in key:
        return "boasvindas"
    if "database/server/protection" in key:
        return "protecao"
    if "database/server/acoesauto" in key:
        return "acoes_auto"
    if "database/server/auditoria" in key:
        return "auditoria"
    if "database/server/" in key:
        return "definicoes"
    return None


def _changes_summary(before: Any, after: Any, limit: int = 12) -> List[str]:
    if before == after:
        return []
    if isinstance(before, dict) and isinstance(after, dict):
        keys = set(before.keys()) | set(after.keys())
        changed: List[str] = []
        for key in sorted(keys, key=lambda k: str(k))[:limit]:
            if before.get(key) != after.get(key):
                changed.append(str(key))
        if len(keys) > limit:
            changed.append(f"... +{len(keys) - limit} chaves")
        return changed
    return ["value"]


def set_audit_context(
    *,
    inter: Optional[disnake.Interaction] = None,
    action: Optional[str] = None,
    category: Optional[str] = None,
    label: Optional[str] = None,
    target: Optional[Dict[str, Any]] = None,
    extra: Optional[Dict[str, Any]] = None,
    source: Optional[str] = None,
) -> contextvars.Token:
    payload: Dict[str, Any] = {
        "inter": inter,
        "action": action,
        "category": category,
        "label": label,
        "target": target,
        "extra": extra,
        "source": source,
    }
    return _AUDIT_CONTEXT.set(payload)


def reset_audit_context(token: contextvars.Token) -> None:
    _AUDIT_CONTEXT.reset(token)


@contextlib.contextmanager
def audit_context(
    *,
    inter: Optional[disnake.Interaction] = None,
    action: Optional[str] = None,
    category: Optional[str] = None,
    label: Optional[str] = None,
    target: Optional[Dict[str, Any]] = None,
    extra: Optional[Dict[str, Any]] = None,
    source: Optional[str] = None,
):
    token = set_audit_context(
        inter=inter,
        action=action,
        category=category,
        label=label,
        target=target,
        extra=extra,
        source=source,
    )
    try:
        yield
    finally:
        reset_audit_context(token)


def _current_audit_context() -> Optional[Dict[str, Any]]:
    ctx = _AUDIT_CONTEXT.get()
    return ctx if isinstance(ctx, dict) else None


def _schedule_audit_task(coro: "asyncio.Future") -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    loop.create_task(coro)


def audit_write_json(
    path: str,
    payload: Any,
    *,
    writer: Optional[Any] = None,
    inter: Optional[disnake.Interaction] = None,
    action: Optional[str] = None,
    category: Optional[str] = None,
    label: Optional[str] = None,
    target: Optional[Dict[str, Any]] = None,
    extra: Optional[Dict[str, Any]] = None,
    source: Optional[str] = None,
) -> None:
    before = _read_json(path, None)
    if writer:
        writer(path, payload)
    else:
        _write_json(path, payload)
    after = _read_json(path, None)

    ctx = _current_audit_context()
    ctx_inter = ctx.get("inter") if ctx else None
    ctx_action = ctx.get("action") if ctx else None
    ctx_category = ctx.get("category") if ctx else None
    ctx_label = ctx.get("label") if ctx else None
    ctx_target = ctx.get("target") if ctx else None
    ctx_extra = ctx.get("extra") if ctx else None
    ctx_source = ctx.get("source") if ctx else None
    resolved_inter = inter or ctx_inter
    context_present = bool(
        resolved_inter
        or ctx_action
        or ctx_category
        or ctx_label
        or ctx_target
        or ctx_extra
        or ctx_source
        or source
        or action
        or category
        or label
    )
    if not context_present:
        return

    default_action, default_category, default_label = _audit_defaults_for_path(path)
    final_source = source or ctx_source
    final_action = action or ctx_action or default_action
    if not final_action:
        final_action = "panel.update"
    if not final_action:
        return

    if before == after:
        return

    final_category = (
        category
        or ctx_category
        or default_category
        or _infer_category_from_source(final_source)
        or _infer_category_from_path(path)
        or "sistema"
    )
    final_label = (
        label
        or ctx_label
        or default_label
        or _label_from_path(path)
        or "Atualizacao de configuracao"
    )

    final_target = target or ctx_target
    if not final_target:
        final_target = {"type": "config", "path": path}

    final_extra: Dict[str, Any] = {}
    if isinstance(ctx_extra, dict):
        final_extra.update(ctx_extra)
    if isinstance(extra, dict):
        final_extra.update(extra)
    changes = _changes_summary(before, after)
    final_extra.setdefault("path", path)
    if changes:
        final_extra.setdefault("changed", changes)

    _schedule_audit_task(
        log_audit_event(
            inter=resolved_inter,
            action=final_action,
            category=final_category,
            label=final_label,
            target=final_target,
            before=before,
            after=after,
            extra=final_extra or None,
            source=final_source,
        )
    )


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
    audit_write_json(_CONFIG_PATH, merged)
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
        return [{"path": "value", "before": _stringify(before), "after": _stringify(after), "kind": "update"}]
    flat_before = _flatten_payload(before)
    flat_after = _flatten_payload(after)
    changes: List[Dict[str, str]] = []
    keys = set(flat_before.keys()) | set(flat_after.keys())
    for key in sorted(keys):
        if flat_before.get(key) != flat_after.get(key):
            if key not in flat_before:
                kind = "add"
            elif key not in flat_after:
                kind = "remove"
            else:
                kind = "update"
            changes.append(
                {
                    "path": key,
                    "before": flat_before.get(key, "<unset>"),
                    "after": flat_after.get(key, "<unset>"),
                    "kind": kind,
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


def _severity_label(value: Any) -> str:
    raw = str(value or "info").lower()
    if raw in {"warn", "warning", "aviso"}:
        return "Aviso"
    if raw in {"error", "erro", "critical", "critico"}:
        return "Critico"
    if raw in {"success", "sucesso"}:
        return "Sucesso"
    return "Info"


def _severity_colour(value: Any, fallback: int) -> disnake.Colour:
    raw = str(value or "info").lower()
    if raw in {"warn", "warning", "aviso"}:
        return disnake.Colour(0xF2C94C)
    if raw in {"error", "erro", "critical", "critico"}:
        return disnake.Colour(0xEB5757)
    if raw in {"success", "sucesso"}:
        return disnake.Colour(0x27AE60)
    return disnake.Colour(fallback)


def _accent_colour(config: Dict[str, Any], severity: Any) -> disnake.Colour:
    embed_cfg = config.get("embed", {}) if isinstance(config.get("embed", {}), dict) else {}
    color_hex = str(embed_cfg.get("color") or "F0B429").lstrip("#")
    try:
        base = int(color_hex, 16)
    except Exception:
        base = 0xF0B429
    return _severity_colour(severity, base)


def _resolve_user_label(entry: Dict[str, Any], guild: Optional[disnake.Guild]) -> str:
    user_id = entry.get("user_id")
    user_tag = entry.get("user_tag") or "Sistema"
    if user_id and guild:
        try:
            member = guild.get_member(int(user_id))
        except Exception:
            member = None
        if member:
            return f"{member.display_name} (`{user_id}`)"
    if user_id:
        return f"{user_tag} (`{user_id}`)"
    return str(user_tag)


def _resolve_thumb_url(entry: Dict[str, Any], *, guild: Optional[disnake.Guild], bot: Optional[disnake.Client]) -> str:
    user_id = entry.get("user_id")
    if user_id and guild:
        try:
            member = guild.get_member(int(user_id))
        except Exception:
            member = None
        if member and getattr(member, "display_avatar", None):
            return member.display_avatar.url
    if guild and getattr(guild, "icon", None):
        return guild.icon.url
    if bot and getattr(bot, "user", None):
        return bot.user.display_avatar.url
    return "https://cdn.discordapp.com/embed/avatars/0.png"


def _resolve_channel_label(channel_id: Optional[int], guild: Optional[disnake.Guild]) -> str:
    if not channel_id:
        return ""
    if guild:
        try:
            channel = guild.get_channel(int(channel_id))
        except Exception:
            channel = None
        if channel:
            return f"#{channel.name}"
    return f"#{channel_id}"


def _format_changes_block(changes: List[Dict[str, Any]], *, limit: int) -> str:
    if not changes:
        return ""
    lines = []
    for item in changes[:limit]:
        kind = str(item.get("kind") or "update").lower()
        prefix = {"add": "+", "remove": "-", "update": "~"}.get(kind, "~")
        path = _truncate(item.get("path") or "campo", 28)
        before = _truncate(item.get("before", "<unset>"), 40)
        after = _truncate(item.get("after", "<unset>"), 40)
        lines.append(f"{prefix} {path}: {before} -> {after}")
    if len(changes) > limit:
        lines.append(f"... +{len(changes) - limit} mudancas")
    return "```\n" + "\n".join(lines) + "\n```"


def _format_extra_block(extra: Any, *, limit: int) -> str:
    if not extra:
        return ""
    if not isinstance(extra, dict):
        return "```\n" + _truncate(_stringify(extra, limit=200), 200) + "\n```"
    lines = []
    for key in list(extra.keys())[:limit]:
        value = extra.get(key)
        lines.append(f"{key}: {_truncate(_stringify(value, limit=80), 80)}")
    if len(extra) > limit:
        lines.append(f"... +{len(extra) - limit} itens")
    return "```\n" + "\n".join(lines) + "\n```"


def _build_components(
    entry: Dict[str, Any],
    config: Dict[str, Any],
    *,
    guild: Optional[disnake.Guild],
    bot: Optional[disnake.Client],
) -> List[ui.UIComponent]:
    embed_cfg = config.get("embed", {}) if isinstance(config.get("embed", {}), dict) else {}
    title_base = embed_cfg.get("title") or "Registro de auditoria"
    label = entry.get("label") or entry.get("action") or "Evento"
    action = entry.get("action") or "-"
    category = entry.get("category") or "sistema"
    severity = _severity_label(entry.get("severity"))
    ts = int(entry.get("timestamp") or time.time())
    when_full = f"<t:{ts}:F>"
    when_rel = f"<t:{ts}:R>"
    user_text = _resolve_user_label(entry, guild)
    target_text = _format_target(entry.get("target"))
    context = entry.get("context") or {}
    channel_id = context.get("channel_id") if isinstance(context, dict) else None
    channel_text = _resolve_channel_label(channel_id, guild)
    source = context.get("source") if isinstance(context, dict) else None

    header = f"**{title_base}**\n-# {label} • {category} • {severity}"
    details = [
        f"**Quando:** {when_full} ({when_rel})",
        f"**Acao:** `{_truncate(action, 120)}`",
        f"**Usuario:** {user_text}",
    ]
    if target_text:
        details.append(f"**Alvo:** `{_truncate(target_text, 120)}`")
    if channel_text:
        details.append(f"**Canal:** {channel_text}")
    if source:
        details.append(f"**Origem:** `{_truncate(source, 80)}`")

    compact = bool(config.get("compact", True))
    changes = entry.get("changes") or []
    extra = entry.get("extra") or {}
    include_changes = bool(config.get("include_changes", True)) and bool(changes)
    include_extra = bool(config.get("include_extra", True)) and bool(extra)
    changes_limit = 3 if compact else 6
    extra_limit = 3 if compact else 6

    if changes:
        adds = sum(1 for item in changes if str(item.get("kind") or "") == "add")
        removes = sum(1 for item in changes if str(item.get("kind") or "") == "remove")
        updates = sum(1 for item in changes if str(item.get("kind") or "update") == "update")
        parts = []
        if adds:
            parts.append(f"{adds} adicoes")
        if removes:
            parts.append(f"{removes} remocoes")
        if updates:
            parts.append(f"{updates} alteracoes")
        if parts:
            details.append(f"**Mudancas:** {len(changes)} ({', '.join(parts)})")

    components: List[ui.UIComponent] = [
        ui.Container(
            ui.Section(
                ui.TextDisplay(header),
                accessory=ui.Thumbnail(_resolve_thumb_url(entry, guild=guild, bot=bot)),
            ),
            ui.Separator(),
            ui.TextDisplay("\n".join(details)),
            accent_colour=_accent_colour(config, entry.get("severity")),
        )
    ]

    if include_changes:
        components.append(
            ui.Container(
                ui.TextDisplay("**Mudancas**\n" + _format_changes_block(changes, limit=changes_limit)),
            )
        )

    if include_extra:
        components.append(
            ui.Container(
                ui.TextDisplay("**Detalhes**\n" + _format_extra_block(extra, limit=extra_limit)),
            )
        )

    entry_id = entry.get("id") or "-"
    components.append(ui.Container(ui.TextDisplay(f"-# ID: {entry_id}")))
    return components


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
            kind = str(item.get("kind") or "update").lower()
            prefix = {"add": "+", "remove": "-", "update": "~"}.get(kind, "~")
            path = item.get("path") or "campo"
            before = item.get("before", "<unset>")
            after = item.get("after", "<unset>")
            line = f"{prefix} {path}: {before} -> {after}"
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
                    components = _build_components(entry, config, guild=guild, bot=bot)
                    await channel.send(components=components)
                except Exception:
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
