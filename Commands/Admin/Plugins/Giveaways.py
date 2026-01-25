from __future__ import annotations

import asyncio
import io
import json
import os
import random
import re
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import disnake
from disnake import ui
from disnake.ext import commands, tasks

from Functions.CarregarEmojis import *  # noqa: F403
from Functions.VerificarPerms import *  # noqa: F403
from Functions.Auditoria import log_audit_event, audit_write_json, audit_context


_DB_GIVEAWAYS = os.path.join("Database", "Giveaways", "giveaways.json")
_DB_DRAFTS = os.path.join("Database", "Giveaways", "drafts.json")
_DB_CONFIG = os.path.join("Database", "Giveaways", "config.json")
_TEMP_DIR = os.path.join("Database", "Giveaways", "temp")
_DB_PRODUTOS = os.path.join("Database", "Vendas", "produtos.json")
_DB_VENDAS = os.path.join("Database", "Vendas", "vendas.json")

_HEX_RE = re.compile(r"^[0-9A-Fa-f]{6}$")
_DURATION_RE = re.compile(r"(\d+)\s*([smhdw])")


def _ensure_dir(path: str) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)


def _save_json(path: str, data: Any) -> None:
    def _writer(dest: str, payload: Any) -> None:
        _ensure_dir(dest)
        with open(dest, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=4, ensure_ascii=False)

    audit_write_json(path, data, writer=_writer)


def _load_json(path: str, default: Any) -> Any:
    _ensure_dir(path)
    if not os.path.exists(path):
        _save_json(path, default)
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        try:
            os.replace(path, path + ".corrompido.bak")
        except Exception:
            pass
        _save_json(path, default)
        return default


def _default_config() -> Dict[str, Any]:
    return {
        "defaults": {
            "title": "Giveaway",
            "description": "Clique no botao para participar.",
            "prize": "Premio",
            "rules": "",
            "duration": "1h",
            "winners": 1,
            "entries_per_user": 1,
            "max_entries_per_user": 1,
            "channel_id": "",
            "message_template": (
                "**{title}**\n"
                "{description}\n\n"
                "**Premio**\n{prize}\n\n"
                "**Detalhes**\n"
                "- Fim: {ends_at}\n"
                "- Ganhadores: {winners}\n"
                "- Entradas por usuario: {entries}\n"
                "{rules_block}"
            ),
            "reserve_stock": True,
            "update_message": True,
            "bonus_roles": {},
        }
    }


def _now_ts() -> int:
    return int(time.time())


def _generate_id(length: int = 10) -> str:
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    return "".join(random.choices(alphabet, k=length))


def _safe_int(value: Any, default: int, min_value: Optional[int] = None, max_value: Optional[int] = None) -> int:
    try:
        num = int(str(value).strip())
    except Exception:
        return default
    if min_value is not None and num < min_value:
        return min_value
    if max_value is not None and num > max_value:
        return max_value
    return num


def _parse_duration(text: str) -> Optional[int]:
    if not text:
        return None
    cleaned = str(text).strip().lower()
    if cleaned.isdigit():
        seconds = int(cleaned) * 60
        return seconds if seconds > 0 else None

    total = 0
    for number, unit in _DURATION_RE.findall(cleaned):
        value = int(number)
        if unit == "s":
            total += value
        elif unit == "m":
            total += value * 60
        elif unit == "h":
            total += value * 3600
        elif unit == "d":
            total += value * 86400
        elif unit == "w":
            total += value * 604800
    return total if total > 0 else None


def _format_relative(ts: Optional[int]) -> str:
    if not ts:
        return "-"
    return f"<t:{int(ts)}:R>"


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return ""


def _normalize_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    text = text.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", "\t")
    return text


def _clean_text_block(text: str) -> str:
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    while "\n\n\n" in cleaned:
        cleaned = cleaned.replace("\n\n\n", "\n\n")
    return cleaned.strip()


def _render_template(template: str, data: Dict[str, Any]) -> str:
    try:
        safe_template = _normalize_text(template)
        payload = {k: _normalize_text(v) for k, v in data.items()}
        rendered = safe_template.format_map(_SafeDict(payload))
        return _clean_text_block(rendered)
    except Exception:
        return _normalize_text(template)


# =============================================================================
# Config / Brand Helpers
# =============================================================================

def _get_config() -> Dict[str, Any]:
    cfg = _load_json(_DB_CONFIG, _default_config())
    if not isinstance(cfg, dict):
        cfg = _default_config()
    defaults = cfg.get("defaults", {})
    if not isinstance(defaults, dict):
        defaults = {}
    base = _default_config()["defaults"]
    for key, value in base.items():
        defaults.setdefault(key, value)
    if not isinstance(defaults.get("bonus_roles", {}), dict):
        defaults["bonus_roles"] = {}
    cfg["defaults"] = defaults
    return cfg


def _save_config(cfg: Dict[str, Any]) -> None:
    _save_json(_DB_CONFIG, cfg)


def _load_giveaways() -> Dict[str, Any]:
    data = _load_json(_DB_GIVEAWAYS, {})
    return data if isinstance(data, dict) else {}


def _save_giveaways(data: Dict[str, Any]) -> None:
    _save_json(_DB_GIVEAWAYS, data)


def _load_drafts() -> Dict[str, Any]:
    data = _load_json(_DB_DRAFTS, {})
    return data if isinstance(data, dict) else {}


def _save_drafts(data: Dict[str, Any]) -> None:
    _save_json(_DB_DRAFTS, data)


def _get_vendas_config() -> Dict[str, Any]:
    return _load_json(
        _DB_VENDAS,
        {
            "instrucoes": "",
            "marca": {"url": "", "cores": {"principal": "00FFFF", "sec": "0A0F1A"}},
        },
    )


def _is_hex_color(value: Optional[str]) -> bool:
    return bool(value and _HEX_RE.fullmatch(str(value).strip()))


def _brand_accent(inter_or_guild: Any) -> disnake.Colour:
    cfg = _get_vendas_config()
    hex_color = str(cfg.get("marca", {}).get("cores", {}).get("principal", "00FFFF"))
    if not _is_hex_color(hex_color):
        hex_color = "00FFFF"
    return disnake.Colour(int(hex_color, 16))


def _brand_secondary(inter_or_guild: Any) -> disnake.Colour:
    cfg = _get_vendas_config()
    hex_color = str(cfg.get("marca", {}).get("cores", {}).get("sec", "0A0F1A"))
    if not _is_hex_color(hex_color):
        hex_color = "0A0F1A"
    return disnake.Colour(int(hex_color, 16))


def _guild_thumb_url(inter_or_guild: Any) -> str:
    if isinstance(inter_or_guild, disnake.Guild):
        if inter_or_guild.icon:
            return inter_or_guild.icon.url
        return ""
    guild = getattr(inter_or_guild, "guild", None)
    if guild and getattr(guild, "icon", None):
        return guild.icon.url
    return ""


def _brand_thumb_url(inter_or_guild: Any) -> str:
    cfg = _get_vendas_config()
    url = str(cfg.get("marca", {}).get("url", "") or "").strip()
    if url:
        return url
    url = _guild_thumb_url(inter_or_guild)
    if url:
        return url
    bot = getattr(inter_or_guild, "bot", None) or getattr(inter_or_guild, "client", None)
    if bot and getattr(bot, "user", None):
        return bot.user.display_avatar.url
    user = getattr(inter_or_guild, "user", None)
    if user and getattr(user, "display_avatar", None):
        return user.display_avatar.url
    return "https://cdn.discordapp.com/embed/avatars/0.png"


def _section_with_thumb(text: str, inter_or_guild: Any, *, thumb_url: str = "") -> ui.Section:
    url = str(thumb_url or "").strip()
    if not url:
        url = _brand_thumb_url(inter_or_guild)
    if not url:
        url = "https://cdn.discordapp.com/embed/avatars/0.png"
    return ui.Section(ui.TextDisplay(text), accessory=ui.Thumbnail(url))


# =============================================================================
# Data Helpers
# =============================================================================

def _load_produtos() -> Dict[str, Any]:
    data = _load_json(_DB_PRODUTOS, {})
    return data if isinstance(data, dict) else {}


def _get_produto(produto_id: str) -> Optional[Dict[str, Any]]:
    db = _load_produtos()
    produto = db.get(produto_id)
    return produto if isinstance(produto, dict) else None


def _get_campo(produto_id: str, campo_id: str) -> Optional[Dict[str, Any]]:
    produto = _get_produto(produto_id)
    if not produto:
        return None
    campos = produto.get("campos", {})
    if not isinstance(campos, dict):
        return None
    campo = campos.get(campo_id)
    return campo if isinstance(campo, dict) else None


def _reserve_stock(produto_id: str, campo_id: str, quantidade: int) -> Tuple[Optional[List[str]], Optional[str]]:
    if quantidade <= 0:
        return [], None
    db = _load_produtos()
    produto = db.get(produto_id)
    if not isinstance(produto, dict):
        return None, "Produto nao encontrado."
    campos = produto.get("campos", {})
    if not isinstance(campos, dict):
        return None, "Produto sem itens configurados."
    campo = campos.get(campo_id)
    if not isinstance(campo, dict):
        return None, "Item nao encontrado."
    estoque = campo.get("estoque", [])
    if not isinstance(estoque, list):
        estoque = []
    if quantidade > len(estoque):
        return None, "Estoque insuficiente."

    itens: List[str] = []
    for _ in range(quantidade):
        if estoque:
            itens.append(estoque.pop(0))

    campo["estoque"] = estoque
    produto["campos"][campo_id] = campo
    db[produto_id] = produto
    _save_json(_DB_PRODUTOS, db)
    return itens, None


def _return_stock(produto_id: str, campo_id: str, itens: List[str]) -> Optional[str]:
    if not itens:
        return None
    db = _load_produtos()
    produto = db.get(produto_id)
    if not isinstance(produto, dict):
        return "Produto nao encontrado."
    campos = produto.get("campos", {})
    if not isinstance(campos, dict):
        return "Produto sem itens configurados."
    campo = campos.get(campo_id)
    if not isinstance(campo, dict):
        return "Item nao encontrado."
    estoque = campo.get("estoque", [])
    if not isinstance(estoque, list):
        estoque = []
    campo["estoque"] = list(itens) + estoque
    produto["campos"][campo_id] = campo
    db[produto_id] = produto
    _save_json(_DB_PRODUTOS, db)
    return None


