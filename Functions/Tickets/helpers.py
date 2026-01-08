import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import disnake

from Functions.VerificarPerms import tem_qualquer_permissao

_TICKET_DB_PATH = "Database/Tickets/ticket.json"
_OPEN_DB_PATH = "Database/Tickets/ticketsAbertos.json"
_CARGOS_PATH = "Database/Server/cargos.json"
_CANAIS_PATH = "Database/Server/canais.json"

_TICKET_ADMIN_SCOPES = [
    "ticket.panel",
    "ticket.tickets",
    "ticket.config",
    "ticket.avancado",
    "ticket.horario",
    "ticket.verificacao",
    "ticket.transcripts",
    "ticket.ai",
    "ticket.ai_api",
    "ticket.paineis",
    "ticket.mensagens_extras",
    "ticket.fechamento",
    "ticket.formulario",
    "ticket.bloqueios",
    "ticket.categorias",
    "ticket.permissoes",
    "ticket.mensagens",
    "ticket.auto_close",
    "ticket.canal",
    "ticket.sync",
]


def _read_json(path: str, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return default


def _write_json(path: str, payload: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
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


def load_ticket_db() -> Dict[str, Any]:
    data = _read_json(_TICKET_DB_PATH, {})
    return data if isinstance(data, dict) else {}


def get_ticket_data(ticket_id: str) -> Optional[Dict[str, Any]]:
    ticket_id = str(ticket_id or "")
    ticket = load_ticket_db().get(ticket_id)
    return ticket if isinstance(ticket, dict) else None


def get_category_data(ticket_id: str, category_id: str) -> Optional[Dict[str, Any]]:
    ticket = get_ticket_data(ticket_id)
    if not ticket:
        return None
    cats = ticket.get("categorias")
    if not isinstance(cats, dict):
        return None
    category = cats.get(str(category_id))
    return category if isinstance(category, dict) else None


def get_support_role_id() -> Optional[int]:
    cargos = _read_json(_CARGOS_PATH, {})
    if not isinstance(cargos, dict):
        return None
    try:
        return int(cargos.get("suporte"))
    except Exception:
        return None


def get_verified_role_id() -> Optional[int]:
    cargos = _read_json(_CARGOS_PATH, {})
    if not isinstance(cargos, dict):
        return None
    try:
        return int(cargos.get("verificado"))
    except Exception:
        return None


def get_logs_channel_id() -> Optional[int]:
    canais = _read_json(_CANAIS_PATH, {})
    if not isinstance(canais, dict):
        return None
    try:
        return int(canais.get("tickets"))
    except Exception:
        return None


def get_verification_channel_id() -> Optional[int]:
    canais = _read_json(_CANAIS_PATH, {})
    if not isinstance(canais, dict):
        return None
    try:
        return int(canais.get("verificacao"))
    except Exception:
        return None


def is_admin(member: disnake.Member) -> bool:
    if tem_qualquer_permissao(member.id, _TICKET_ADMIN_SCOPES):
        return True
    try:
        return bool(member.guild_permissions.administrator)
    except Exception:
        return False


def _has_any_role(member: disnake.Member, role_ids: List[str]) -> bool:
    ids = {str(rid) for rid in role_ids if str(rid).strip()}
    for role in getattr(member, "roles", []):
        if str(role.id) in ids:
            return True
    return False


def is_staff(member: disnake.Member, ticket_cfg: Dict[str, Any]) -> bool:
    if is_admin(member):
        return True
    cfg = ticket_cfg.get("config", {}) if isinstance(ticket_cfg.get("config"), dict) else {}
    perm = cfg.get("permissoes", {}) if isinstance(cfg.get("permissoes"), dict) else {}
    staff_roles = perm.get("staff_roles", []) if isinstance(perm.get("staff_roles"), list) else []
    if staff_roles and _has_any_role(member, [str(rid) for rid in staff_roles]):
        return True
    support_id = get_support_role_id()
    if support_id and _has_any_role(member, [str(support_id)]):
        return True
    return False


def sanitize_channel_name(text: str, *, for_thread: bool) -> str:
    base = re.sub(r"[\n\r\t]+", " ", str(text or "")).strip()
    if for_thread:
        return base[:100] or "ticket"
    safe = re.sub(r"[^a-z0-9-]+", "-", base.lower())
    safe = re.sub(r"-{2,}", "-", safe).strip("-")
    return (safe or "ticket")[:100]


def get_ticket_system(bot: disnake.Client):
    return bot.get_cog("TicketSystem")


async def find_open_record(bot: disnake.Client, channel_id: int) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    system = get_ticket_system(bot)
    if system:
        async with system._open_lock:
            open_id = system._channel_to_open.get(int(channel_id))
            record = system._open_tickets.get(open_id) if open_id else None
            if record:
                return str(open_id), dict(record)

    data = _read_json(_OPEN_DB_PATH, {})
    if not isinstance(data, dict):
        return None, None
    for open_id, record in data.items():
        if not isinstance(record, dict):
            continue
        if str(record.get("channel_id")) == str(channel_id):
            return str(open_id), record
    return None, None


async def update_open_record(
    bot: disnake.Client,
    channel_id: int,
    updates: Dict[str, Any],
) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    system = get_ticket_system(bot)
    if system:
        async with system._open_lock:
            open_id = system._channel_to_open.get(int(channel_id))
            if not open_id or open_id not in system._open_tickets:
                return None, None
            record = dict(system._open_tickets[open_id])
            record.update(updates)
            system._open_tickets[open_id] = record
            system._mark_open_dirty()
            return str(open_id), dict(record)

    data = _read_json(_OPEN_DB_PATH, {})
    if not isinstance(data, dict):
        return None, None
    for open_id, record in data.items():
        if not isinstance(record, dict):
            continue
        if str(record.get("channel_id")) == str(channel_id):
            record.update(updates)
            data[open_id] = record
            _write_json(_OPEN_DB_PATH, data)
            return str(open_id), record
    return None, None