def _product_label(produto_id: str, campo_id: str) -> str:
    produto = _get_produto(produto_id)
    campo = _get_campo(produto_id, campo_id) if produto_id and campo_id else None
    if not produto:
        return "Nao definido"
    if not campo:
        return f"{produto.get('nome', 'Produto')} (sem item)"
    return f"{produto.get('nome','Produto')} -> {campo.get('nome','Item')}"


# =============================================================================
# UI Helpers
# =============================================================================

def _loading_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{carregarAnimado} **{text}**", inter_or_guild),  # noqa: F403
        )
    ]


def _error_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{negativo} **{text}**", inter_or_guild),  # noqa: F403
        )
    ]


def _error_with_back(inter_or_guild: Any, text: str, back_custom_id: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{negativo} **{text}**", inter_or_guild),  # noqa: F403
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id=back_custom_id,
                )
            ),
        )
    ]


def _success_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{positivo} **{text}**", inter_or_guild),  # noqa: F403
        )
    ]


def _info_components(inter_or_guild: Any, text: str, accent: Optional[disnake.Colour] = None) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(text, inter_or_guild),
        )
    ]


def _confirm_components(
    inter_or_guild: Any,
    title: str,
    body: str,
    *,
    confirm_custom_id: str,
    cancel_custom_id: str,
    confirm_label: str = "Confirmar",
    cancel_label: str = "Voltar",
    confirm_emoji: Optional[str] = None,
    cancel_emoji: Optional[str] = None,
) -> List[ui.UIComponent]:
    confirm_button = ui.Button(
        style=disnake.ButtonStyle.danger,
        label=confirm_label,
        custom_id=confirm_custom_id,
        emoji=confirm_emoji,
    )
    cancel_button = ui.Button(
        style=disnake.ButtonStyle.secondary,
        label=cancel_label,
        custom_id=cancel_custom_id,
        emoji=cancel_emoji,
    )
    return [
        ui.Container(
            _section_with_thumb(f"**{title}**\n{body}", inter_or_guild),
            ui.Separator(),
            ui.ActionRow(confirm_button, cancel_button),
        )
    ]


def _fmt_channel(guild: Optional[disnake.Guild], channel_id: Any) -> str:
    try:
        cid = int(channel_id)
    except Exception:
        return "Nao definido"
    if not guild:
        return f"<#{cid}>"
    channel = guild.get_channel(cid)
    if channel:
        return channel.mention
    return f"<#{cid}>"


def _fmt_roles(guild: Optional[disnake.Guild], roles: Dict[str, Any]) -> str:
    if not roles:
        return "Nenhum"
    lines: List[str] = []
    for role_id, bonus in roles.items():
        try:
            rid = int(role_id)
        except Exception:
            continue
        label = f"<@&{rid}> (+{bonus})"
        if guild:
            role = guild.get_role(rid)
            if role:
                label = f"{role.mention} (+{bonus})"
        lines.append(label)
    return "\n".join(lines) if lines else "Nenhum"


def _status_label(status: str) -> str:
    return {
        "draft": "Rascunho",
        "running": "Ativo",
        "ended": "Encerrado",
        "cancelled": "Cancelado",
        "ending": "Encerrando",
    }.get(status, status)


# =============================================================================


def _giveaways_scope(cid: str) -> Optional[str]:
    if not cid:
        return None
    if cid.startswith("GWJ_") or cid.startswith("GWI_"):
        return None
    if cid in {"GerenciarPainelGiveaways", "GW_MAIN"}:
        return "giveaways.panel"
    if cid == "GW_MAIN_CREATE" or cid.startswith("GW_DRAFT_START_"):
        return "giveaways.criar"
    if cid in {"GW_MAIN_LIST", "GW_SELECT_GIVEAWAY"} or cid.startswith("GW_SELECT_GIVEAWAY"):
        return "giveaways.listar"
    if cid == "GW_MAIN_CONFIG" or cid.startswith("GW_CFG_"):
        return "giveaways.config"
    if cid == "GW_MAIN_DRAFTS" or cid == "GW_SELECT_DRAFT" or cid.startswith("GW_DRAFT_"):
        return "giveaways.rascunhos"
    if cid.startswith(("GW_END_", "GW_CANCEL_", "GW_REFRESH_", "GW_EXPORT_", "GW_REROLL_")):
        return "giveaways.acoes"
    return None

# Panels
# =============================================================================

def ObterPainelPrincipal(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    giveaways = _load_giveaways()
    drafts = _load_drafts()
    running = sum(1 for g in giveaways.values() if isinstance(g, dict) and g.get("status") == "running")
    ended = sum(1 for g in giveaways.values() if isinstance(g, dict) and g.get("status") == "ended")
    cancelled = sum(1 for g in giveaways.values() if isinstance(g, dict) and g.get("status") == "cancelled")

    header = "**Gerenciar Giveaways**\n-# Configure e gerencie seus sorteios."
    body = (
        f"- Ativos: `{running}`\n"
        f"- Encerrados: `{ended}`\n"
        f"- Cancelados: `{cancelled}`\n"
        f"- Rascunhos: `{len(drafts)}`\n"
        f"- Total: `{len(giveaways)}`"
    )

    actions = ui.ActionRow(
        ui.Button(style=disnake.ButtonStyle.success, label="Criar sorteio", emoji=mais2, custom_id="GW_MAIN_CREATE"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Listar sorteios", emoji=procurar, custom_id="GW_MAIN_LIST"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Configurar padroes", emoji=config2, custom_id="GW_MAIN_CONFIG"),  # noqa: F403
    )
    actions2 = ui.ActionRow(
        ui.Button(style=disnake.ButtonStyle.secondary, label="Rascunhos", emoji=fields, custom_id="GW_MAIN_DRAFTS"),  # noqa: F403
    )
    footer = ui.ActionRow(
        ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="PainelInicial"),  # noqa: F403
    )

    return [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(body),
            ui.Separator(),
            actions,
            actions2,
            footer,
        )
    ]


def ObterPainelConfig(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    cfg = _get_config()
    defaults = cfg.get("defaults", {})

    body = (
        f"- Titulo padrao: `{defaults.get('title', '')}`\n"
        f"- Premio padrao: `{defaults.get('prize', '')}`\n"
        f"- Duracao padrao: `{defaults.get('duration', '')}`\n"
        f"- Ganhadores padrao: `{defaults.get('winners', 1)}`\n"
        f"- Entradas por usuario: `{defaults.get('entries_per_user', 1)}` (max `{defaults.get('max_entries_per_user', 1)}`)\n"
        f"- Canal padrao: {_fmt_channel(inter.guild, defaults.get('channel_id'))}\n"
        f"- Reservar estoque: `{'Sim' if defaults.get('reserve_stock', True) else 'Nao'}`"
    )

    actions = ui.ActionRow(
        ui.Button(style=disnake.ButtonStyle.secondary, label="Editar mensagem", emoji=mensagem, custom_id="GW_CFG_MSG"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Editar limites", emoji=config3, custom_id="GW_CFG_LIMITS"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Editar template", emoji=embedE, custom_id="GW_CFG_TEMPLATE"),  # noqa: F403
    )
    actions2 = ui.ActionRow(
        ui.Button(style=disnake.ButtonStyle.secondary, label="Canal padrao", emoji=canalText, custom_id="GW_CFG_CHANNEL"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Reservar estoque", emoji=safety, custom_id="GW_CFG_RESERVE"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="GW_MAIN"),  # noqa: F403
    )

    return [
        ui.Container(
            _section_with_thumb("**Configurar padroes**", inter),
            ui.Separator(),
            ui.TextDisplay(body),
            ui.Separator(),
            actions,
            actions2,
        )
    ]


def ObterPainelLista(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    giveaways = _load_giveaways()
    options: List[disnake.SelectOption] = []
    for giveaway_id, data in giveaways.items():
        if not isinstance(data, dict):
            continue
        status = _status_label(str(data.get("status", "running")))
        title = str(data.get("title", "Sorteio"))
        end_ts = data.get("end_at")
        desc = f"Status: {status} | Fim: {_format_relative(end_ts)}"
        options.append(
            disnake.SelectOption(
                label=f"[{status}] {title}"[:100],
                description=desc[:100],
                value=giveaway_id,
            )
        )

    if not options:
        options.append(
            disnake.SelectOption(
                label="Nenhum sorteio encontrado",
                value="__none__",
                description="Crie um sorteio para comecar.",
            )
        )

    select = ui.StringSelect(
        custom_id="GW_SELECT_GIVEAWAY",
        placeholder="Selecione um sorteio",
        options=options[:25],
        min_values=1,
        max_values=1,
    )

    return [
        ui.Container(
            _section_with_thumb("**Lista de sorteios**", inter),
            ui.Separator(),
            ui.ActionRow(select),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.secondary, label="Atualizar", emoji=reload, custom_id="GW_MAIN_LIST"),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="GW_MAIN"),  # noqa: F403
            ),
        )
    ]


def ObterPainelListaRascunhos(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    drafts = _load_drafts()
    options: List[disnake.SelectOption] = []
    for draft_id, data in drafts.items():
        if not isinstance(data, dict):
            continue
        title = str(data.get("title", "Rascunho"))
        created_by = data.get("created_by")
        desc = f"ID: {draft_id}"
        if created_by:
            desc = f"Criado por: {created_by}"
        options.append(
            disnake.SelectOption(
                label=title[:100],
                description=desc[:100],
                value=draft_id,
            )
        )

    if not options:
        options.append(
            disnake.SelectOption(
                label="Nenhum rascunho encontrado",
                value="__none__",
                description="Crie um rascunho para comecar.",
            )
        )

    select = ui.StringSelect(
        custom_id="GW_SELECT_DRAFT",
        placeholder="Selecione um rascunho",
        options=options[:25],
        min_values=1,
        max_values=1,
    )

    return [
        ui.Container(
            _section_with_thumb("**Lista de rascunhos**", inter),
            ui.Separator(),
            ui.ActionRow(select),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.secondary, label="Atualizar", emoji=reload, custom_id="GW_MAIN_DRAFTS"),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="GW_MAIN"),  # noqa: F403
            ),
        )
    ]


def ObterPainelDetalhe(inter: disnake.MessageInteraction, giveaway_id: str) -> List[ui.UIComponent]:
    giveaways = _load_giveaways()
    giveaway = giveaways.get(giveaway_id)
    if not isinstance(giveaway, dict):
        return _error_components(inter, "Sorteio nao encontrado.")

    status = str(giveaway.get("status", "running"))
    participants = giveaway.get("participants", {})
    if not isinstance(participants, dict):
        participants = {}
    total_entries = sum(int(p.get("entries", 0)) for p in participants.values() if isinstance(p, dict))

    product_label = "Nao definido"
    reserve = giveaway.get("reserve", {}) if isinstance(giveaway.get("reserve", {}), dict) else {}
    if reserve.get("product_id") and reserve.get("campo_id"):
        product_label = _product_label(reserve.get("product_id"), reserve.get("campo_id"))

    body = (
        f"- Status: `{_status_label(status)}`\n"
        f"- Titulo: `{giveaway.get('title','')}`\n"
        f"- Premio: `{giveaway.get('prize','')}`\n"
        f"- Canal: {_fmt_channel(inter.guild, giveaway.get('channel_id'))}\n"
        f"- Ganhadores: `{giveaway.get('winners', 1)}`\n"
        f"- Participantes: `{len(participants)}` | Entradas: `{total_entries}`\n"
        f"- Finaliza em: {_format_relative(giveaway.get('end_at'))}\n"
        f"- Produto: {product_label}"
    )

    winners = giveaway.get("winners_list", [])
    if isinstance(winners, list) and winners:
        winners_text = ", ".join(f"<@{w}>" for w in winners[:20])
    else:
        winners_text = "Nao definido"

    if status == "ended":
        body += f"\n- Vencedores: {winners_text}"

    actions: List[ui.ActionRow] = []
    if status == "running":
        actions.append(
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.danger, label="Encerrar agora", emoji=clock, custom_id=f"GW_END_{giveaway_id}"),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.danger, label="Cancelar", emoji=apagar, custom_id=f"GW_CANCEL_{giveaway_id}"),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.secondary, label="Atualizar mensagem", emoji=reload, custom_id=f"GW_REFRESH_{giveaway_id}"),  # noqa: F403
            )
        )
        actions.append(
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.secondary, label="Exportar participantes", emoji=diretorio, custom_id=f"GW_EXPORT_{giveaway_id}"),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="GW_MAIN_LIST"),  # noqa: F403
            )
        )
    elif status == "ended":
        actions.append(
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.secondary, label="Reroll", emoji=reload, custom_id=f"GW_REROLL_{giveaway_id}"),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.secondary, label="Exportar participantes", emoji=diretorio, custom_id=f"GW_EXPORT_{giveaway_id}"),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="GW_MAIN_LIST"),  # noqa: F403
            )
        )
    else:
        actions.append(
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.secondary, label="Exportar participantes", emoji=diretorio, custom_id=f"GW_EXPORT_{giveaway_id}"),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="GW_MAIN_LIST"),  # noqa: F403
            )
        )

    container_children: List[ui.UIComponent] = [
        _section_with_thumb("**Detalhes do sorteio**", inter),
        ui.Separator(),
        ui.TextDisplay(body),
    ]
    for row in actions:
        container_children.append(ui.Separator())
        container_children.append(row)

    return [ui.Container(*container_children)]


# -----------------------------------------------------------------------------
# Draft Panels
# -----------------------------------------------------------------------------

def ObterPainelRascunho(inter: disnake.MessageInteraction, draft_id: str) -> List[ui.UIComponent]:
    drafts = _load_drafts()
    draft = drafts.get(draft_id)
    if not isinstance(draft, dict):
        return _error_components(inter, "Rascunho nao encontrado.")

    entries_per_user = _safe_int(draft.get("entries_per_user", 1), 1, 1)
    max_entries = _safe_int(draft.get("max_entries_per_user", entries_per_user), entries_per_user, entries_per_user)
    duration = str(draft.get("duration", "1h"))
    rules = str(draft.get("rules", "") or "").strip()
    rules_state = "Sim" if rules else "Nao"
    bonus_roles = draft.get("bonus_roles", {})
    if not isinstance(bonus_roles, dict):
        bonus_roles = {}

    product_label = "Nao definido"
    if draft.get("product_id") and draft.get("campo_id"):
        product_label = _product_label(str(draft.get("product_id")), str(draft.get("campo_id")))
    elif draft.get("product_id"):
        product_label = _product_label(str(draft.get("product_id")), "")

    body = (
        f"- Titulo: `{draft.get('title','')}`\n"
        f"- Premio: `{draft.get('prize','')}`\n"
        f"- Canal: {_fmt_channel(inter.guild, draft.get('channel_id'))}\n"
        f"- Duracao: `{duration}`\n"
        f"- Ganhadores: `{draft.get('winners', 1)}`\n"
        f"- Entradas por usuario: `{entries_per_user}` (max `{max_entries}`)\n"
        f"- Regras: `{rules_state}`\n"
        f"- Bonus cargos: {_fmt_roles(inter.guild, bonus_roles)}\n"
        f"- Produto: {product_label}\n"
        f"- Reservar estoque: `{'Sim' if draft.get('reserve_stock', True) else 'Nao'}`"
    )

    actions1 = ui.ActionRow(
        ui.Button(style=disnake.ButtonStyle.secondary, label="Editar mensagem", emoji=mensagem, custom_id=f"GW_DRAFT_MSG_{draft_id}"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Editar regras", emoji=embedE, custom_id=f"GW_DRAFT_RULES_{draft_id}"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Editar limites", emoji=config3, custom_id=f"GW_DRAFT_LIMITS_{draft_id}"),  # noqa: F403
    )
    actions2 = ui.ActionRow(
        ui.Button(style=disnake.ButtonStyle.secondary, label="Editar template", emoji=preview, custom_id=f"GW_DRAFT_TEMPLATE_{draft_id}"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Selecionar canal", emoji=canalText, custom_id=f"GW_DRAFT_CHAN_{draft_id}"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Selecionar produto", emoji=caixa, custom_id=f"GW_DRAFT_PROD_{draft_id}"),  # noqa: F403
    )
    actions3 = ui.ActionRow(
        ui.Button(style=disnake.ButtonStyle.secondary, label="Selecionar item", emoji=fields, custom_id=f"GW_DRAFT_CAMPO_{draft_id}"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Bonus cargos", emoji=cargo, custom_id=f"GW_DRAFT_BONUS_{draft_id}"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Reservar estoque", emoji=safety, custom_id=f"GW_DRAFT_RESERVE_{draft_id}"),  # noqa: F403
    )
    actions4 = ui.ActionRow(
        ui.Button(style=disnake.ButtonStyle.success, label="Iniciar sorteio", emoji=arrow, custom_id=f"GW_DRAFT_START_{draft_id}"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.danger, label="Excluir rascunho", emoji=apagar, custom_id=f"GW_DRAFT_DELETE_{draft_id}"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="GW_MAIN"),  # noqa: F403
    )

    return [
        ui.Container(
            _section_with_thumb("**Rascunho do sorteio**", inter),
            ui.Separator(),
            ui.TextDisplay(body),
            ui.Separator(),
            actions1,
            actions2,
            actions3,
            actions4,
        )
    ]


def ObterPainelSelecionarCanalDraft(inter: disnake.MessageInteraction, draft_id: str) -> List[ui.UIComponent]:
    select = ui.ChannelSelect(
        placeholder="Selecione o canal do sorteio",
        custom_id=f"GW_DRAFT_CHAN_SELECT_{draft_id}",
        channel_types=[disnake.ChannelType.text],
        min_values=1,
        max_values=1,
    )
    return [
        ui.Container(
            _section_with_thumb("**Selecionar canal**", inter),
            ui.Separator(),
            ui.ActionRow(select),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id=f"GW_DRAFT_BACK_{draft_id}")  # noqa: F403
            ),
        )
    ]


def ObterPainelSelecionarProdutoDraft(inter: disnake.MessageInteraction, draft_id: str) -> List[ui.UIComponent]:
    produtos = _load_produtos()
    options: List[disnake.SelectOption] = []
    if produtos:
        options.append(
            disnake.SelectOption(label="Limpar produto", value="__none__", description="Remover integracao com produto.")
        )
        for produto_id, data in produtos.items():
            if not isinstance(data, dict):
                continue
            nome = str(data.get("nome", "Produto"))
            options.append(disnake.SelectOption(label=nome[:100], value=produto_id))
    else:
        options.append(
            disnake.SelectOption(label="Nenhum produto encontrado", value="__none__", description="Cadastre produtos primeiro.")
        )
    select = ui.StringSelect(
        custom_id=f"GW_DRAFT_PROD_SELECT_{draft_id}",
        placeholder="Selecione um produto",
        options=options[:25],
        min_values=1,
        max_values=1,
    )
    return [
        ui.Container(
            _section_with_thumb("**Selecionar produto**", inter),
            ui.Separator(),
            ui.ActionRow(select),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id=f"GW_DRAFT_BACK_{draft_id}")  # noqa: F403
            ),
        )
    ]


def ObterPainelSelecionarCampoDraft(inter: disnake.MessageInteraction, draft_id: str) -> List[ui.UIComponent]:
    drafts = _load_drafts()
    draft = drafts.get(draft_id)
    if not isinstance(draft, dict):
        return _error_with_back(inter, "Rascunho nao encontrado.", "GW_MAIN")
    produto_id = str(draft.get("product_id") or "")
    if not produto_id:
        return _error_with_back(inter, "Defina um produto antes.", f"GW_DRAFT_BACK_{draft_id}")
    produto = _get_produto(produto_id)
    if not produto:
        return _error_with_back(inter, "Produto nao encontrado.", f"GW_DRAFT_BACK_{draft_id}")
    campos = produto.get("campos", {})
    if not isinstance(campos, dict) or not campos:
        return _error_with_back(inter, "Produto sem itens cadastrados.", f"GW_DRAFT_BACK_{draft_id}")

    options: List[disnake.SelectOption] = []
    for campo_id, campo_data in campos.items():
        if not isinstance(campo_data, dict):
            continue
        nome = str(campo_data.get("nome", "Item"))
        options.append(disnake.SelectOption(label=nome[:100], value=campo_id))
    if not options:
        options.append(disnake.SelectOption(label="Nenhum item encontrado", value="__none__"))

    select = ui.StringSelect(
        custom_id=f"GW_DRAFT_CAMPO_SELECT_{draft_id}",
        placeholder="Selecione um item",
        options=options[:25],
        min_values=1,
        max_values=1,
    )
    return [
        ui.Container(
            _section_with_thumb("**Selecionar item**", inter),
            ui.Separator(),
            ui.ActionRow(select),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id=f"GW_DRAFT_BACK_{draft_id}")  # noqa: F403
            ),
        )
    ]


def ObterPainelBonusRolesDraft(inter: disnake.MessageInteraction, draft_id: str) -> List[ui.UIComponent]:
    select = ui.RoleSelect(
        placeholder="Selecione um cargo para bonus",
        custom_id=f"GW_DRAFT_BONUS_ROLE_{draft_id}",
        min_values=1,
        max_values=1,
    )
    return [
        ui.Container(
            _section_with_thumb("**Bonus de cargos**", inter),
            ui.Separator(),
            ui.TextDisplay("- Selecione um cargo para definir bonus de entradas."),
            ui.Separator(),
            ui.ActionRow(select),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.secondary, label="Limpar bonus", emoji=apagar, custom_id=f"GW_DRAFT_BONUS_CLEAR_{draft_id}"),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id=f"GW_DRAFT_BACK_{draft_id}"),  # noqa: F403
            ),
        )
    ]


def ObterPainelSelecionarCanalConfig(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    select = ui.ChannelSelect(
        placeholder="Selecione o canal padrao",
        custom_id="GW_CFG_CHAN_SELECT",
        channel_types=[disnake.ChannelType.text],
        min_values=1,
        max_values=1,
    )
    return [
        ui.Container(
            _section_with_thumb("**Canal padrao**", inter),
            ui.Separator(),
            ui.ActionRow(select),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="GW_MAIN_CONFIG")  # noqa: F403
            ),
        )
    ]


# -----------------------------------------------------------------------------
# Public Giveaway Message
# -----------------------------------------------------------------------------

def _build_public_components(giveaway_id: str, giveaway: Dict[str, Any], inter_or_guild: Any) -> List[ui.UIComponent]:
    status = str(giveaway.get("status", "running"))
    participants = giveaway.get("participants", {})
    if not isinstance(participants, dict):
        participants = {}

    rules = _normalize_text(giveaway.get("rules", "")).strip()
    rules_block = f"\n**Regras**\n{rules}" if rules else ""
    end_ts = giveaway.get("end_at")

    data = {
        "title": _normalize_text(giveaway.get("title", "")),
        "description": _normalize_text(giveaway.get("description", "")),
        "prize": _normalize_text(giveaway.get("prize", "")),
        "winners": giveaway.get("winners", 1),
        "entries": giveaway.get("entries_per_user", 1),
        "ends_at": _format_relative(end_ts),
        "host": f"<@{giveaway.get('host_id')}>" if giveaway.get("host_id") else "",
        "rules_block": rules_block,
        "participants": len(participants),
    }
    template = str(giveaway.get("message_template", "") or "")
    body = _render_template(template, data).strip()
    if not body:
        body = f"**{giveaway.get('title','Giveaway')}**"

    children: List[ui.UIComponent] = [
        _section_with_thumb(body, inter_or_guild),
        ui.Separator(),
        ui.TextDisplay(f"- Participantes: `{len(participants)}`"),
    ]

    if status == "ended":
        winners = giveaway.get("winners_list", [])
        winners_text = ", ".join(f"<@{w}>" for w in winners[:20]) if winners else "Nenhum"
        children.append(ui.Separator())
        children.append(ui.TextDisplay(f"**Resultado**\nVencedores: {winners_text}"))
    elif status == "cancelled":
        children.append(ui.Separator())
        children.append(ui.TextDisplay("**Sorteio cancelado**"))

    join_button = ui.Button(
        style=disnake.ButtonStyle.success,
        label="Participar",
        custom_id=f"GWJ_{giveaway_id}",
        disabled=status != "running",
    )
    info_button = ui.Button(
        style=disnake.ButtonStyle.secondary,
        label="Info",
        custom_id=f"GWI_{giveaway_id}",
    )
    children.append(ui.Separator())
    children.append(ui.ActionRow(join_button, info_button))

    return [ui.Container(*children)]


# =============================================================================
# Modals
# =============================================================================

class DraftMessageModal(disnake.ui.Modal):
    def __init__(self, draft_id: str):
        self.draft_id = draft_id
        draft = _load_drafts().get(draft_id, {})
        title = str(draft.get("title", "Giveaway"))
        desc = _normalize_text(draft.get("description", ""))
        prize = str(draft.get("prize", "Premio"))
        components = [
            disnake.ui.TextInput(
                label="Titulo",
                custom_id="title",
                value=title,
                style=disnake.TextInputStyle.short,
                max_length=80,
            ),
            disnake.ui.TextInput(
                label="Descricao",
                custom_id="description",
                value=desc,
                style=disnake.TextInputStyle.paragraph,
                required=False,
                max_length=800,
            ),
            disnake.ui.TextInput(
                label="Premio",
                custom_id="prize",
                value=prize,
                style=disnake.TextInputStyle.short,
                max_length=120,
            ),
        ]
        super().__init__(title="Editar mensagem do sorteio", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(inter=inter, source="panel.giveaways", extra={"modal": "DraftMessageModal"}):
            drafts = _load_drafts()
            draft = drafts.get(self.draft_id)
            if not isinstance(draft, dict):
                return await inter.response.send_message(f"{negativo} Rascunho nao encontrado.", ephemeral=True)  # noqa: F403
    
            title = (inter.text_values.get("title") or "").strip()
            prize = (inter.text_values.get("prize") or "").strip()
            draft["title"] = title or "Giveaway"
            draft["description"] = (inter.text_values.get("description") or "").strip()
            draft["prize"] = prize or "Premio"
            drafts[self.draft_id] = draft
            _save_drafts(drafts)
    
            await inter.response.edit_message(components=ObterPainelRascunho(inter, self.draft_id))
    
    
class DraftRulesModal(disnake.ui.Modal):
    def __init__(self, draft_id: str):
        self.draft_id = draft_id
        draft = _load_drafts().get(draft_id, {})
        rules = _normalize_text(draft.get("rules", ""))
        components = [
            disnake.ui.TextInput(
                label="Regras",
                custom_id="rules",
                value=rules,
                style=disnake.TextInputStyle.paragraph,
                required=False,
                max_length=1000,
            )
        ]
        super().__init__(title="Editar regras do sorteio", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(inter=inter, source="panel.giveaways", extra={"modal": "DraftRulesModal"}):
            drafts = _load_drafts()
            draft = drafts.get(self.draft_id)
            if not isinstance(draft, dict):
                return await inter.response.send_message(f"{negativo} Rascunho nao encontrado.", ephemeral=True)  # noqa: F403
            draft["rules"] = (inter.text_values.get("rules") or "").strip()
            drafts[self.draft_id] = draft
            _save_drafts(drafts)
            await inter.response.edit_message(components=ObterPainelRascunho(inter, self.draft_id))
    
    
class DraftLimitsModal(disnake.ui.Modal):
    def __init__(self, draft_id: str):
        self.draft_id = draft_id
        draft = _load_drafts().get(draft_id, {})
        components = [
            disnake.ui.TextInput(
                label="Duracao (ex: 1h, 30m)",
                custom_id="duration",
                value=str(draft.get("duration", "1h")),
                style=disnake.TextInputStyle.short,
            ),
            disnake.ui.TextInput(
                label="Ganhadores",
                custom_id="winners",
                value=str(draft.get("winners", 1)),
                style=disnake.TextInputStyle.short,
            ),
            disnake.ui.TextInput(
                label="Entradas por usuario",
                custom_id="entries_per_user",
                value=str(draft.get("entries_per_user", 1)),
                style=disnake.TextInputStyle.short,
            ),
            disnake.ui.TextInput(
                label="Max entradas por usuario",
                custom_id="max_entries",
                value=str(draft.get("max_entries_per_user", draft.get("entries_per_user", 1))),
                style=disnake.TextInputStyle.short,
            ),
        ]
        super().__init__(title="Editar limites", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(inter=inter, source="panel.giveaways", extra={"modal": "DraftLimitsModal"}):
            drafts = _load_drafts()
            draft = drafts.get(self.draft_id)
            if not isinstance(draft, dict):
                return await inter.response.send_message(f"{negativo} Rascunho nao encontrado.", ephemeral=True)  # noqa: F403
    
            duration = (inter.text_values.get("duration") or "").strip()
            winners = _safe_int(inter.text_values.get("winners"), draft.get("winners", 1), 1)
            entries = _safe_int(inter.text_values.get("entries_per_user"), draft.get("entries_per_user", 1), 1)
            max_entries = _safe_int(inter.text_values.get("max_entries"), draft.get("max_entries_per_user", entries), entries)
    
            draft["duration"] = duration or "1h"
            draft["winners"] = winners
            draft["entries_per_user"] = entries
            draft["max_entries_per_user"] = max_entries
            drafts[self.draft_id] = draft
            _save_drafts(drafts)
    
            await inter.response.edit_message(components=ObterPainelRascunho(inter, self.draft_id))
    
    
class DraftTemplateModal(disnake.ui.Modal):
    def __init__(self, draft_id: str):
        self.draft_id = draft_id
        draft = _load_drafts().get(draft_id, {})
        template = _normalize_text(draft.get("message_template", ""))
        components = [
            disnake.ui.TextInput(
                label="Template",
                custom_id="template",
                value=template,
                placeholder="Use {title} {description} {prize} {winners} {entries} {ends_at} {rules_block} {host}",
                style=disnake.TextInputStyle.paragraph,
                max_length=1500,
            )
        ]
        super().__init__(title="Editar template do sorteio", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(inter=inter, source="panel.giveaways", extra={"modal": "DraftTemplateModal"}):
            drafts = _load_drafts()
            draft = drafts.get(self.draft_id)
            if not isinstance(draft, dict):
                return await inter.response.send_message(f"{negativo} Rascunho nao encontrado.", ephemeral=True)  # noqa: F403
            template = (inter.text_values.get("template") or "").strip()
            draft["message_template"] = template
            drafts[self.draft_id] = draft
            _save_drafts(drafts)
            await inter.response.edit_message(components=ObterPainelRascunho(inter, self.draft_id))
    
    
class BonusRoleModal(disnake.ui.Modal):
    def __init__(self, draft_id: str, role_id: str):
        self.draft_id = draft_id
        self.role_id = role_id
        drafts = _load_drafts()
        draft = drafts.get(draft_id, {})
        bonus_roles = draft.get("bonus_roles", {}) if isinstance(draft, dict) else {}
        current = bonus_roles.get(role_id, 1) if isinstance(bonus_roles, dict) else 1
        components = [
            disnake.ui.TextInput(
                label="Bonus de entradas",
                custom_id="bonus",
                value=str(current),
                style=disnake.TextInputStyle.short,
            )
        ]
        super().__init__(title="Bonus por cargo", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(inter=inter, source="panel.giveaways", extra={"modal": "BonusRoleModal"}):
            drafts = _load_drafts()
            draft = drafts.get(self.draft_id)
            if not isinstance(draft, dict):
                return await inter.response.send_message(f"{negativo} Rascunho nao encontrado.", ephemeral=True)  # noqa: F403
            bonus = _safe_int(inter.text_values.get("bonus"), 1, 1)
            bonus_roles = draft.get("bonus_roles", {})
            if not isinstance(bonus_roles, dict):
                bonus_roles = {}
            bonus_roles[str(self.role_id)] = bonus
            draft["bonus_roles"] = bonus_roles
            drafts[self.draft_id] = draft
            _save_drafts(drafts)
            await inter.response.edit_message(components=ObterPainelRascunho(inter, self.draft_id))
    
    
class ConfigMessageModal(disnake.ui.Modal):
    def __init__(self):
        defaults = _get_config().get("defaults", {})
        components = [
            disnake.ui.TextInput(
                label="Titulo padrao",
                custom_id="title",
                value=str(defaults.get("title", "")),
                style=disnake.TextInputStyle.short,
                max_length=80,
            ),
            disnake.ui.TextInput(
                label="Descricao padrao",
                custom_id="description",
                value=str(defaults.get("description", "")),
                style=disnake.TextInputStyle.paragraph,
                required=False,
                max_length=800,
            ),
            disnake.ui.TextInput(
                label="Premio padrao",
                custom_id="prize",
                value=str(defaults.get("prize", "")),
                style=disnake.TextInputStyle.short,
                max_length=120,
            ),
        ]
        super().__init__(title="Mensagem padrao", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(inter=inter, source="panel.giveaways", extra={"modal": "ConfigMessageModal"}):
            cfg = _get_config()
            defaults = cfg.get("defaults", {})
            defaults["title"] = (inter.text_values.get("title") or "").strip() or "Giveaway"
            defaults["description"] = (inter.text_values.get("description") or "").strip()
            defaults["prize"] = (inter.text_values.get("prize") or "").strip() or "Premio"
            cfg["defaults"] = defaults
            _save_config(cfg)
            await inter.response.edit_message(components=ObterPainelConfig(inter))
    
    
class ConfigLimitsModal(disnake.ui.Modal):
    def __init__(self):
        defaults = _get_config().get("defaults", {})
        components = [
            disnake.ui.TextInput(
                label="Duracao padrao (ex: 1h, 30m)",
                custom_id="duration",
                value=str(defaults.get("duration", "1h")),
                style=disnake.TextInputStyle.short,
            ),
            disnake.ui.TextInput(
                label="Ganhadores padrao",
                custom_id="winners",
                value=str(defaults.get("winners", 1)),
                style=disnake.TextInputStyle.short,
            ),
            disnake.ui.TextInput(
                label="Entradas por usuario",
                custom_id="entries_per_user",
                value=str(defaults.get("entries_per_user", 1)),
                style=disnake.TextInputStyle.short,
            ),
            disnake.ui.TextInput(
                label="Max entradas por usuario",
                custom_id="max_entries",
                value=str(defaults.get("max_entries_per_user", defaults.get("entries_per_user", 1))),
                style=disnake.TextInputStyle.short,
            ),
        ]
        super().__init__(title="Limites padroes", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(inter=inter, source="panel.giveaways", extra={"modal": "ConfigLimitsModal"}):
            cfg = _get_config()
            defaults = cfg.get("defaults", {})
            defaults["duration"] = (inter.text_values.get("duration") or "").strip() or "1h"
            defaults["winners"] = _safe_int(inter.text_values.get("winners"), defaults.get("winners", 1), 1)
            entries = _safe_int(inter.text_values.get("entries_per_user"), defaults.get("entries_per_user", 1), 1)
            defaults["entries_per_user"] = entries
            defaults["max_entries_per_user"] = _safe_int(inter.text_values.get("max_entries"), defaults.get("max_entries_per_user", entries), entries)
            cfg["defaults"] = defaults
            _save_config(cfg)
            await inter.response.edit_message(components=ObterPainelConfig(inter))
    
    
class ConfigTemplateModal(disnake.ui.Modal):
    def __init__(self):
        defaults = _get_config().get("defaults", {})
        template = _normalize_text(defaults.get("message_template", ""))
        components = [
            disnake.ui.TextInput(
                label="Template padrao",
                custom_id="template",
                value=template,
                placeholder="Use {title} {description} {prize} {winners} {entries} {ends_at} {rules_block} {host}",
                style=disnake.TextInputStyle.paragraph,
                max_length=1500,
            )
        ]
        super().__init__(title="Template padrao", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(inter=inter, source="panel.giveaways", extra={"modal": "ConfigTemplateModal"}):
            cfg = _get_config()
            defaults = cfg.get("defaults", {})
            template = (inter.text_values.get("template") or "").strip()
            defaults["message_template"] = template
            cfg["defaults"] = defaults
            _save_config(cfg)
            await inter.response.edit_message(components=ObterPainelConfig(inter))
    
    
# =============================================================================
# Cog / Giveaways Logic
# =============================================================================

def _entries_total(participants: Dict[str, Any]) -> int:
    total = 0
    for data in participants.values():
        if isinstance(data, dict):
            total += _safe_int(data.get("entries", 0), 0, 0)
    return total


def _choose_winners(participants: Dict[str, Any], winners_count: int) -> List[str]:
    pool: List[str] = []
    for user_id, data in participants.items():
        entries = _safe_int(data.get("entries", 0), 0, 0) if isinstance(data, dict) else 0
        if entries > 0:
            pool.extend([str(user_id)] * entries)

    winners: List[str] = []
    used: set[str] = set()
    while pool and len(winners) < winners_count:
        pick = random.choice(pool)
        if pick in used:
            pool = [x for x in pool if x != pick]
            continue
        winners.append(pick)
        used.add(pick)
        pool = [x for x in pool if x != pick]
    return winners


def _compute_entries(member: disnake.Member, giveaway: Dict[str, Any]) -> int:
    base = _safe_int(giveaway.get("entries_per_user", 1), 1, 1)
    max_entries = _safe_int(giveaway.get("max_entries_per_user", base), base, base)
    bonus_roles = giveaway.get("bonus_roles", {})
    bonus_total = 0
    if isinstance(bonus_roles, dict):
        for role_id, bonus in bonus_roles.items():
            try:
                rid = int(role_id)
            except Exception:
                continue
            if member.get_role(rid):
                bonus_total += _safe_int(bonus, 0, 0)
    total = base + bonus_total
    if max_entries > 0:
        total = min(total, max_entries)
    return max(total, 1)


class GiveawaysCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._lock = asyncio.Lock()
        self.check_giveaways.start()

    def cog_unload(self) -> None:
        self.check_giveaways.cancel()

    async def _get_channel(self, channel_id: Any) -> Optional[disnake.abc.Messageable]:
        try:
            cid = int(channel_id)
        except Exception:
            return None
        channel = self.bot.get_channel(cid)
        if channel:
            return channel
        try:
            return await self.bot.fetch_channel(cid)
        except Exception:
            return None

    async def _update_public_message(self, giveaway_id: str, giveaway: Dict[str, Any]) -> None:
        channel = await self._get_channel(giveaway.get("channel_id"))
        if not channel:
            return
        message_id = giveaway.get("message_id")
        if not message_id:
            return
        try:
            message = await channel.fetch_message(int(message_id))
        except Exception:
            return
        try:
            await message.edit(components=_build_public_components(giveaway_id, giveaway, channel.guild or channel))
        except Exception:
            return

    async def _send_public_message(self, giveaway_id: str, giveaway: Dict[str, Any]) -> Optional[disnake.Message]:
        channel = await self._get_channel(giveaway.get("channel_id"))
        if not channel:
            return None
        try:
            return await channel.send(components=_build_public_components(giveaway_id, giveaway, channel.guild or channel))
        except Exception:
            return None

    async def _dm_winner(self, guild: disnake.Guild, user_id: str, giveaway: Dict[str, Any], items: List[str]) -> bool:
        try:
            uid = int(user_id)
        except Exception:
            return False
        member = guild.get_member(uid) if guild else None
        user = member or self.bot.get_user(uid)
        if not user:
            try:
                user = await self.bot.fetch_user(uid)
            except Exception:
                return False

        content = f"Voce venceu o sorteio **{giveaway.get('title','Giveaway')}**."
        if giveaway.get("prize"):
            content += f" Premio: {giveaway.get('prize')}"

        if items:
            payload = "\n".join(items).encode("utf-8")
            fp = io.BytesIO(payload)
            file = disnake.File(fp=fp, filename="premio.txt")
        else:
            file = None
        try:
            await user.send(content=content, file=file)
            return True
        except Exception:
            return False

    def _participants_text(self, giveaway_id: str, giveaway: Dict[str, Any], guild: Optional[disnake.Guild]) -> str:
        participants = giveaway.get("participants", {})
        if not isinstance(participants, dict):
            participants = {}

        lines = [
            f"Giveaway: {giveaway.get('title','')}",
            f"ID: {giveaway_id}",
            f"Status: {giveaway.get('status','')}",
            f"Gerado em: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}",
            "",
            "user_id\tentries\tjoined_at",
        ]

        for user_id, pdata in participants.items():
            if not isinstance(pdata, dict):
                continue
            entries = _safe_int(pdata.get("entries", 0), 0, 0)
            joined_at = pdata.get("joined_at")
            joined = datetime.fromtimestamp(joined_at).strftime("%Y-%m-%d %H:%M:%S") if joined_at else "-"
            display = str(user_id)
            if guild:
                try:
                    member = guild.get_member(int(user_id))
                    if member:
                        display = f"{member.name} ({user_id})"
                except Exception:
                    pass
            lines.append(f"{display}\t{entries}\t{joined}")

        return "\n".join(lines)

    async def _flash_error(self, inter: disnake.MessageInteraction, text: str, back_components) -> None:
        if inter.response.is_done():
            await inter.edit_original_message(content="", embed=None, components=_error_components(inter, text))
        else:
            await inter.response.edit_message(content="", embed=None, components=_error_components(inter, text))
        await asyncio.sleep(2)
        try:
            components = back_components() if callable(back_components) else back_components
            await inter.edit_original_message(content="", embed=None, components=components)
        except Exception:
            pass

    async def _flash_success(self, inter: disnake.MessageInteraction, text: str, back_components) -> None:
        if inter.response.is_done():
            await inter.edit_original_message(content="", embed=None, components=_success_components(inter, text))
        else:
            await inter.response.edit_message(content="", embed=None, components=_success_components(inter, text))
        await asyncio.sleep(2)
        try:
            components = back_components() if callable(back_components) else back_components
            await inter.edit_original_message(content="", embed=None, components=components)
        except Exception:
            pass

    async def _finalize_giveaway(self, giveaway_id: str, *, reason: str = "timer") -> None:
        async with self._lock:
            giveaways = _load_giveaways()
            giveaway = giveaways.get(giveaway_id)
            if not isinstance(giveaway, dict):
                return
            if giveaway.get("status") != "running":
                return
            giveaway["status"] = "ending"
            giveaways[giveaway_id] = giveaway
            _save_giveaways(giveaways)

        participants = giveaway.get("participants", {})
        if not isinstance(participants, dict):
            participants = {}
        desired = _safe_int(giveaway.get("winners", 1), 1, 1)
        desired = min(desired, len(participants))
        winners = _choose_winners(participants, desired)

        reserve = giveaway.get("reserve", {}) if isinstance(giveaway.get("reserve", {}), dict) else {}
        items = reserve.get("items", [])
        if not isinstance(items, list):
            items = []
        unclaimed: List[str] = []
        deliveries: List[Dict[str, Any]] = []

        channel = await self._get_channel(giveaway.get("channel_id"))
        guild = channel.guild if channel and hasattr(channel, "guild") else None

        if guild and items and winners:
            for winner in winners:
                if not items:
                    break
                item = items.pop(0)
                sent = await self._dm_winner(guild, winner, giveaway, [item])
                deliveries.append({"user_id": winner, "items": [item], "sent": sent})
                if not sent:
                    unclaimed.append(item)

        if reserve.get("product_id") and reserve.get("campo_id") and items:
            _return_stock(str(reserve.get("product_id")), str(reserve.get("campo_id")), items)

        reserve["items"] = []
        reserve["deliveries"] = deliveries
        if unclaimed:
            reserve["unclaimed"] = unclaimed
        giveaway["reserve"] = reserve
        giveaway["winners_list"] = winners
        giveaway["ended_at"] = _now_ts()
        giveaway["ended_reason"] = reason
        giveaway["status"] = "ended"

        async with self._lock:
            giveaways = _load_giveaways()
            giveaways[giveaway_id] = giveaway
            _save_giveaways(giveaways)

        await self._update_public_message(giveaway_id, giveaway)

        if channel:
            if winners:
                mentions = ", ".join(f"<@{w}>" for w in winners)
                content = f"{positivo} Sorteio encerrado! Vencedores: {mentions}"  # noqa: F403
            else:
                content = f"{negativo} Sorteio encerrado sem participantes."  # noqa: F403
            try:
                await channel.send(content=content)
            except Exception:
                pass

    async def _cancel_giveaway(self, giveaway_id: str) -> bool:
        giveaways = _load_giveaways()
        giveaway = giveaways.get(giveaway_id)
        if not isinstance(giveaway, dict):
            return False
        if giveaway.get("status") != "running":
            return False

        reserve = giveaway.get("reserve", {}) if isinstance(giveaway.get("reserve", {}), dict) else {}
        items: List[str] = []
        if isinstance(reserve.get("items"), list):
            items.extend(reserve.get("items"))
        if isinstance(reserve.get("unclaimed"), list):
            items.extend(reserve.get("unclaimed"))
        if reserve.get("product_id") and reserve.get("campo_id") and items:
            _return_stock(str(reserve.get("product_id")), str(reserve.get("campo_id")), items)
        reserve["items"] = []
        reserve["unclaimed"] = []
        giveaway["reserve"] = reserve

        giveaway["status"] = "cancelled"
        giveaway["cancelled_at"] = _now_ts()
        giveaways[giveaway_id] = giveaway
        _save_giveaways(giveaways)

        await self._update_public_message(giveaway_id, giveaway)
        channel = await self._get_channel(giveaway.get("channel_id"))
        if channel:
            try:
                await channel.send(content=f"{negativo} Sorteio cancelado.")  # noqa: F403
            except Exception:
                pass
        return True

    async def _reroll_giveaway(self, giveaway_id: str) -> Tuple[bool, str]:
        giveaways = _load_giveaways()
        giveaway = giveaways.get(giveaway_id)
        if not isinstance(giveaway, dict):
            return False, "Sorteio nao encontrado."
        if giveaway.get("status") != "ended":
            return False, "Sorteio ainda ativo."

        participants = giveaway.get("participants", {})
        if not isinstance(participants, dict):
            participants = {}
        if not participants:
            return False, "Sem participantes."

        blocked = set(str(x) for x in giveaway.get("winners_list", []) if x)
        rerolls = giveaway.get("rerolls", [])
        if isinstance(rerolls, list):
            for item in rerolls:
                if isinstance(item, dict):
                    for w in item.get("winners", []):
                        blocked.add(str(w))

        eligible = {uid: pdata for uid, pdata in participants.items() if str(uid) not in blocked}
        if not eligible:
            return False, "Nao ha participantes elegiveis."

        desired = _safe_int(giveaway.get("winners", 1), 1, 1)
        desired = min(desired, len(eligible))
        winners = _choose_winners(eligible, desired)
        if not winners:
            return False, "Nao foi possivel selecionar vencedores."

        giveaway.setdefault("rerolls", []).append({"at": _now_ts(), "winners": winners})

        reserve = giveaway.get("reserve", {}) if isinstance(giveaway.get("reserve", {}), dict) else {}
        unclaimed = reserve.get("unclaimed", [])
        if not isinstance(unclaimed, list):
            unclaimed = []
        remaining: List[str] = []

        channel = await self._get_channel(giveaway.get("channel_id"))
        guild = channel.guild if channel and hasattr(channel, "guild") else None
        if guild and unclaimed:
            for winner in winners:
                if not unclaimed:
                    break
                item = unclaimed.pop(0)
                sent = await self._dm_winner(guild, winner, giveaway, [item])
                if not sent:
                    remaining.append(item)
        remaining.extend(unclaimed)
        reserve["unclaimed"] = remaining
        giveaway["reserve"] = reserve

        giveaways[giveaway_id] = giveaway
        _save_giveaways(giveaways)

        if channel:
            mentions = ", ".join(f"<@{w}>" for w in winners)
            try:
                await channel.send(content=f"{positivo} Reroll realizado! Novos vencedores: {mentions}")  # noqa: F403
            except Exception:
                pass

        return True, "Reroll concluido."

    async def _start_giveaway_from_draft(self, inter: disnake.MessageInteraction, draft_id: str) -> None:
        drafts = _load_drafts()
        draft = drafts.get(draft_id)
        if not isinstance(draft, dict):
            await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
            return

        channel_id = draft.get("channel_id")
        if not channel_id:
            await self._flash_error(inter, "Defina um canal para o sorteio.", lambda: ObterPainelRascunho(inter, draft_id))
            return

        duration_seconds = _parse_duration(str(draft.get("duration", "") or ""))
        if not duration_seconds:
            await self._flash_error(inter, "Duracao invalida. Use ex: 1h, 30m.", lambda: ObterPainelRascunho(inter, draft_id))
            return

        winners = _safe_int(draft.get("winners", 1), 1, 1)
        entries_per_user = _safe_int(draft.get("entries_per_user", 1), 1, 1)
        max_entries = _safe_int(draft.get("max_entries_per_user", entries_per_user), entries_per_user, entries_per_user)

        reserve_stock = bool(draft.get("reserve_stock", True))
        product_id = str(draft.get("product_id") or "")
        campo_id = str(draft.get("campo_id") or "")
        reserved_items: List[str] = []

        if reserve_stock and product_id:
            if not campo_id:
                await self._flash_error(inter, "Selecione um item do produto.", lambda: ObterPainelRascunho(inter, draft_id))
                return
            reserved_items, err = _reserve_stock(product_id, campo_id, winners)
            if err:
                await self._flash_error(inter, f"{err}", lambda: ObterPainelRascunho(inter, draft_id))
                return

        now = _now_ts()
        giveaway_id = _generate_id(12)
        template = (draft.get("message_template") or "").strip()
        if not template:
            template = _get_config().get("defaults", {}).get("message_template", "")

        bonus_roles = draft.get("bonus_roles", {})
        if not isinstance(bonus_roles, dict):
            bonus_roles = {}

        giveaway = {
            "id": giveaway_id,
            "title": draft.get("title", "Giveaway"),
            "description": draft.get("description", ""),
            "prize": draft.get("prize", "Premio"),
            "rules": draft.get("rules", ""),
            "channel_id": channel_id,
            "guild_id": inter.guild.id if inter.guild else None,
            "message_id": None,
            "host_id": inter.user.id,
            "winners": winners,
            "entries_per_user": entries_per_user,
            "max_entries_per_user": max_entries,
            "bonus_roles": bonus_roles,
            "participants": {},
            "status": "running",
            "created_at": now,
            "start_at": now,
            "end_at": now + duration_seconds,
            "message_template": template,
            "reserve": {
                "enabled": reserve_stock,
                "product_id": product_id,
                "campo_id": campo_id,
                "items": reserved_items,
                "unclaimed": [],
                "deliveries": [],
            },
            "update_message": bool(draft.get("update_message", True)),
        }

        await inter.response.edit_message(components=_loading_components(inter, "Criando sorteio..."))
        message = await self._send_public_message(giveaway_id, giveaway)
        if not message:
            if reserve_stock and reserved_items and product_id and campo_id:
                _return_stock(product_id, campo_id, reserved_items)
            await self._flash_error(inter, "Falha ao enviar mensagem no canal.", lambda: ObterPainelRascunho(inter, draft_id))
            return

        giveaway["message_id"] = message.id
        giveaways = _load_giveaways()
        giveaways[giveaway_id] = giveaway
        _save_giveaways(giveaways)

        try:
            del drafts[draft_id]
        except Exception:
            pass
        _save_drafts(drafts)

        await log_audit_event(
            inter=inter,
            action="giveaway.criar",
            category="giveaways",
            label="Criar giveaway",
            target={"type": "giveaway", "id": giveaway_id, "name": giveaway.get("title")},
            after={
                "title": giveaway.get("title"),
                "prize": giveaway.get("prize"),
                "channel_id": giveaway.get("channel_id"),
                "winners": giveaway.get("winners"),
                "entries_per_user": giveaway.get("entries_per_user"),
                "max_entries_per_user": giveaway.get("max_entries_per_user"),
                "end_at": giveaway.get("end_at"),
                "reserve_stock": giveaway.get("reserve", {}).get("enabled"),
            },
        )

        await inter.edit_original_message(components=ObterPainelDetalhe(inter, giveaway_id))

    @tasks.loop(seconds=15)
    async def check_giveaways(self) -> None:
        now = _now_ts()
        giveaways = _load_giveaways()
        for giveaway_id, giveaway in giveaways.items():
            if not isinstance(giveaway, dict):
                continue
            if giveaway.get("status") != "running":
                continue
            try:
                end_at = int(giveaway.get("end_at") or 0)
            except Exception:
                end_at = 0
            if end_at and end_at <= now:
                await self._finalize_giveaway(giveaway_id, reason="timer")

    @check_giveaways.before_loop
    async def before_check_giveaways(self) -> None:
        await self.bot.wait_until_ready()

    # ---------------------------------------------------------------------
    # Buttons
    # ---------------------------------------------------------------------

    @commands.Cog.listener("on_button_click")
    async def GiveawaysButtonListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id

        if cid.startswith("GWJ_"):
            giveaway_id = cid.replace("GWJ_", "")
            giveaways = _load_giveaways()
            giveaway = giveaways.get(giveaway_id)
            if not isinstance(giveaway, dict) or giveaway.get("status") != "running":
                return await inter.response.send_message(f"{negativo} Sorteio indisponivel.", ephemeral=True)  # noqa: F403
            if not inter.guild:
                return await inter.response.send_message(f"{negativo} Use em servidor.", ephemeral=True)  # noqa: F403

            participants = giveaway.get("participants", {})
            if not isinstance(participants, dict):
                participants = {}
            user_id = str(inter.user.id)
            entries = _compute_entries(inter.user, giveaway)

            current = participants.get(user_id)
            if isinstance(current, dict):
                current_entries = _safe_int(current.get("entries", 0), 0, 0)
                if entries > current_entries:
                    current["entries"] = entries
                    participants[user_id] = current
                    giveaway["participants"] = participants
                    giveaways[giveaway_id] = giveaway
                    _save_giveaways(giveaways)
                    if giveaway.get("update_message", True):
                        await self._update_public_message(giveaway_id, giveaway)
                    return await inter.response.send_message(
                        f"{positivo} Entradas atualizadas para `{entries}`.", ephemeral=True  # noqa: F403
                    )
                return await inter.response.send_message(
                    f"{negativo} Voce ja participa com `{current_entries}` entradas.", ephemeral=True  # noqa: F403
                )

            participants[user_id] = {"entries": entries, "joined_at": _now_ts()}
            giveaway["participants"] = participants
            giveaways[giveaway_id] = giveaway
            _save_giveaways(giveaways)
            if giveaway.get("update_message", True):
                await self._update_public_message(giveaway_id, giveaway)
            return await inter.response.send_message(
                f"{positivo} Participacao confirmada com `{entries}` entradas.", ephemeral=True  # noqa: F403
            )

        if cid.startswith("GWI_"):
            giveaway_id = cid.replace("GWI_", "")
            giveaways = _load_giveaways()
            giveaway = giveaways.get(giveaway_id)
            if not isinstance(giveaway, dict):
                return await inter.response.send_message(f"{negativo} Sorteio nao encontrado.", ephemeral=True)  # noqa: F403

            participants = giveaway.get("participants", {})
            if not isinstance(participants, dict):
                participants = {}
            body = (
                f"**{giveaway.get('title','Giveaway')}**\n"
                f"- Premio: `{giveaway.get('prize','')}`\n"
                f"- Fim: {_format_relative(giveaway.get('end_at'))}\n"
                f"- Ganhadores: `{giveaway.get('winners', 1)}`\n"
                f"- Participantes: `{len(participants)}`"
            )
            return await inter.response.send_message(components=_info_components(inter, body), ephemeral=True)

        with audit_context(inter=inter, source="panel.giveaways", extra={"custom_id": cid}):
            scope = _giveaways_scope(cid)
            if scope and not verificar_permissao(inter.user.id, scope):
                return await inter.response.send_message(f"{negativo} Faltam permissoes.", ephemeral=True)  # noqa: F403
    
            if cid == "GerenciarPainelGiveaways" or cid == "GW_MAIN":
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Carregando painel..."))
                return await inter.edit_original_message(content="", embed=None, components=ObterPainelPrincipal(inter))
    
            if cid == "GW_MAIN_CREATE":
                cfg = _get_config()
                defaults = cfg.get("defaults", {})
                draft_id = _generate_id(10)
                drafts = _load_drafts()
                drafts[draft_id] = {
                    "id": draft_id,
                    "created_by": inter.user.id,
                    "title": defaults.get("title", "Giveaway"),
                    "description": defaults.get("description", ""),
                    "prize": defaults.get("prize", "Premio"),
                    "rules": defaults.get("rules", ""),
                    "duration": defaults.get("duration", "1h"),
                    "winners": defaults.get("winners", 1),
                    "entries_per_user": defaults.get("entries_per_user", 1),
                    "max_entries_per_user": defaults.get("max_entries_per_user", defaults.get("entries_per_user", 1)),
                    "channel_id": defaults.get("channel_id", ""),
                    "message_template": defaults.get("message_template", ""),
                    "reserve_stock": defaults.get("reserve_stock", True),
                    "bonus_roles": dict(defaults.get("bonus_roles", {}) or {}),
                    "product_id": "",
                    "campo_id": "",
                    "created_at": _now_ts(),
                    "update_message": defaults.get("update_message", True),
                }
                _save_drafts(drafts)
                await inter.response.edit_message(components=_loading_components(inter, "Criando rascunho..."))
                return await inter.edit_original_message(components=ObterPainelRascunho(inter, draft_id))
    
            if cid == "GW_MAIN_LIST":
                await inter.response.edit_message(components=_loading_components(inter, "Carregando lista..."))
                return await inter.edit_original_message(components=ObterPainelLista(inter))
    
            if cid == "GW_MAIN_DRAFTS":
                await inter.response.edit_message(components=_loading_components(inter, "Carregando rascunhos..."))
                return await inter.edit_original_message(components=ObterPainelListaRascunhos(inter))
    
            if cid == "GW_MAIN_CONFIG":
                await inter.response.edit_message(components=_loading_components(inter, "Carregando configuracoes..."))
                return await inter.edit_original_message(components=ObterPainelConfig(inter))
    
            if cid.startswith("GW_DRAFT_BACK_"):
                draft_id = cid.replace("GW_DRAFT_BACK_", "")
                await inter.response.edit_message(components=_loading_components(inter, "Voltando..."))
                return await inter.edit_original_message(components=ObterPainelRascunho(inter, draft_id))
    
            if cid.startswith("GW_DRAFT_MSG_"):
                draft_id = cid.replace("GW_DRAFT_MSG_", "")
                return await inter.response.send_modal(DraftMessageModal(draft_id))
    
            if cid.startswith("GW_DRAFT_RULES_"):
                draft_id = cid.replace("GW_DRAFT_RULES_", "")
                return await inter.response.send_modal(DraftRulesModal(draft_id))
    
            if cid.startswith("GW_DRAFT_LIMITS_"):
                draft_id = cid.replace("GW_DRAFT_LIMITS_", "")
                return await inter.response.send_modal(DraftLimitsModal(draft_id))
    
            if cid.startswith("GW_DRAFT_TEMPLATE_"):
                draft_id = cid.replace("GW_DRAFT_TEMPLATE_", "")
                return await inter.response.send_modal(DraftTemplateModal(draft_id))
    
            if cid.startswith("GW_DRAFT_CHAN_"):
                draft_id = cid.replace("GW_DRAFT_CHAN_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                await inter.response.edit_message(components=ObterPainelSelecionarCanalDraft(inter, draft_id))
                return
    
            if cid.startswith("GW_DRAFT_PROD_"):
                draft_id = cid.replace("GW_DRAFT_PROD_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                await inter.response.edit_message(components=ObterPainelSelecionarProdutoDraft(inter, draft_id))
                return
    
            if cid.startswith("GW_DRAFT_CAMPO_"):
                draft_id = cid.replace("GW_DRAFT_CAMPO_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                produto_id = str(draft.get("product_id") or "")
                if not produto_id:
                    return await self._flash_error(inter, "Defina um produto antes.", lambda: ObterPainelRascunho(inter, draft_id))
                produto = _get_produto(produto_id)
                if not isinstance(produto, dict):
                    return await self._flash_error(inter, "Produto nao encontrado.", lambda: ObterPainelRascunho(inter, draft_id))
                campos = produto.get("campos", {}) if isinstance(produto.get("campos", {}), dict) else {}
                if not isinstance(campos, dict) or not campos:
                    return await self._flash_error(inter, "Produto sem itens cadastrados.", lambda: ObterPainelRascunho(inter, draft_id))
                await inter.response.edit_message(components=ObterPainelSelecionarCampoDraft(inter, draft_id))
                return
    
            if cid.startswith("GW_DRAFT_BONUS_CLEAR_"):
                draft_id = cid.replace("GW_DRAFT_BONUS_CLEAR_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                draft["bonus_roles"] = {}
                drafts[draft_id] = draft
                _save_drafts(drafts)
                await inter.response.edit_message(components=ObterPainelRascunho(inter, draft_id))
                return
    
            if cid.startswith("GW_DRAFT_BONUS_"):
                draft_id = cid.replace("GW_DRAFT_BONUS_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                await inter.response.edit_message(components=ObterPainelBonusRolesDraft(inter, draft_id))
                return
    
            if cid.startswith("GW_DRAFT_RESERVE_"):
                draft_id = cid.replace("GW_DRAFT_RESERVE_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                draft["reserve_stock"] = not bool(draft.get("reserve_stock", True))
                drafts[draft_id] = draft
                _save_drafts(drafts)
                return await inter.response.edit_message(components=ObterPainelRascunho(inter, draft_id))
    
            if cid.startswith("GW_DRAFT_DELETE_") and not cid.startswith("GW_DRAFT_DELETE_CONFIRM_"):
                draft_id = cid.replace("GW_DRAFT_DELETE_", "")
                return await inter.response.edit_message(
                    components=_confirm_components(
                        inter,
                        "Excluir rascunho",
                        "Esta acao remove o rascunho atual.",
                        confirm_custom_id=f"GW_DRAFT_DELETE_CONFIRM_{draft_id}",
                        cancel_custom_id=f"GW_DRAFT_BACK_{draft_id}",
                        confirm_emoji=apagar,  # noqa: F403
                        cancel_emoji=voltar,  # noqa: F403
                    )
                )
    
            if cid.startswith("GW_DRAFT_DELETE_CONFIRM_"):
                draft_id = cid.replace("GW_DRAFT_DELETE_CONFIRM_", "")
                drafts = _load_drafts()
                if draft_id in drafts:
                    del drafts[draft_id]
                    _save_drafts(drafts)
                await self._flash_success(inter, "Rascunho removido.", lambda: ObterPainelListaRascunhos(inter))
                return
    
            if cid.startswith("GW_DRAFT_START_"):
                draft_id = cid.replace("GW_DRAFT_START_", "")
                return await self._start_giveaway_from_draft(inter, draft_id)
    
            if cid == "GW_CFG_MSG":
                return await inter.response.send_modal(ConfigMessageModal())
    
            if cid == "GW_CFG_LIMITS":
                return await inter.response.send_modal(ConfigLimitsModal())
    
            if cid == "GW_CFG_TEMPLATE":
                return await inter.response.send_modal(ConfigTemplateModal())
    
            if cid == "GW_CFG_CHANNEL":
                return await inter.response.edit_message(components=ObterPainelSelecionarCanalConfig(inter))
    
            if cid == "GW_CFG_RESERVE":
                cfg = _get_config()
                defaults = cfg.get("defaults", {})
                defaults["reserve_stock"] = not bool(defaults.get("reserve_stock", True))
                cfg["defaults"] = defaults
                _save_config(cfg)
                return await inter.response.edit_message(components=ObterPainelConfig(inter))
    
            if cid.startswith("GW_EXPORT_"):
                giveaway_id = cid.replace("GW_EXPORT_", "")
                giveaways = _load_giveaways()
                giveaway = giveaways.get(giveaway_id)
                if not isinstance(giveaway, dict):
                    return await inter.response.send_message(f"{negativo} Sorteio nao encontrado.", ephemeral=True)  # noqa: F403
                text = self._participants_text(giveaway_id, giveaway, inter.guild)
                fp = io.BytesIO(text.encode("utf-8"))
                file = disnake.File(fp=fp, filename=f"participantes_{giveaway_id}.txt")
                return await inter.response.send_message(content="Arquivo gerado.", file=file, ephemeral=True)
    
            if cid.startswith("GW_REFRESH_"):
                giveaway_id = cid.replace("GW_REFRESH_", "")
                giveaways = _load_giveaways()
                giveaway = giveaways.get(giveaway_id)
                if not isinstance(giveaway, dict):
                    return await inter.response.send_message(f"{negativo} Sorteio nao encontrado.", ephemeral=True)  # noqa: F403
                await self._update_public_message(giveaway_id, giveaway)
                return await inter.response.send_message(f"{positivo} Mensagem atualizada.", ephemeral=True)  # noqa: F403
    
        if cid.startswith("GW_END_"):
            giveaway_id = cid.replace("GW_END_", "")
            giveaways = _load_giveaways()
            if not isinstance(giveaways.get(giveaway_id), dict):
                return await self._flash_error(inter, "Sorteio nao encontrado.", lambda: ObterPainelLista(inter))
            before = giveaways.get(giveaway_id, {})
            await inter.response.edit_message(components=_loading_components(inter, "Encerrando sorteio..."))
            await self._finalize_giveaway(giveaway_id, reason="manual")
            after = _load_giveaways().get(giveaway_id, {})
            await log_audit_event(
                inter=inter,
                action="giveaway.encerrar",
                category="giveaways",
                label="Encerrar giveaway",
                target={"type": "giveaway", "id": giveaway_id, "name": before.get("title")},
                before={
                    "status": before.get("status"),
                    "end_at": before.get("end_at"),
                },
                after={
                    "status": after.get("status"),
                    "ended_at": after.get("ended_at"),
                    "winners": after.get("winners_list", []),
                },
            )
            return await inter.edit_original_message(components=ObterPainelDetalhe(inter, giveaway_id))
    
            if cid.startswith("GW_CANCEL_") and not cid.startswith("GW_CANCEL_CONFIRM_"):
                giveaway_id = cid.replace("GW_CANCEL_", "")
                return await inter.response.edit_message(
                    components=_confirm_components(
                        inter,
                        "Cancelar sorteio",
                        "Esta acao cancela o sorteio e devolve estoque reservado.",
                        confirm_custom_id=f"GW_CANCEL_CONFIRM_{giveaway_id}",
                        cancel_custom_id=f"GW_MAIN_LIST",
                        confirm_emoji=apagar,  # noqa: F403
                        cancel_emoji=voltar,  # noqa: F403
                    )
                )
    
            if cid.startswith("GW_CANCEL_CONFIRM_"):
                giveaway_id = cid.replace("GW_CANCEL_CONFIRM_", "")
                giveaways = _load_giveaways()
                giveaway = giveaways.get(giveaway_id)
                if not isinstance(giveaway, dict):
                    return await self._flash_error(inter, "Sorteio nao encontrado.", lambda: ObterPainelLista(inter))
                await inter.response.edit_message(components=_loading_components(inter, "Cancelando sorteio..."))
                await self._cancel_giveaway(giveaway_id)
                after = _load_giveaways().get(giveaway_id, {})
                await log_audit_event(
                    inter=inter,
                    action="giveaway.cancelar",
                    category="giveaways",
                    label="Cancelar giveaway",
                    target={"type": "giveaway", "id": giveaway_id, "name": giveaway.get("title")},
                    before={
                        "status": giveaway.get("status"),
                        "channel_id": giveaway.get("channel_id"),
                        "end_at": giveaway.get("end_at"),
                    },
                    after={"status": after.get("status"), "cancelled_at": after.get("cancelled_at")},
                )
                return await inter.edit_original_message(components=ObterPainelDetalhe(inter, giveaway_id))
    
        if cid.startswith("GW_REROLL_"):
            giveaway_id = cid.replace("GW_REROLL_", "")
            giveaways = _load_giveaways()
            if not isinstance(giveaways.get(giveaway_id), dict):
                return await self._flash_error(inter, "Sorteio nao encontrado.", lambda: ObterPainelLista(inter))
            await inter.response.edit_message(components=_loading_components(inter, "Executando reroll..."))
            ok, message = await self._reroll_giveaway(giveaway_id)
            if not ok:
                return await self._flash_error(inter, message, lambda: ObterPainelDetalhe(inter, giveaway_id))
            after = _load_giveaways().get(giveaway_id, {})
            rerolls = after.get("rerolls", []) if isinstance(after, dict) else []
            last_reroll = rerolls[-1] if isinstance(rerolls, list) and rerolls else {}
            await log_audit_event(
                inter=inter,
                action="giveaway.reroll",
                category="giveaways",
                label="Reroll giveaway",
                target={"type": "giveaway", "id": giveaway_id, "name": after.get("title")},
                after={
                    "reroll_at": last_reroll.get("at"),
                    "winners": last_reroll.get("winners", []),
                },
            )
            return await inter.edit_original_message(components=ObterPainelDetalhe(inter, giveaway_id))
    
        # ---------------------------------------------------------------------
        # Dropdowns
        # ---------------------------------------------------------------------
    
    @commands.Cog.listener("on_dropdown")
    async def GiveawaysDropdownListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        with audit_context(inter=inter, source="panel.giveaways", extra={"custom_id": cid}):
            scope = _giveaways_scope(cid)
            if scope and not verificar_permissao(inter.user.id, scope):
                return await inter.response.send_message(f"{negativo} Faltam permissoes.", ephemeral=True)  # noqa: F403
    
            if cid == "GW_SELECT_GIVEAWAY":
                value = inter.values[0]
                if value == "__none__":
                    return await inter.response.send_message(f"{negativo} Nenhum sorteio disponivel.", ephemeral=True)  # noqa: F403
                giveaways = _load_giveaways()
                giveaway = giveaways.get(value)
                if not isinstance(giveaway, dict):
                    return await self._flash_error(inter, "Sorteio nao encontrado.", lambda: ObterPainelLista(inter))
                await inter.response.edit_message(components=_loading_components(inter, "Carregando sorteio..."))
                return await inter.edit_original_message(components=ObterPainelDetalhe(inter, value))
    
            if cid == "GW_SELECT_DRAFT":
                value = inter.values[0]
                if value == "__none__":
                    return await inter.response.send_message(f"{negativo} Nenhum rascunho disponivel.", ephemeral=True)  # noqa: F403
                drafts = _load_drafts()
                draft = drafts.get(value)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelListaRascunhos(inter))
                await inter.response.edit_message(components=_loading_components(inter, "Carregando rascunho..."))
                return await inter.edit_original_message(components=ObterPainelRascunho(inter, value))
    
            if cid.startswith("GW_DRAFT_CHAN_SELECT_"):
                draft_id = cid.replace("GW_DRAFT_CHAN_SELECT_", "")
                channel_id = inter.values[0]
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                await inter.response.defer()
                draft["channel_id"] = channel_id
                drafts[draft_id] = draft
                _save_drafts(drafts)
                return await inter.edit_original_message(components=ObterPainelRascunho(inter, draft_id))
    
            if cid == "GW_CFG_CHAN_SELECT":
                channel_id = inter.values[0]
                await inter.response.defer()
                cfg = _get_config()
                defaults = cfg.get("defaults", {})
                defaults["channel_id"] = channel_id
                cfg["defaults"] = defaults
                _save_config(cfg)
                return await inter.edit_original_message(components=ObterPainelConfig(inter))
    
            if cid.startswith("GW_DRAFT_PROD_SELECT_"):
                draft_id = cid.replace("GW_DRAFT_PROD_SELECT_", "")
                value = inter.values[0]
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                await inter.response.defer()
                if value == "__none__":
                    draft["product_id"] = ""
                    draft["campo_id"] = ""
                else:
                    draft["product_id"] = value
                    draft["campo_id"] = ""
                drafts[draft_id] = draft
                _save_drafts(drafts)
                return await inter.edit_original_message(components=ObterPainelRascunho(inter, draft_id))
    
            if cid.startswith("GW_DRAFT_CAMPO_SELECT_"):
                draft_id = cid.replace("GW_DRAFT_CAMPO_SELECT_", "")
                value = inter.values[0]
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                await inter.response.defer()
                draft["campo_id"] = value
                drafts[draft_id] = draft
                _save_drafts(drafts)
                return await inter.edit_original_message(components=ObterPainelRascunho(inter, draft_id))
    
            if cid.startswith("GW_DRAFT_BONUS_ROLE_"):
                draft_id = cid.replace("GW_DRAFT_BONUS_ROLE_", "")
                role_id = inter.values[0]
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                return await inter.response.send_modal(BonusRoleModal(draft_id, role_id))
    
def setup(bot: commands.Bot):
    bot.add_cog(GiveawaysCommand(bot))
