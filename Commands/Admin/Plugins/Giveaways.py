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
_EMOTE_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_]+)\}")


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


def _default_card_config() -> Dict[str, Any]:
    return {
        "layout": "detailed",  # detailed | compact
        "show_description": True,
        "show_rules": False,
        "show_host": True,
        "show_bonus_roles": False,
        "show_entries": True,
        "show_total_entries": True,
        "show_end_time": True,
        "show_status": True,
        "show_product": True,
        "info_enabled": True,
        "leave_enabled": True,
        "thumbnail_mode": "brand",  # brand | guild | custom | none
        "thumbnail_url": "",
        "join_label": "Participar",
        "info_label": "Info",
        "leave_label": "Sair",
        "join_emoji": "mais2",
        "info_emoji": "mensagem",
        "leave_emoji": "apagar",
    }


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
            # Quando False, o max limita apenas a parte "base" e NAO corta bonus de cargos (fix bug do bonus).
            # Quando True, o max limita o total (base + bonus).
            "cap_entries_to_max": False,
            "channel_id": "",
            "message_template": (
                "**{title}**\n"
                "{description}\n\n"
                "**Premio**\n{prize}\n\n"
                "**Detalhes**\n"
                "- Fim: {ends_at}\n"
                "- Ganhadores: {winners}\n"
                "- Entradas base: {entries}\n"
                "{rules_block}"
            ),
            "reserve_stock": True,
            "update_message": True,
            "bonus_roles": {},
            "card": _default_card_config(),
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


def _format_full(ts: Optional[int]) -> str:
    if not ts:
        return "-"
    return f"<t:{int(ts)}:F>"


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


def _get_emoji_value(name: str) -> str:
    try:
        val = globals().get(name, "")
        return "" if val is None else str(val)
    except Exception:
        return ""


def _fmt_emotes(text: str) -> str:
    if not text:
        return ""

    def _repl(m: re.Match) -> str:
        key = m.group(1)
        value = _get_emoji_value(key)
        return value if value else m.group(0)

    return _EMOTE_PLACEHOLDER_RE.sub(_repl, str(text))


def _render_template(template: str, data: Dict[str, Any]) -> str:
    try:
        safe_template = _normalize_text(template)
        payload = {k: _normalize_text(v) for k, v in data.items()}
        rendered = safe_template.format_map(_SafeDict(payload))
        return _clean_text_block(rendered)
    except Exception:
        return _normalize_text(template)


def _deep_fill(base: Any, target: Any) -> Any:
    if isinstance(base, dict) and isinstance(target, dict):
        for k, v in base.items():
            if k not in target:
                target[k] = v
            else:
                target[k] = _deep_fill(v, target[k])
        return target
    return target


def _bool_label(value: Any) -> str:
    return "Sim" if bool(value) else "Nao"


def _truncate(text: str, limit: int) -> str:
    t = str(text or "").strip()
    if len(t) <= limit:
        return t
    return t[: max(0, limit - 3)].rstrip() + "..."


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
    defaults = _deep_fill(base, defaults)

    if not isinstance(defaults.get("bonus_roles", {}), dict):
        defaults["bonus_roles"] = {}
    if not isinstance(defaults.get("card", {}), dict):
        defaults["card"] = _default_card_config()
    else:
        defaults["card"] = _deep_fill(_default_card_config(), defaults["card"])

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


def _resolve_card_settings(obj: Dict[str, Any]) -> Dict[str, Any]:
    defaults = _get_config().get("defaults", {})
    base_card = defaults.get("card", _default_card_config())
    if not isinstance(base_card, dict):
        base_card = _default_card_config()
    base_card = _deep_fill(_default_card_config(), dict(base_card))

    card = obj.get("card", {})
    if not isinstance(card, dict):
        card = {}
    resolved = dict(base_card)
    for k, v in card.items():
        resolved[k] = v
    resolved = _deep_fill(_default_card_config(), resolved)
    return resolved


def _card_thumb_url(card: Dict[str, Any], inter_or_guild: Any) -> Tuple[bool, str]:
    mode = str(card.get("thumbnail_mode", "brand") or "brand").strip().lower()
    if mode == "none":
        return False, ""

    if mode == "custom":
        url = str(card.get("thumbnail_url", "") or "").strip()
        if url:
            return True, url
        return True, _brand_thumb_url(inter_or_guild)

    if mode == "guild":
        url = _guild_thumb_url(inter_or_guild)
        if url:
            return True, url
        return True, _brand_thumb_url(inter_or_guild)

    return True, _brand_thumb_url(inter_or_guild)


def _emoji_for_button(name: Any) -> Optional[str]:
    key = str(name or "").strip()
    if not key:
        return None
    val = _get_emoji_value(key)
    return val if val else None


def _section_with_thumb(text: str, inter_or_guild: Any, *, thumb_url: str = "", show_thumb: bool = True) -> ui.UIComponent:
    content = _fmt_emotes(text)
    if not show_thumb:
        return ui.TextDisplay(content)

    url = str(thumb_url or "").strip()
    if not url:
        url = _brand_thumb_url(inter_or_guild)
    if not url:
        url = "https://cdn.discordapp.com/embed/avatars/0.png"
    return ui.Section(ui.TextDisplay(content), accessory=ui.Thumbnail(url))


def _td(text: str) -> ui.TextDisplay:
    return ui.TextDisplay(_fmt_emotes(text))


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
            _section_with_thumb(f"{{carregarAnimado}} **{text}**", inter_or_guild),  # noqa: F403
        )
    ]


def _error_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{{negativo}} **{text}**", inter_or_guild),  # noqa: F403
        )
    ]


def _error_with_back(inter_or_guild: Any, text: str, back_custom_id: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{{negativo}} **{text}**", inter_or_guild),  # noqa: F403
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
            _section_with_thumb(f"{{positivo}} **{text}**", inter_or_guild),  # noqa: F403
        )
    ]


def _info_components(inter_or_guild: Any, text: str, accent: Optional[disnake.Colour] = None) -> List[ui.UIComponent]:
    _ = accent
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


def _giveaways_scope(cid: str) -> Optional[str]:
    if not cid:
        return None
    if cid.startswith("GWJ_") or cid.startswith("GWI_") or cid.startswith("GWL_"):
        return None
    if cid in {"GerenciarPainelGiveaways", "GW_MAIN"}:
        return "giveaways.panel"
    if cid == "GW_MAIN_CREATE" or cid.startswith("GW_DRAFT_START_"):
        return "giveaways.criar"
    if cid in {"GW_MAIN_LIST", "GW_SELECT_GIVEAWAY"} or cid.startswith("GW_SELECT_GIVEAWAY"):
        return "giveaways.listar"
    if cid == "GW_MAIN_CONFIG" or cid.startswith("GW_CFG_") or cid.startswith("GW_CFG"):
        return "giveaways.config"
    if cid == "GW_MAIN_DRAFTS" or cid == "GW_SELECT_DRAFT" or cid.startswith("GW_DRAFT_"):
        return "giveaways.rascunhos"
    if cid.startswith(("GW_END_", "GW_CANCEL_", "GW_REFRESH_", "GW_EXPORT_", "GW_REROLL_")):
        return "giveaways.acoes"
    return None


# =============================================================================
# Panels
# =============================================================================

def ObterPainelPrincipal(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    giveaways = _load_giveaways()
    drafts = _load_drafts()
    running = sum(1 for g in giveaways.values() if isinstance(g, dict) and g.get("status") == "running")
    ended = sum(1 for g in giveaways.values() if isinstance(g, dict) and g.get("status") == "ended")
    cancelled = sum(1 for g in giveaways.values() if isinstance(g, dict) and g.get("status") == "cancelled")

    header = "{config2} **Gerenciar Giveaways**\n-# Configure e gerencie seus sorteios."
    body = (
        f"{{fields}} Ativos: `{running}`\n"
        f"{{fields}} Encerrados: `{ended}`\n"
        f"{{fields}} Cancelados: `{cancelled}`\n"
        f"{{fields}} Rascunhos: `{len(drafts)}`\n"
        f"{{fields}} Total: `{len(giveaways)}`"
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
            _td(body),
            ui.Separator(),
            actions,
            actions2,
            footer,
        )
    ]


def ObterPainelConfig(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    cfg = _get_config()
    defaults = cfg.get("defaults", {})
    card = defaults.get("card", _default_card_config())
    if not isinstance(card, dict):
        card = _default_card_config()

    body = (
        f"{{mensagem}} Titulo padrao: `{defaults.get('title', '')}`\n"
        f"{{caixa}} Premio padrao: `{defaults.get('prize', '')}`\n"
        f"{{clock}} Duracao padrao: `{defaults.get('duration', '')}`\n"
        f"{{preview}} Ganhadores padrao: `{defaults.get('winners', 1)}`\n"
        f"{{fields}} Entradas base: `{defaults.get('entries_per_user', 1)}` | Max: `{defaults.get('max_entries_per_user', 1)}`\n"
        f"{{cargo}} Limitar total ao max: `{_bool_label(defaults.get('cap_entries_to_max', False))}`\n"
        f"{{canalText}} Canal padrao: {_fmt_channel(inter.guild, defaults.get('channel_id'))}\n"
        f"{{reload}} Auto atualizar card: `{_bool_label(defaults.get('update_message', True))}`\n"
        f"{{safety}} Reservar estoque: `{'Sim' if defaults.get('reserve_stock', True) else 'Nao'}`\n"
        f"{{embedE}} UI do card: `{card.get('layout','detailed')}` | Desc: `{_bool_label(card.get('show_description', True))}` | Bonus: `{_bool_label(card.get('show_bonus_roles', False))}` | Sair: `{_bool_label(card.get('leave_enabled', True))}`"
    )

    actions = ui.ActionRow(
        ui.Button(style=disnake.ButtonStyle.secondary, label="Editar mensagem", emoji=mensagem, custom_id="GW_CFG_MSG"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Editar limites", emoji=config3, custom_id="GW_CFG_LIMITS"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Editar template", emoji=embedE, custom_id="GW_CFG_TEMPLATE"),  # noqa: F403
    )

    btn_update = ui.Button(
        style=disnake.ButtonStyle.success if defaults.get("update_message", True) else disnake.ButtonStyle.secondary,
        label="Auto atualizar card",
        emoji=reload,  # noqa: F403
        custom_id="GW_CFG_UPDATE_MSG",
    )
    btn_cap = ui.Button(
        style=disnake.ButtonStyle.danger if defaults.get("cap_entries_to_max", False) else disnake.ButtonStyle.secondary,
        label="Limitar total ao max",
        emoji=config3,  # noqa: F403
        custom_id="GW_CFG_CAP_MAX",
    )
    actions2 = ui.ActionRow(
        ui.Button(style=disnake.ButtonStyle.secondary, label="Canal padrao", emoji=canalText, custom_id="GW_CFG_CHANNEL"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Reservar estoque", emoji=safety, custom_id="GW_CFG_RESERVE"),  # noqa: F403
        btn_update,
        btn_cap,
    )
    actions3 = ui.ActionRow(
        ui.Button(style=disnake.ButtonStyle.secondary, label="Bonus cargos", emoji=cargo, custom_id="GW_CFG_BONUS"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="UI do card", emoji=preview, custom_id="GW_CFG_CARD"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="GW_MAIN"),  # noqa: F403
    )

    return [
        ui.Container(
            _section_with_thumb("{config2} **Configurar padroes**\n-# Ajuste os defaults e o visual do card.", inter),
            ui.Separator(),
            _td(body),
            ui.Separator(),
            actions,
            actions2,
            actions3,
        )
    ]


def ObterPainelConfigBonusRoles(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    cfg = _get_config()
    defaults = cfg.get("defaults", {})
    bonus_roles = defaults.get("bonus_roles", {})
    if not isinstance(bonus_roles, dict):
        bonus_roles = {}

    select = ui.RoleSelect(
        placeholder="Selecione um cargo para definir bonus",
        custom_id="GW_CFG_BONUS_ROLE",
        min_values=1,
        max_values=1,
    )

    body = (
        "- Selecione um cargo e defina quantas entradas EXTRA ele concede.\n"
        "- Os bonus podem acumular (se o usuario tiver varios cargos).\n\n"
        f"**Cargos configurados**\n{_fmt_roles(inter.guild, bonus_roles)}"
    )

    return [
        ui.Container(
            _section_with_thumb("{cargo} **Bonus de cargos (padrao)**", inter),
            ui.Separator(),
            _td(body),
            ui.Separator(),
            ui.ActionRow(select),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.secondary, label="Limpar bonus", emoji=apagar, custom_id="GW_CFG_BONUS_CLEAR"),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="GW_MAIN_CONFIG"),  # noqa: F403
            ),
        )
    ]


def ObterPainelConfigCard(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    cfg = _get_config()
    defaults = cfg.get("defaults", {})
    card = defaults.get("card", _default_card_config())
    if not isinstance(card, dict):
        card = _default_card_config()
    card = _deep_fill(_default_card_config(), dict(card))

    layout = str(card.get("layout", "detailed"))
    thumb_mode = str(card.get("thumbnail_mode", "brand"))

    body = (
        f"{{embedE}} Layout: `{layout}`\n"
        f"{{fields}} Mostrar descricao: `{_bool_label(card.get('show_description', True))}`\n"
        f"{{fields}} Mostrar regras: `{_bool_label(card.get('show_rules', False))}`\n"
        f"{{fields}} Mostrar host: `{_bool_label(card.get('show_host', True))}`\n"
        f"{{fields}} Mostrar bonus cargos: `{_bool_label(card.get('show_bonus_roles', False))}`\n"
        f"{{fields}} Mostrar entradas base: `{_bool_label(card.get('show_entries', True))}`\n"
        f"{{fields}} Mostrar total de entradas: `{_bool_label(card.get('show_total_entries', True))}`\n"
        f"{{fields}} Mostrar fim: `{_bool_label(card.get('show_end_time', True))}`\n"
        f"{{fields}} Mostrar status: `{_bool_label(card.get('show_status', True))}`\n"
        f"{{fields}} Botao info: `{_bool_label(card.get('info_enabled', True))}`\n"
        f"{{fields}} Botao sair: `{_bool_label(card.get('leave_enabled', True))}`\n"
        f"{{canalText}} Thumbnail: `{thumb_mode}`\n"
        f"{{mensagem}} Texto botao entrar: `{card.get('join_label','Participar')}`\n"
        f"{{mensagem}} Texto botao info: `{card.get('info_label','Info')}`\n"
        f"{{mensagem}} Texto botao sair: `{card.get('leave_label','Sair')}`"
    )

    layout_select = ui.StringSelect(
        custom_id="GW_CFG_CARD_LAYOUT_SELECT",
        placeholder="Selecionar layout",
        options=[
            disnake.SelectOption(label="Detalhado", value="detailed", description="Mais informacoes no card."),
            disnake.SelectOption(label="Compacto", value="compact", description="Card mais enxuto."),
        ],
        min_values=1,
        max_values=1,
    )
    thumb_select = ui.StringSelect(
        custom_id="GW_CFG_CARD_THUMBMODE_SELECT",
        placeholder="Selecionar thumbnail",
        options=[
            disnake.SelectOption(label="Marca/Padrao", value="brand", description="Usa url da marca ou avatar do bot."),
            disnake.SelectOption(label="Icone do servidor", value="guild", description="Usa o icone do servidor."),
            disnake.SelectOption(label="Custom", value="custom", description="Usa uma URL definida por voce."),
            disnake.SelectOption(label="Nenhuma", value="none", description="Sem thumbnail no card."),
        ],
        min_values=1,
        max_values=1,
    )

    def _toggle_btn(label: str, value: bool, cid: str) -> ui.Button:
        return ui.Button(
            style=disnake.ButtonStyle.success if value else disnake.ButtonStyle.secondary,
            label=label,
            custom_id=cid,
        )

    toggles1 = ui.ActionRow(
        _toggle_btn("Descricao", bool(card.get("show_description", True)), "GW_CFG_CARD_TOGGLE_DESC"),
        _toggle_btn("Regras", bool(card.get("show_rules", False)), "GW_CFG_CARD_TOGGLE_RULES"),
        _toggle_btn("Host", bool(card.get("show_host", True)), "GW_CFG_CARD_TOGGLE_HOST"),
        _toggle_btn("Bonus", bool(card.get("show_bonus_roles", False)), "GW_CFG_CARD_TOGGLE_BONUS"),
    )
    toggles2 = ui.ActionRow(
        _toggle_btn("Entradas base", bool(card.get("show_entries", True)), "GW_CFG_CARD_TOGGLE_ENTRIES"),
        _toggle_btn("Total", bool(card.get("show_total_entries", True)), "GW_CFG_CARD_TOGGLE_TOTAL"),
        _toggle_btn("Status", bool(card.get("show_status", True)), "GW_CFG_CARD_TOGGLE_STATUS"),
        _toggle_btn("Fim", bool(card.get("show_end_time", True)), "GW_CFG_CARD_TOGGLE_END"),
    )
    toggles3 = ui.ActionRow(
        _toggle_btn("Info", bool(card.get("info_enabled", True)), "GW_CFG_CARD_TOGGLE_INFO"),
        _toggle_btn("Sair", bool(card.get("leave_enabled", True)), "GW_CFG_CARD_TOGGLE_LEAVE"),
        ui.Button(style=disnake.ButtonStyle.secondary, label="Editar textos", emoji=mensagem, custom_id="GW_CFG_CARD_TEXTS"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="URL thumbnail", emoji=canalText, custom_id="GW_CFG_CARD_THUMBURL"),  # noqa: F403
    )

    return [
        ui.Container(
            _section_with_thumb("{preview} **UI do card (padrao)**\n-# O card que aparece no canal do sorteio.", inter),
            ui.Separator(),
            _td(body),
            ui.Separator(),
            ui.ActionRow(layout_select),
            ui.ActionRow(thumb_select),
            ui.Separator(),
            toggles1,
            toggles2,
            toggles3,
            ui.Separator(),
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="GW_MAIN_CONFIG"),  # noqa: F403
            ),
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
            _section_with_thumb("{procurar} **Lista de sorteios**", inter),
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
            _section_with_thumb("{fields} **Lista de rascunhos**", inter),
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

    card = _resolve_card_settings(giveaway)

    body = (
        f"{{fields}} Status: `{_status_label(status)}`\n"
        f"{{mensagem}} Titulo: `{giveaway.get('title','')}`\n"
        f"{{caixa}} Premio: `{giveaway.get('prize','')}`\n"
        f"{{canalText}} Canal: {_fmt_channel(inter.guild, giveaway.get('channel_id'))}\n"
        f"{{preview}} Ganhadores: `{giveaway.get('winners', 1)}`\n"
        f"{{fields}} Participantes: `{len(participants)}` | Entradas: `{total_entries}`\n"
        f"{{clock}} Finaliza em: {_format_relative(giveaway.get('end_at'))}\n"
        f"{{caixa}} Produto: {product_label}\n"
        f"{{reload}} Auto atualizar card: `{_bool_label(giveaway.get('update_message', True))}`\n"
        f"{{cargo}} Limitar total ao max: `{_bool_label(giveaway.get('cap_entries_to_max', False))}`\n"
        f"{{embedE}} UI do card: `{card.get('layout','detailed')}`"
    )

    winners = giveaway.get("winners_list", [])
    if isinstance(winners, list) and winners:
        winners_text = ", ".join(f"<@{w}>" for w in winners[:20])
    else:
        winners_text = "Nao definido"

    if status == "ended":
        body += f"\n{{positivo}} Vencedores: {winners_text}"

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
        _section_with_thumb("{procurar} **Detalhes do sorteio**", inter),
        ui.Separator(),
        _td(body),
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

    card = _resolve_card_settings(draft)

    body = (
        f"{{mensagem}} Titulo: `{draft.get('title','')}`\n"
        f"{{caixa}} Premio: `{draft.get('prize','')}`\n"
        f"{{canalText}} Canal: {_fmt_channel(inter.guild, draft.get('channel_id'))}\n"
        f"{{clock}} Duracao: `{duration}`\n"
        f"{{preview}} Ganhadores: `{draft.get('winners', 1)}`\n"
        f"{{fields}} Entradas base: `{entries_per_user}` | Max: `{max_entries}`\n"
        f"{{cargo}} Limitar total ao max: `{_bool_label(draft.get('cap_entries_to_max', False))}`\n"
        f"{{embedE}} Regras: `{rules_state}`\n"
        f"{{cargo}} Bonus cargos: {_fmt_roles(inter.guild, bonus_roles)}\n"
        f"{{caixa}} Produto: {product_label}\n"
        f"{{safety}} Reservar estoque: `{'Sim' if draft.get('reserve_stock', True) else 'Nao'}`\n"
        f"{{reload}} Auto atualizar card: `{_bool_label(draft.get('update_message', True))}`\n"
        f"{{preview}} UI do card: `{card.get('layout','detailed')}` | Desc: `{_bool_label(card.get('show_description', True))}` | Bonus: `{_bool_label(card.get('show_bonus_roles', False))}` | Sair: `{_bool_label(card.get('leave_enabled', True))}`"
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

    btn_update = ui.Button(
        style=disnake.ButtonStyle.success if draft.get("update_message", True) else disnake.ButtonStyle.secondary,
        label="Auto atualizar card",
        emoji=reload,  # noqa: F403
        custom_id=f"GW_DRAFT_UPDATE_MSG_{draft_id}",
    )
    btn_cap = ui.Button(
        style=disnake.ButtonStyle.danger if draft.get("cap_entries_to_max", False) else disnake.ButtonStyle.secondary,
        label="Limitar total ao max",
        emoji=config3,  # noqa: F403
        custom_id=f"GW_DRAFT_CAP_MAX_{draft_id}",
    )
    actions4 = ui.ActionRow(
        ui.Button(style=disnake.ButtonStyle.secondary, label="UI do card", emoji=preview, custom_id=f"GW_DRAFT_CARD_{draft_id}"),  # noqa: F403
        btn_update,
        btn_cap,
    )

    actions5 = ui.ActionRow(
        ui.Button(style=disnake.ButtonStyle.success, label="Iniciar sorteio", emoji=arrow, custom_id=f"GW_DRAFT_START_{draft_id}"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.danger, label="Excluir rascunho", emoji=apagar, custom_id=f"GW_DRAFT_DELETE_{draft_id}"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="GW_MAIN"),  # noqa: F403
    )

    return [
        ui.Container(
            _section_with_thumb("{fields} **Rascunho do sorteio**", inter),
            ui.Separator(),
            _td(body),
            ui.Separator(),
            actions1,
            actions2,
            actions3,
            actions4,
            actions5,
        )
    ]


def ObterPainelCardDraft(inter: disnake.MessageInteraction, draft_id: str) -> List[ui.UIComponent]:
    drafts = _load_drafts()
    draft = drafts.get(draft_id)
    if not isinstance(draft, dict):
        return _error_with_back(inter, "Rascunho nao encontrado.", "GW_MAIN")

    card = _resolve_card_settings(draft)
    layout = str(card.get("layout", "detailed"))
    thumb_mode = str(card.get("thumbnail_mode", "brand"))

    body = (
        f"{{embedE}} Layout: `{layout}`\n"
        f"{{fields}} Mostrar descricao: `{_bool_label(card.get('show_description', True))}`\n"
        f"{{fields}} Mostrar regras: `{_bool_label(card.get('show_rules', False))}`\n"
        f"{{fields}} Mostrar host: `{_bool_label(card.get('show_host', True))}`\n"
        f"{{fields}} Mostrar bonus cargos: `{_bool_label(card.get('show_bonus_roles', False))}`\n"
        f"{{fields}} Mostrar entradas base: `{_bool_label(card.get('show_entries', True))}`\n"
        f"{{fields}} Mostrar total de entradas: `{_bool_label(card.get('show_total_entries', True))}`\n"
        f"{{fields}} Mostrar fim: `{_bool_label(card.get('show_end_time', True))}`\n"
        f"{{fields}} Mostrar status: `{_bool_label(card.get('show_status', True))}`\n"
        f"{{fields}} Botao info: `{_bool_label(card.get('info_enabled', True))}`\n"
        f"{{fields}} Botao sair: `{_bool_label(card.get('leave_enabled', True))}`\n"
        f"{{canalText}} Thumbnail: `{thumb_mode}`\n"
        f"{{mensagem}} Texto botao entrar: `{card.get('join_label','Participar')}`\n"
        f"{{mensagem}} Texto botao info: `{card.get('info_label','Info')}`\n"
        f"{{mensagem}} Texto botao sair: `{card.get('leave_label','Sair')}`"
    )

    layout_select = ui.StringSelect(
        custom_id=f"GW_DRAFT_CARD_LAYOUT_SELECT_{draft_id}",
        placeholder="Selecionar layout",
        options=[
            disnake.SelectOption(label="Detalhado", value="detailed", description="Mais informacoes no card."),
            disnake.SelectOption(label="Compacto", value="compact", description="Card mais enxuto."),
        ],
        min_values=1,
        max_values=1,
    )
    thumb_select = ui.StringSelect(
        custom_id=f"GW_DRAFT_CARD_THUMBMODE_SELECT_{draft_id}",
        placeholder="Selecionar thumbnail",
        options=[
            disnake.SelectOption(label="Marca/Padrao", value="brand", description="Usa url da marca ou avatar do bot."),
            disnake.SelectOption(label="Icone do servidor", value="guild", description="Usa o icone do servidor."),
            disnake.SelectOption(label="Custom", value="custom", description="Usa uma URL definida por voce."),
            disnake.SelectOption(label="Nenhuma", value="none", description="Sem thumbnail no card."),
        ],
        min_values=1,
        max_values=1,
    )

    def _toggle_btn(label: str, value: bool, cid: str) -> ui.Button:
        return ui.Button(
            style=disnake.ButtonStyle.success if value else disnake.ButtonStyle.secondary,
            label=label,
            custom_id=cid,
        )

    toggles1 = ui.ActionRow(
        _toggle_btn("Descricao", bool(card.get("show_description", True)), f"GW_DRAFT_CARD_TOGGLE_DESC_{draft_id}"),
        _toggle_btn("Regras", bool(card.get("show_rules", False)), f"GW_DRAFT_CARD_TOGGLE_RULES_{draft_id}"),
        _toggle_btn("Host", bool(card.get("show_host", True)), f"GW_DRAFT_CARD_TOGGLE_HOST_{draft_id}"),
        _toggle_btn("Bonus", bool(card.get("show_bonus_roles", False)), f"GW_DRAFT_CARD_TOGGLE_BONUS_{draft_id}"),
    )
    toggles2 = ui.ActionRow(
        _toggle_btn("Entradas base", bool(card.get("show_entries", True)), f"GW_DRAFT_CARD_TOGGLE_ENTRIES_{draft_id}"),
        _toggle_btn("Total", bool(card.get("show_total_entries", True)), f"GW_DRAFT_CARD_TOGGLE_TOTAL_{draft_id}"),
        _toggle_btn("Status", bool(card.get("show_status", True)), f"GW_DRAFT_CARD_TOGGLE_STATUS_{draft_id}"),
        _toggle_btn("Fim", bool(card.get("show_end_time", True)), f"GW_DRAFT_CARD_TOGGLE_END_{draft_id}"),
    )
    toggles3 = ui.ActionRow(
        _toggle_btn("Info", bool(card.get("info_enabled", True)), f"GW_DRAFT_CARD_TOGGLE_INFO_{draft_id}"),
        _toggle_btn("Sair", bool(card.get("leave_enabled", True)), f"GW_DRAFT_CARD_TOGGLE_LEAVE_{draft_id}"),
        ui.Button(style=disnake.ButtonStyle.secondary, label="Editar textos", emoji=mensagem, custom_id=f"GW_DRAFT_CARD_TEXTS_{draft_id}"),  # noqa: F403
        ui.Button(style=disnake.ButtonStyle.secondary, label="URL thumbnail", emoji=canalText, custom_id=f"GW_DRAFT_CARD_THUMBURL_{draft_id}"),  # noqa: F403
    )

    preview_btn = ui.Button(
        style=disnake.ButtonStyle.secondary,
        label="Preview",
        emoji=preview,  # noqa: F403
        custom_id=f"GW_DRAFT_CARD_PREVIEW_{draft_id}",
    )

    return [
        ui.Container(
            _section_with_thumb("{preview} **UI do card (rascunho)**\n-# Isso controla o visual no canal.", inter),
            ui.Separator(),
            _td(body),
            ui.Separator(),
            ui.ActionRow(layout_select),
            ui.ActionRow(thumb_select),
            ui.Separator(),
            toggles1,
            toggles2,
            toggles3,
            ui.Separator(),
            ui.ActionRow(
                preview_btn,
                ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id=f"GW_DRAFT_BACK_{draft_id}"),  # noqa: F403
            ),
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
            _section_with_thumb("{canalText} **Selecionar canal**", inter),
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
            _section_with_thumb("{caixa} **Selecionar produto**", inter),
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
            _section_with_thumb("{fields} **Selecionar item**", inter),
            ui.Separator(),
            ui.ActionRow(select),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id=f"GW_DRAFT_BACK_{draft_id}")  # noqa: F403
            ),
        )
    ]


def ObterPainelBonusRolesDraft(inter: disnake.MessageInteraction, draft_id: str) -> List[ui.UIComponent]:
    drafts = _load_drafts()
    draft = drafts.get(draft_id, {})
    bonus_roles = draft.get("bonus_roles", {}) if isinstance(draft, dict) else {}
    if not isinstance(bonus_roles, dict):
        bonus_roles = {}

    select = ui.RoleSelect(
        placeholder="Selecione um cargo para bonus",
        custom_id=f"GW_DRAFT_BONUS_ROLE_{draft_id}",
        min_values=1,
        max_values=1,
    )
    return [
        ui.Container(
            _section_with_thumb("{cargo} **Bonus de cargos**", inter),
            ui.Separator(),
            _td(
                "- Selecione um cargo para definir bonus de entradas EXTRA.\n"
                "- Os bonus podem acumular.\n\n"
                f"**Cargos configurados**\n{_fmt_roles(inter.guild, bonus_roles)}"
            ),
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
            _section_with_thumb("{canalText} **Canal padrao**", inter),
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


def _compute_entries_breakdown(member: disnake.Member, giveaway: Dict[str, Any]) -> Dict[str, Any]:
    base_raw = _safe_int(giveaway.get("entries_per_user", 1), 1, 1)
    max_base = _safe_int(giveaway.get("max_entries_per_user", base_raw), base_raw, base_raw)

    base_effective = min(base_raw, max_base)

    bonus_roles = giveaway.get("bonus_roles", {})
    bonus_total = 0
    matched: List[Dict[str, Any]] = []

    if isinstance(bonus_roles, dict):
        for role_id, bonus in bonus_roles.items():
            try:
                rid = int(role_id)
            except Exception:
                continue
            role_obj = member.get_role(rid)
            if not role_obj:
                continue
            b = _safe_int(bonus, 0, 0)
            if b <= 0:
                continue
            bonus_total += b
            matched.append({"role_id": rid, "bonus": b})

    total_uncapped = base_effective + bonus_total

    cap_total = bool(giveaway.get("cap_entries_to_max", False))
    capped = False
    total = total_uncapped
    if cap_total:
        max_total = max_base
        if max_total > 0 and total > max_total:
            total = max_total
            capped = True

    total = max(total, 1)

    return {
        "base": base_effective,
        "max": max_base,
        "bonus_total": bonus_total,
        "total_uncapped": total_uncapped,
        "total": total,
        "matched_roles": matched,
        "cap_total": cap_total,
        "capped": capped,
    }


def _build_public_components(giveaway_id: str, giveaway: Dict[str, Any], inter_or_guild: Any) -> List[ui.UIComponent]:
    status = str(giveaway.get("status", "running"))
    participants = giveaway.get("participants", {})
    if not isinstance(participants, dict):
        participants = {}

    card = _resolve_card_settings(giveaway)
    show_thumb, thumb_url = _card_thumb_url(card, inter_or_guild)

    title = str(giveaway.get("title", "Giveaway") or "Giveaway")
    prize = str(giveaway.get("prize", "") or "").strip()
    description = _normalize_text(giveaway.get("description", "")).strip()
    rules = _normalize_text(giveaway.get("rules", "")).strip()
    host_id = giveaway.get("host_id")
    end_ts = giveaway.get("end_at")
    winners_count = _safe_int(giveaway.get("winners", 1), 1, 1)

    total_entries = _entries_total(participants)
    participants_count = len(participants)

    reserve = giveaway.get("reserve", {}) if isinstance(giveaway.get("reserve", {}), dict) else {}
    product_label = ""
    if card.get("show_product", True):
        if reserve.get("product_id") and reserve.get("campo_id"):
            product_label = _product_label(str(reserve.get("product_id")), str(reserve.get("campo_id")))

    header_lines: List[str] = [f"**{title}**"]
    if card.get("show_description", True) and description:
        header_lines.append(f"-# {_truncate(description, 220)}")
    if status == "cancelled":
        header_lines.append("-# {negativo} Sorteio cancelado.")  # noqa: F403
    elif status == "ended":
        header_lines.append("-# {positivo} Sorteio encerrado.")  # noqa: F403
    header = "\n".join(header_lines)

    stat_lines: List[str] = []

    if card.get("show_status", True):
        stat_lines.append(f"{{fields}} Status: `{_status_label(status)}`")

    if prize:
        stat_lines.append(f"{{caixa}} Premio: `{_truncate(prize, 120)}`")

    if card.get("show_end_time", True):
        if status == "running":
            stat_lines.append(f"{{clock}} Termina: {_format_relative(end_ts)} ({_format_full(end_ts)})")
        elif status in {"ended", "cancelled"}:
            ended_at = giveaway.get("ended_at") or giveaway.get("cancelled_at")
            if ended_at:
                stat_lines.append(f"{{clock}} Finalizado em: {_format_full(int(ended_at))}")

    if card.get("show_total_entries", True):
        stat_lines.append(f"{{fields}} Participantes: `{participants_count}` | Entradas: `{total_entries}`")
    else:
        stat_lines.append(f"{{fields}} Participantes: `{participants_count}`")

    if card.get("show_entries", True):
        base = _safe_int(giveaway.get("entries_per_user", 1), 1, 1)
        max_base = _safe_int(giveaway.get("max_entries_per_user", base), base, base)
        cap_total = bool(giveaway.get("cap_entries_to_max", False))
        cap_text = f" (max `{max_base}`)" if cap_total else f" (base max `{max_base}`)"
        if max_base == base:
            cap_text = "" if not cap_total else f" (max `{max_base}`)"
        stat_lines.append(f"{{fields}} Entradas base: `{base}`{cap_text}")

    bonus_roles = giveaway.get("bonus_roles", {})
    if card.get("show_bonus_roles", False) and isinstance(bonus_roles, dict) and bonus_roles:
        stat_lines.append("")
        stat_lines.append("**Bonus de cargos**")
        stat_lines.append(_fmt_roles(getattr(inter_or_guild, "guild", None) or (inter_or_guild if isinstance(inter_or_guild, disnake.Guild) else None), bonus_roles))

    if card.get("show_host", True) and host_id:
        stat_lines.append(f"{{mensagem}} Host: <@{host_id}>")

    if product_label:
        stat_lines.append(f"{{caixa}} Produto: `{_truncate(product_label, 120)}`")

    if card.get("show_rules", False) and rules:
        stat_lines.append("")
        stat_lines.append("**Regras**")
        stat_lines.append(_truncate(rules, 350))

    stats_text = "\n".join(stat_lines).strip()

    children: List[ui.UIComponent] = [
        _section_with_thumb(header, inter_or_guild, thumb_url=thumb_url, show_thumb=show_thumb),
        ui.Separator(),
        _td(stats_text),
    ]

    if status == "ended":
        winners = giveaway.get("winners_list", [])
        winners_text = ", ".join(f"<@{w}>" for w in winners[:20]) if isinstance(winners, list) and winners else "Nenhum"
        children.append(ui.Separator())
        children.append(_td(f"**Resultado**\n{{positivo}} Vencedores: {winners_text}"))  # noqa: F403

    join_button = ui.Button(
        style=disnake.ButtonStyle.success,
        label=str(card.get("join_label", "Participar") or "Participar")[:80],
        custom_id=f"GWJ_{giveaway_id}",
        disabled=status != "running",
        emoji=_emoji_for_button(card.get("join_emoji")),
    )

    buttons: List[ui.Button] = [join_button]

    if card.get("leave_enabled", True):
        leave_button = ui.Button(
            style=disnake.ButtonStyle.danger,
            label=str(card.get("leave_label", "Sair") or "Sair")[:80],
            custom_id=f"GWL_{giveaway_id}",
            disabled=status != "running",
            emoji=_emoji_for_button(card.get("leave_emoji")),
        )
        buttons.append(leave_button)

    if card.get("info_enabled", True):
        info_button = ui.Button(
            style=disnake.ButtonStyle.secondary,
            label=str(card.get("info_label", "Info") or "Info")[:80],
            custom_id=f"GWI_{giveaway_id}",
            emoji=_emoji_for_button(card.get("info_emoji")),
        )
        buttons.append(info_button)

    children.append(ui.Separator())
    children.append(ui.ActionRow(*buttons[:5]))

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
                return await inter.response.send_message(_fmt_emotes("{negativo} Rascunho nao encontrado."), ephemeral=True)  # noqa: F403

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
                return await inter.response.send_message(_fmt_emotes("{negativo} Rascunho nao encontrado."), ephemeral=True)  # noqa: F403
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
                label="Entradas base por usuario",
                custom_id="entries_per_user",
                value=str(draft.get("entries_per_user", 1)),
                style=disnake.TextInputStyle.short,
            ),
            disnake.ui.TextInput(
                label="Max entradas (base/total, depende do toggle)",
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
                return await inter.response.send_message(_fmt_emotes("{negativo} Rascunho nao encontrado."), ephemeral=True)  # noqa: F403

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
                return await inter.response.send_message(_fmt_emotes("{negativo} Rascunho nao encontrado."), ephemeral=True)  # noqa: F403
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
                label="Bonus de entradas (EXTRA)",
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
                return await inter.response.send_message(_fmt_emotes("{negativo} Rascunho nao encontrado."), ephemeral=True)  # noqa: F403
            bonus = _safe_int(inter.text_values.get("bonus"), 1, 0)
            bonus_roles = draft.get("bonus_roles", {})
            if not isinstance(bonus_roles, dict):
                bonus_roles = {}
            bonus_roles[str(self.role_id)] = bonus
            draft["bonus_roles"] = bonus_roles
            drafts[self.draft_id] = draft
            _save_drafts(drafts)
            await inter.response.edit_message(components=ObterPainelRascunho(inter, self.draft_id))


class BonusRoleConfigModal(disnake.ui.Modal):
    def __init__(self, role_id: str):
        self.role_id = role_id
        cfg = _get_config()
        defaults = cfg.get("defaults", {})
        bonus_roles = defaults.get("bonus_roles", {})
        if not isinstance(bonus_roles, dict):
            bonus_roles = {}
        current = bonus_roles.get(role_id, 1)
        components = [
            disnake.ui.TextInput(
                label="Bonus de entradas (EXTRA)",
                custom_id="bonus",
                value=str(current),
                style=disnake.TextInputStyle.short,
            )
        ]
        super().__init__(title="Bonus por cargo (padrao)", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(inter=inter, source="panel.giveaways", extra={"modal": "BonusRoleConfigModal"}):
            cfg = _get_config()
            defaults = cfg.get("defaults", {})
            bonus_roles = defaults.get("bonus_roles", {})
            if not isinstance(bonus_roles, dict):
                bonus_roles = {}
            bonus = _safe_int(inter.text_values.get("bonus"), 1, 0)
            bonus_roles[str(self.role_id)] = bonus
            defaults["bonus_roles"] = bonus_roles
            cfg["defaults"] = defaults
            _save_config(cfg)
            await inter.response.edit_message(components=ObterPainelConfigBonusRoles(inter))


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
                label="Entradas base por usuario",
                custom_id="entries_per_user",
                value=str(defaults.get("entries_per_user", 1)),
                style=disnake.TextInputStyle.short,
            ),
            disnake.ui.TextInput(
                label="Max entradas (base/total, depende do toggle)",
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
            defaults["max_entries_per_user"] = _safe_int(
                inter.text_values.get("max_entries"),
                defaults.get("max_entries_per_user", entries),
                entries,
            )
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


class ConfigCardTextsModal(disnake.ui.Modal):
    def __init__(self):
        cfg = _get_config()
        defaults = cfg.get("defaults", {})
        card = defaults.get("card", _default_card_config())
        if not isinstance(card, dict):
            card = _default_card_config()
        card = _deep_fill(_default_card_config(), dict(card))

        components = [
            disnake.ui.TextInput(
                label="Texto botao Entrar",
                custom_id="join_label",
                value=str(card.get("join_label", "Participar")),
                style=disnake.TextInputStyle.short,
                max_length=80,
            ),
            disnake.ui.TextInput(
                label="Texto botao Info",
                custom_id="info_label",
                value=str(card.get("info_label", "Info")),
                style=disnake.TextInputStyle.short,
                max_length=80,
            ),
            disnake.ui.TextInput(
                label="Texto botao Sair",
                custom_id="leave_label",
                value=str(card.get("leave_label", "Sair")),
                style=disnake.TextInputStyle.short,
                max_length=80,
            ),
        ]
        super().__init__(title="Textos do card (padrao)", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(inter=inter, source="panel.giveaways", extra={"modal": "ConfigCardTextsModal"}):
            cfg = _get_config()
            defaults = cfg.get("defaults", {})
            card = defaults.get("card", _default_card_config())
            if not isinstance(card, dict):
                card = _default_card_config()
            card = _deep_fill(_default_card_config(), dict(card))

            card["join_label"] = (inter.text_values.get("join_label") or "").strip() or "Participar"
            card["info_label"] = (inter.text_values.get("info_label") or "").strip() or "Info"
            card["leave_label"] = (inter.text_values.get("leave_label") or "").strip() or "Sair"

            defaults["card"] = card
            cfg["defaults"] = defaults
            _save_config(cfg)
            await inter.response.edit_message(components=ObterPainelConfigCard(inter))


class ConfigCardThumbUrlModal(disnake.ui.Modal):
    def __init__(self):
        cfg = _get_config()
        defaults = cfg.get("defaults", {})
        card = defaults.get("card", _default_card_config())
        if not isinstance(card, dict):
            card = _default_card_config()
        card = _deep_fill(_default_card_config(), dict(card))

        components = [
            disnake.ui.TextInput(
                label="URL da thumbnail (modo custom)",
                custom_id="thumb_url",
                value=str(card.get("thumbnail_url", "")),
                style=disnake.TextInputStyle.paragraph,
                required=False,
                max_length=500,
            )
        ]
        super().__init__(title="Thumbnail URL (padrao)", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(inter=inter, source="panel.giveaways", extra={"modal": "ConfigCardThumbUrlModal"}):
            cfg = _get_config()
            defaults = cfg.get("defaults", {})
            card = defaults.get("card", _default_card_config())
            if not isinstance(card, dict):
                card = _default_card_config()
            card = _deep_fill(_default_card_config(), dict(card))

            card["thumbnail_url"] = (inter.text_values.get("thumb_url") or "").strip()
            defaults["card"] = card
            cfg["defaults"] = defaults
            _save_config(cfg)
            await inter.response.edit_message(components=ObterPainelConfigCard(inter))


class DraftCardTextsModal(disnake.ui.Modal):
    def __init__(self, draft_id: str):
        self.draft_id = draft_id
        drafts = _load_drafts()
        draft = drafts.get(draft_id, {})
        card = _resolve_card_settings(draft if isinstance(draft, dict) else {})

        components = [
            disnake.ui.TextInput(
                label="Texto botao Entrar",
                custom_id="join_label",
                value=str(card.get("join_label", "Participar")),
                style=disnake.TextInputStyle.short,
                max_length=80,
            ),
            disnake.ui.TextInput(
                label="Texto botao Info",
                custom_id="info_label",
                value=str(card.get("info_label", "Info")),
                style=disnake.TextInputStyle.short,
                max_length=80,
            ),
            disnake.ui.TextInput(
                label="Texto botao Sair",
                custom_id="leave_label",
                value=str(card.get("leave_label", "Sair")),
                style=disnake.TextInputStyle.short,
                max_length=80,
            ),
        ]
        super().__init__(title="Textos do card (rascunho)", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(inter=inter, source="panel.giveaways", extra={"modal": "DraftCardTextsModal"}):
            drafts = _load_drafts()
            draft = drafts.get(self.draft_id)
            if not isinstance(draft, dict):
                return await inter.response.send_message(_fmt_emotes("{negativo} Rascunho nao encontrado."), ephemeral=True)  # noqa: F403

            card = _resolve_card_settings(draft)
            card["join_label"] = (inter.text_values.get("join_label") or "").strip() or "Participar"
            card["info_label"] = (inter.text_values.get("info_label") or "").strip() or "Info"
            card["leave_label"] = (inter.text_values.get("leave_label") or "").strip() or "Sair"

            draft["card"] = card
            drafts[self.draft_id] = draft
            _save_drafts(drafts)
            await inter.response.edit_message(components=ObterPainelCardDraft(inter, self.draft_id))


class DraftCardThumbUrlModal(disnake.ui.Modal):
    def __init__(self, draft_id: str):
        self.draft_id = draft_id
        drafts = _load_drafts()
        draft = drafts.get(draft_id, {})
        card = _resolve_card_settings(draft if isinstance(draft, dict) else {})

        components = [
            disnake.ui.TextInput(
                label="URL da thumbnail (modo custom)",
                custom_id="thumb_url",
                value=str(card.get("thumbnail_url", "")),
                style=disnake.TextInputStyle.paragraph,
                required=False,
                max_length=500,
            )
        ]
        super().__init__(title="Thumbnail URL (rascunho)", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(inter=inter, source="panel.giveaways", extra={"modal": "DraftCardThumbUrlModal"}):
            drafts = _load_drafts()
            draft = drafts.get(self.draft_id)
            if not isinstance(draft, dict):
                return await inter.response.send_message(_fmt_emotes("{negativo} Rascunho nao encontrado."), ephemeral=True)  # noqa: F403

            card = _resolve_card_settings(draft)
            card["thumbnail_url"] = (inter.text_values.get("thumb_url") or "").strip()
            draft["card"] = card
            drafts[self.draft_id] = draft
            _save_drafts(drafts)
            await inter.response.edit_message(components=ObterPainelCardDraft(inter, self.draft_id))


# =============================================================================
# Cog / Giveaways Logic
# =============================================================================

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

    async def _send_public_message(
        self, giveaway_id: str, giveaway: Dict[str, Any]
    ) -> Tuple[Optional[disnake.Message], Optional[str]]:
        channel_id = giveaway.get("channel_id")
        channel = await self._get_channel(channel_id)
        if not channel:
            return None, "Canal nao encontrado ou sem acesso."
        try:
            message = await channel.send(components=_build_public_components(giveaway_id, giveaway, channel.guild or channel))
            return message, None
        except disnake.Forbidden as exc:
            print(f"[giveaways] sem permissao para enviar mensagem no canal {channel_id}: {exc}")
            return None, "Sem permissao para enviar mensagens nesse canal."
        except disnake.HTTPException as exc:
            status = getattr(exc, "status", "desconhecido")
            print(f"[giveaways] falha HTTP ao enviar mensagem no canal {channel_id}: {exc}")
            return None, f"Falha HTTP ao enviar mensagem (status {status})."
        except Exception as exc:
            print(f"[giveaways] erro ao enviar mensagem no canal {channel_id}: {exc}")
            return None, "Erro inesperado ao enviar mensagem."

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

    async def _recalc_entries_if_possible(self, giveaway_id: str, giveaway: Dict[str, Any], guild: Optional[disnake.Guild]) -> Dict[str, Any]:
        if not guild:
            return giveaway
        participants = giveaway.get("participants", {})
        if not isinstance(participants, dict) or not participants:
            return giveaway

        changed = False
        for uid, pdata in list(participants.items()):
            if not isinstance(pdata, dict):
                continue
            try:
                member = guild.get_member(int(uid))
            except Exception:
                member = None
            if not member:
                continue
            breakdown = _compute_entries_breakdown(member, giveaway)
            new_entries = int(breakdown.get("total", pdata.get("entries", 1)))
            old_entries = _safe_int(pdata.get("entries", 0), 0, 0)
            if new_entries != old_entries:
                pdata["entries"] = new_entries
                participants[str(uid)] = pdata
                changed = True

        if changed:
            giveaway["participants"] = participants
            giveaways = _load_giveaways()
            giveaways[giveaway_id] = giveaway
            _save_giveaways(giveaways)

        return giveaway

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

        channel = await self._get_channel(giveaway.get("channel_id"))
        guild = channel.guild if channel and hasattr(channel, "guild") else None

        # Recalcula entradas com base em cargos atuais (quando possivel) antes de sortear.
        try:
            giveaway = await self._recalc_entries_if_possible(giveaway_id, giveaway, guild)
        except Exception:
            pass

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
                content = _fmt_emotes("{positivo} Sorteio encerrado! Vencedores: ") + mentions  # noqa: F403
            else:
                content = _fmt_emotes("{negativo} Sorteio encerrado sem participantes.")  # noqa: F403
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
                await channel.send(content=_fmt_emotes("{negativo} Sorteio cancelado."))  # noqa: F403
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
                await channel.send(content=_fmt_emotes("{positivo} Reroll realizado! Novos vencedores: ") + mentions)  # noqa: F403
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

        card = _resolve_card_settings(draft)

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
            "cap_entries_to_max": bool(draft.get("cap_entries_to_max", False)),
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
            "card": card,
        }

        await inter.response.edit_message(components=_loading_components(inter, "Criando sorteio..."))
        message, send_error = await self._send_public_message(giveaway_id, giveaway)
        if not message:
            if reserve_stock and reserved_items and product_id and campo_id:
                _return_stock(product_id, campo_id, reserved_items)
            await self._flash_error(
                inter,
                send_error or "Falha ao enviar mensagem no canal.",
                lambda: ObterPainelRascunho(inter, draft_id),
            )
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
                "cap_entries_to_max": giveaway.get("cap_entries_to_max"),
                "end_at": giveaway.get("end_at"),
                "reserve_stock": giveaway.get("reserve", {}).get("enabled"),
                "update_message": giveaway.get("update_message"),
                "card": giveaway.get("card", {}),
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

        # --------------------------
        # Public buttons
        # --------------------------
        if cid.startswith("GWJ_"):
            giveaway_id = cid.replace("GWJ_", "")
            if not inter.guild:
                return await inter.response.send_message(_fmt_emotes("{negativo} Use em servidor."), ephemeral=True)  # noqa: F403

            async with self._lock:
                giveaways = _load_giveaways()
                giveaway = giveaways.get(giveaway_id)
                if not isinstance(giveaway, dict) or giveaway.get("status") != "running":
                    return await inter.response.send_message(_fmt_emotes("{negativo} Sorteio indisponivel."), ephemeral=True)  # noqa: F403

                participants = giveaway.get("participants", {})
                if not isinstance(participants, dict):
                    participants = {}

                user_id = str(inter.user.id)

                breakdown = _compute_entries_breakdown(inter.user, giveaway)
                entries = int(breakdown.get("total", 1))
                base = int(breakdown.get("base", 1))
                bonus_total = int(breakdown.get("bonus_total", 0))
                capped = bool(breakdown.get("capped", False))
                cap_total = bool(breakdown.get("cap_total", False))
                max_base = int(breakdown.get("max", base))

                now = _now_ts()
                current = participants.get(user_id)

                if isinstance(current, dict):
                    old_entries = _safe_int(current.get("entries", 0), 0, 0)
                    if old_entries != entries:
                        current["entries"] = entries
                        participants[user_id] = current
                        giveaway["participants"] = participants
                        giveaways[giveaway_id] = giveaway
                        _save_giveaways(giveaways)

                        if giveaway.get("update_message", True):
                            asyncio.create_task(self._update_public_message(giveaway_id, giveaway))

                        msg = (
                            f"{{positivo}} Entradas atualizadas: `{old_entries}` -> `{entries}`\n"
                            f"{{fields}} Base: `{base}` | Bonus: `{bonus_total}`"
                        )
                        if cap_total and capped:
                            msg += f"\n{{cargo}} Limitado ao max: `{max_base}`"
                        return await inter.response.send_message(_fmt_emotes(msg), ephemeral=True)  # noqa: F403

                    msg = (
                        f"{{negativo}} Voce ja participa com `{old_entries}` entradas.\n"
                        f"{{fields}} Base: `{base}` | Bonus: `{bonus_total}`"
                    )
                    if cap_total and capped:
                        msg += f"\n{{cargo}} Limitado ao max: `{max_base}`"
                    return await inter.response.send_message(_fmt_emotes(msg), ephemeral=True)  # noqa: F403

                participants[user_id] = {"entries": entries, "joined_at": now}
                giveaway["participants"] = participants
                giveaways[giveaway_id] = giveaway
                _save_giveaways(giveaways)

            # update message outside lock
            if giveaway.get("update_message", True):
                await self._update_public_message(giveaway_id, giveaway)

            msg = (
                f"{{positivo}} Participacao confirmada!\n"
                f"{{fields}} Entradas: `{entries}` (Base `{base}` + Bonus `{bonus_total}`)"
            )
            if cap_total and capped:
                msg += f"\n{{cargo}} Limitado ao max: `{max_base}`"
            return await inter.response.send_message(_fmt_emotes(msg), ephemeral=True)  # noqa: F403

        if cid.startswith("GWL_"):
            giveaway_id = cid.replace("GWL_", "")
            if not inter.guild:
                return await inter.response.send_message(_fmt_emotes("{negativo} Use em servidor."), ephemeral=True)  # noqa: F403

            removed = False
            async with self._lock:
                giveaways = _load_giveaways()
                giveaway = giveaways.get(giveaway_id)
                if not isinstance(giveaway, dict) or giveaway.get("status") != "running":
                    return await inter.response.send_message(_fmt_emotes("{negativo} Sorteio indisponivel."), ephemeral=True)  # noqa: F403

                participants = giveaway.get("participants", {})
                if not isinstance(participants, dict):
                    participants = {}
                user_id = str(inter.user.id)

                if user_id in participants:
                    try:
                        del participants[user_id]
                    except Exception:
                        participants.pop(user_id, None)
                    giveaway["participants"] = participants
                    giveaways[giveaway_id] = giveaway
                    _save_giveaways(giveaways)
                    removed = True

            if removed:
                if giveaway.get("update_message", True):
                    await self._update_public_message(giveaway_id, giveaway)
                return await inter.response.send_message(_fmt_emotes("{positivo} Voce saiu do sorteio."), ephemeral=True)  # noqa: F403
            return await inter.response.send_message(_fmt_emotes("{negativo} Voce nao estava participando."), ephemeral=True)  # noqa: F403

        if cid.startswith("GWI_"):
            giveaway_id = cid.replace("GWI_", "")
            giveaways = _load_giveaways()
            giveaway = giveaways.get(giveaway_id)
            if not isinstance(giveaway, dict):
                return await inter.response.send_message(_fmt_emotes("{negativo} Sorteio nao encontrado."), ephemeral=True)  # noqa: F403

            participants = giveaway.get("participants", {})
            if not isinstance(participants, dict):
                participants = {}

            status = str(giveaway.get("status", "running"))
            total_entries = _entries_total(participants)
            ends_at = giveaway.get("end_at")

            user_line = ""
            if inter.guild:
                user_id = str(inter.user.id)
                pdata = participants.get(user_id) if isinstance(participants, dict) else None
                current_entries = _safe_int(pdata.get("entries", 0), 0, 0) if isinstance(pdata, dict) else 0
                breakdown = _compute_entries_breakdown(inter.user, giveaway)
                base = int(breakdown.get("base", 1))
                bonus_total = int(breakdown.get("bonus_total", 0))
                cap_total = bool(breakdown.get("cap_total", False))
                max_base = int(breakdown.get("max", base))
                capped = bool(breakdown.get("capped", False))

                if current_entries > 0:
                    user_line = f"\n\n**Voce**\n{{positivo}} Participando com `{current_entries}` entradas.\n{{fields}} Base: `{base}` | Bonus: `{bonus_total}`"
                else:
                    user_line = f"\n\n**Voce**\n{{negativo}} Voce ainda nao participa.\n{{fields}} Se entrar agora: `{int(breakdown.get('total', 1))}` entradas (Base `{base}` + Bonus `{bonus_total}`)"
                if cap_total and capped:
                    user_line += f"\n{{cargo}} Limitado ao max: `{max_base}`"

            rules = _normalize_text(giveaway.get("rules", "")).strip()
            rules_block = f"\n\n**Regras**\n{_truncate(rules, 700)}" if rules else ""

            body = (
                f"**{giveaway.get('title','Giveaway')}**\n"
                f"{{fields}} Status: `{_status_label(status)}`\n"
                f"{{caixa}} Premio: `{giveaway.get('prize','')}`\n"
                f"{{clock}} Fim: {_format_relative(ends_at)} ({_format_full(ends_at)})\n"
                f"{{preview}} Ganhadores: `{giveaway.get('winners', 1)}`\n"
                f"{{fields}} Participantes: `{len(participants)}` | Entradas: `{total_entries}`"
                f"{user_line}"
                f"{rules_block}"
            )
            return await inter.response.send_message(components=_info_components(inter, body), ephemeral=True)

        # --------------------------
        # Panel actions
        # --------------------------
        with audit_context(inter=inter, source="panel.giveaways", extra={"custom_id": cid}):
            scope = _giveaways_scope(cid)
            if scope and not verificar_permissao(inter.user.id, scope):
                return await inter.response.send_message(_fmt_emotes("{negativo} Faltam permissoes."), ephemeral=True)  # noqa: F403

            if cid == "GerenciarPainelGiveaways" or cid == "GW_MAIN":
                await inter.response.edit_message(content="", embed=None, components=_loading_components(inter, "Carregando painel..."))
                return await inter.edit_original_message(content="", embed=None, components=ObterPainelPrincipal(inter))

            if cid == "GW_MAIN_CREATE":
                cfg = _get_config()
                defaults = cfg.get("defaults", {})
                draft_id = _generate_id(10)
                drafts = _load_drafts()

                card = defaults.get("card", _default_card_config())
                if not isinstance(card, dict):
                    card = _default_card_config()
                card = _deep_fill(_default_card_config(), dict(card))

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
                    "cap_entries_to_max": bool(defaults.get("cap_entries_to_max", False)),
                    "channel_id": defaults.get("channel_id", ""),
                    "message_template": defaults.get("message_template", ""),
                    "reserve_stock": defaults.get("reserve_stock", True),
                    "bonus_roles": dict(defaults.get("bonus_roles", {}) or {}),
                    "product_id": "",
                    "campo_id": "",
                    "created_at": _now_ts(),
                    "update_message": defaults.get("update_message", True),
                    "card": card,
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

            if cid.startswith("GW_DRAFT_BONUS_") and not cid.startswith("GW_DRAFT_BONUS_CLEAR_"):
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

            if cid.startswith("GW_DRAFT_UPDATE_MSG_"):
                draft_id = cid.replace("GW_DRAFT_UPDATE_MSG_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                draft["update_message"] = not bool(draft.get("update_message", True))
                drafts[draft_id] = draft
                _save_drafts(drafts)
                return await inter.response.edit_message(components=ObterPainelRascunho(inter, draft_id))

            if cid.startswith("GW_DRAFT_CAP_MAX_"):
                draft_id = cid.replace("GW_DRAFT_CAP_MAX_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                draft["cap_entries_to_max"] = not bool(draft.get("cap_entries_to_max", False))
                drafts[draft_id] = draft
                _save_drafts(drafts)
                return await inter.response.edit_message(components=ObterPainelRascunho(inter, draft_id))

            if cid.startswith("GW_DRAFT_CARD_PREVIEW_"):
                draft_id = cid.replace("GW_DRAFT_CARD_PREVIEW_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await inter.response.send_message(_fmt_emotes("{negativo} Rascunho nao encontrado."), ephemeral=True)  # noqa: F403

                # Preview (ephemeral) do card usando dados do rascunho.
                temp_id = "preview"
                now = _now_ts()
                duration_seconds = _parse_duration(str(draft.get("duration", "1h") or "1h")) or 3600
                giveaway_preview = {
                    "id": temp_id,
                    "title": draft.get("title", "Giveaway"),
                    "description": draft.get("description", ""),
                    "prize": draft.get("prize", "Premio"),
                    "rules": draft.get("rules", ""),
                    "channel_id": draft.get("channel_id", ""),
                    "host_id": inter.user.id,
                    "winners": _safe_int(draft.get("winners", 1), 1, 1),
                    "entries_per_user": _safe_int(draft.get("entries_per_user", 1), 1, 1),
                    "max_entries_per_user": _safe_int(draft.get("max_entries_per_user", 1), 1, 1),
                    "cap_entries_to_max": bool(draft.get("cap_entries_to_max", False)),
                    "bonus_roles": draft.get("bonus_roles", {}) if isinstance(draft.get("bonus_roles", {}), dict) else {},
                    "participants": {},
                    "status": "running",
                    "start_at": now,
                    "end_at": now + duration_seconds,
                    "reserve": {"enabled": bool(draft.get("reserve_stock", True)), "product_id": draft.get("product_id", ""), "campo_id": draft.get("campo_id", ""), "items": [], "unclaimed": [], "deliveries": []},
                    "update_message": bool(draft.get("update_message", True)),
                    "card": _resolve_card_settings(draft),
                }
                return await inter.response.send_message(components=_build_public_components(temp_id, giveaway_preview, inter), ephemeral=True)

            if cid.startswith("GW_DRAFT_CARD_TEXTS_"):
                draft_id = cid.replace("GW_DRAFT_CARD_TEXTS_", "")
                return await inter.response.send_modal(DraftCardTextsModal(draft_id))

            if cid.startswith("GW_DRAFT_CARD_THUMBURL_"):
                draft_id = cid.replace("GW_DRAFT_CARD_THUMBURL_", "")
                return await inter.response.send_modal(DraftCardThumbUrlModal(draft_id))

            if cid.startswith("GW_DRAFT_CARD_") and cid.count("_") == 3:
                # Ex: GW_DRAFT_CARD_<id>
                draft_id = cid.replace("GW_DRAFT_CARD_", "")
                return await inter.response.edit_message(components=ObterPainelCardDraft(inter, draft_id))

            if cid.startswith("GW_DRAFT_CARD_TOGGLE_"):
                # handled by explicit patterns below (kept here for readability)
                pass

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

            # Draft card toggles
            if cid.startswith("GW_DRAFT_CARD_TOGGLE_DESC_"):
                draft_id = cid.replace("GW_DRAFT_CARD_TOGGLE_DESC_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                card = _resolve_card_settings(draft)
                card["show_description"] = not bool(card.get("show_description", True))
                draft["card"] = card
                drafts[draft_id] = draft
                _save_drafts(drafts)
                return await inter.response.edit_message(components=ObterPainelCardDraft(inter, draft_id))

            if cid.startswith("GW_DRAFT_CARD_TOGGLE_RULES_"):
                draft_id = cid.replace("GW_DRAFT_CARD_TOGGLE_RULES_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                card = _resolve_card_settings(draft)
                card["show_rules"] = not bool(card.get("show_rules", False))
                draft["card"] = card
                drafts[draft_id] = draft
                _save_drafts(drafts)
                return await inter.response.edit_message(components=ObterPainelCardDraft(inter, draft_id))

            if cid.startswith("GW_DRAFT_CARD_TOGGLE_HOST_"):
                draft_id = cid.replace("GW_DRAFT_CARD_TOGGLE_HOST_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                card = _resolve_card_settings(draft)
                card["show_host"] = not bool(card.get("show_host", True))
                draft["card"] = card
                drafts[draft_id] = draft
                _save_drafts(drafts)
                return await inter.response.edit_message(components=ObterPainelCardDraft(inter, draft_id))

            if cid.startswith("GW_DRAFT_CARD_TOGGLE_BONUS_"):
                draft_id = cid.replace("GW_DRAFT_CARD_TOGGLE_BONUS_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                card = _resolve_card_settings(draft)
                card["show_bonus_roles"] = not bool(card.get("show_bonus_roles", False))
                draft["card"] = card
                drafts[draft_id] = draft
                _save_drafts(drafts)
                return await inter.response.edit_message(components=ObterPainelCardDraft(inter, draft_id))

            if cid.startswith("GW_DRAFT_CARD_TOGGLE_ENTRIES_"):
                draft_id = cid.replace("GW_DRAFT_CARD_TOGGLE_ENTRIES_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                card = _resolve_card_settings(draft)
                card["show_entries"] = not bool(card.get("show_entries", True))
                draft["card"] = card
                drafts[draft_id] = draft
                _save_drafts(drafts)
                return await inter.response.edit_message(components=ObterPainelCardDraft(inter, draft_id))

            if cid.startswith("GW_DRAFT_CARD_TOGGLE_TOTAL_"):
                draft_id = cid.replace("GW_DRAFT_CARD_TOGGLE_TOTAL_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                card = _resolve_card_settings(draft)
                card["show_total_entries"] = not bool(card.get("show_total_entries", True))
                draft["card"] = card
                drafts[draft_id] = draft
                _save_drafts(drafts)
                return await inter.response.edit_message(components=ObterPainelCardDraft(inter, draft_id))

            if cid.startswith("GW_DRAFT_CARD_TOGGLE_STATUS_"):
                draft_id = cid.replace("GW_DRAFT_CARD_TOGGLE_STATUS_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                card = _resolve_card_settings(draft)
                card["show_status"] = not bool(card.get("show_status", True))
                draft["card"] = card
                drafts[draft_id] = draft
                _save_drafts(drafts)
                return await inter.response.edit_message(components=ObterPainelCardDraft(inter, draft_id))

            if cid.startswith("GW_DRAFT_CARD_TOGGLE_END_"):
                draft_id = cid.replace("GW_DRAFT_CARD_TOGGLE_END_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                card = _resolve_card_settings(draft)
                card["show_end_time"] = not bool(card.get("show_end_time", True))
                draft["card"] = card
                drafts[draft_id] = draft
                _save_drafts(drafts)
                return await inter.response.edit_message(components=ObterPainelCardDraft(inter, draft_id))

            if cid.startswith("GW_DRAFT_CARD_TOGGLE_INFO_"):
                draft_id = cid.replace("GW_DRAFT_CARD_TOGGLE_INFO_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                card = _resolve_card_settings(draft)
                card["info_enabled"] = not bool(card.get("info_enabled", True))
                draft["card"] = card
                drafts[draft_id] = draft
                _save_drafts(drafts)
                return await inter.response.edit_message(components=ObterPainelCardDraft(inter, draft_id))

            if cid.startswith("GW_DRAFT_CARD_TOGGLE_LEAVE_"):
                draft_id = cid.replace("GW_DRAFT_CARD_TOGGLE_LEAVE_", "")
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                card = _resolve_card_settings(draft)
                card["leave_enabled"] = not bool(card.get("leave_enabled", True))
                draft["card"] = card
                drafts[draft_id] = draft
                _save_drafts(drafts)
                return await inter.response.edit_message(components=ObterPainelCardDraft(inter, draft_id))

            # Config modals/panels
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

            if cid == "GW_CFG_UPDATE_MSG":
                cfg = _get_config()
                defaults = cfg.get("defaults", {})
                defaults["update_message"] = not bool(defaults.get("update_message", True))
                cfg["defaults"] = defaults
                _save_config(cfg)
                return await inter.response.edit_message(components=ObterPainelConfig(inter))

            if cid == "GW_CFG_CAP_MAX":
                cfg = _get_config()
                defaults = cfg.get("defaults", {})
                defaults["cap_entries_to_max"] = not bool(defaults.get("cap_entries_to_max", False))
                cfg["defaults"] = defaults
                _save_config(cfg)
                return await inter.response.edit_message(components=ObterPainelConfig(inter))

            if cid == "GW_CFG_BONUS":
                return await inter.response.edit_message(components=ObterPainelConfigBonusRoles(inter))

            if cid == "GW_CFG_BONUS_CLEAR":
                cfg = _get_config()
                defaults = cfg.get("defaults", {})
                defaults["bonus_roles"] = {}
                cfg["defaults"] = defaults
                _save_config(cfg)
                return await inter.response.edit_message(components=ObterPainelConfigBonusRoles(inter))

            if cid == "GW_CFG_CARD":
                return await inter.response.edit_message(components=ObterPainelConfigCard(inter))

            if cid == "GW_CFG_CARD_TEXTS":
                return await inter.response.send_modal(ConfigCardTextsModal())

            if cid == "GW_CFG_CARD_THUMBURL":
                return await inter.response.send_modal(ConfigCardThumbUrlModal())

            if cid.startswith("GW_CFG_CARD_TOGGLE_"):
                cfg = _get_config()
                defaults = cfg.get("defaults", {})
                card = defaults.get("card", _default_card_config())
                if not isinstance(card, dict):
                    card = _default_card_config()
                card = _deep_fill(_default_card_config(), dict(card))

                if cid == "GW_CFG_CARD_TOGGLE_DESC":
                    card["show_description"] = not bool(card.get("show_description", True))
                elif cid == "GW_CFG_CARD_TOGGLE_RULES":
                    card["show_rules"] = not bool(card.get("show_rules", False))
                elif cid == "GW_CFG_CARD_TOGGLE_HOST":
                    card["show_host"] = not bool(card.get("show_host", True))
                elif cid == "GW_CFG_CARD_TOGGLE_BONUS":
                    card["show_bonus_roles"] = not bool(card.get("show_bonus_roles", False))
                elif cid == "GW_CFG_CARD_TOGGLE_ENTRIES":
                    card["show_entries"] = not bool(card.get("show_entries", True))
                elif cid == "GW_CFG_CARD_TOGGLE_TOTAL":
                    card["show_total_entries"] = not bool(card.get("show_total_entries", True))
                elif cid == "GW_CFG_CARD_TOGGLE_STATUS":
                    card["show_status"] = not bool(card.get("show_status", True))
                elif cid == "GW_CFG_CARD_TOGGLE_END":
                    card["show_end_time"] = not bool(card.get("show_end_time", True))
                elif cid == "GW_CFG_CARD_TOGGLE_INFO":
                    card["info_enabled"] = not bool(card.get("info_enabled", True))
                elif cid == "GW_CFG_CARD_TOGGLE_LEAVE":
                    card["leave_enabled"] = not bool(card.get("leave_enabled", True))

                defaults["card"] = card
                cfg["defaults"] = defaults
                _save_config(cfg)
                return await inter.response.edit_message(components=ObterPainelConfigCard(inter))

            # Giveaway actions
            if cid.startswith("GW_EXPORT_"):
                giveaway_id = cid.replace("GW_EXPORT_", "")
                giveaways = _load_giveaways()
                giveaway = giveaways.get(giveaway_id)
                if not isinstance(giveaway, dict):
                    return await inter.response.send_message(_fmt_emotes("{negativo} Sorteio nao encontrado."), ephemeral=True)  # noqa: F403
                text = self._participants_text(giveaway_id, giveaway, inter.guild)
                fp = io.BytesIO(text.encode("utf-8"))
                file = disnake.File(fp=fp, filename=f"participantes_{giveaway_id}.txt")
                return await inter.response.send_message(content="Arquivo gerado.", file=file, ephemeral=True)

            if cid.startswith("GW_REFRESH_"):
                giveaway_id = cid.replace("GW_REFRESH_", "")
                giveaways = _load_giveaways()
                giveaway = giveaways.get(giveaway_id)
                if not isinstance(giveaway, dict):
                    return await inter.response.send_message(_fmt_emotes("{negativo} Sorteio nao encontrado."), ephemeral=True)  # noqa: F403
                await self._update_public_message(giveaway_id, giveaway)
                return await inter.response.send_message(_fmt_emotes("{positivo} Mensagem atualizada."), ephemeral=True)  # noqa: F403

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
                return await inter.response.send_message(_fmt_emotes("{negativo} Faltam permissoes."), ephemeral=True)  # noqa: F403

            if cid == "GW_SELECT_GIVEAWAY":
                value = inter.values[0]
                if value == "__none__":
                    return await inter.response.send_message(_fmt_emotes("{negativo} Nenhum sorteio disponivel."), ephemeral=True)  # noqa: F403
                giveaways = _load_giveaways()
                giveaway = giveaways.get(value)
                if not isinstance(giveaway, dict):
                    return await self._flash_error(inter, "Sorteio nao encontrado.", lambda: ObterPainelLista(inter))
                await inter.response.edit_message(components=_loading_components(inter, "Carregando sorteio..."))
                return await inter.edit_original_message(components=ObterPainelDetalhe(inter, value))

            if cid == "GW_SELECT_DRAFT":
                value = inter.values[0]
                if value == "__none__":
                    return await inter.response.send_message(_fmt_emotes("{negativo} Nenhum rascunho disponivel."), ephemeral=True)  # noqa: F403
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

            if cid == "GW_CFG_BONUS_ROLE":
                role_id = inter.values[0]
                return await inter.response.send_modal(BonusRoleConfigModal(role_id))

            if cid == "GW_CFG_CARD_LAYOUT_SELECT":
                value = inter.values[0]
                cfg = _get_config()
                defaults = cfg.get("defaults", {})
                card = defaults.get("card", _default_card_config())
                if not isinstance(card, dict):
                    card = _default_card_config()
                card = _deep_fill(_default_card_config(), dict(card))
                card["layout"] = value
                defaults["card"] = card
                cfg["defaults"] = defaults
                _save_config(cfg)
                await inter.response.defer()
                return await inter.edit_original_message(components=ObterPainelConfigCard(inter))

            if cid == "GW_CFG_CARD_THUMBMODE_SELECT":
                value = inter.values[0]
                cfg = _get_config()
                defaults = cfg.get("defaults", {})
                card = defaults.get("card", _default_card_config())
                if not isinstance(card, dict):
                    card = _default_card_config()
                card = _deep_fill(_default_card_config(), dict(card))
                card["thumbnail_mode"] = value
                defaults["card"] = card
                cfg["defaults"] = defaults
                _save_config(cfg)
                await inter.response.defer()
                return await inter.edit_original_message(components=ObterPainelConfigCard(inter))

            if cid.startswith("GW_DRAFT_CARD_LAYOUT_SELECT_"):
                draft_id = cid.replace("GW_DRAFT_CARD_LAYOUT_SELECT_", "")
                value = inter.values[0]
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                card = _resolve_card_settings(draft)
                card["layout"] = value
                draft["card"] = card
                drafts[draft_id] = draft
                _save_drafts(drafts)
                await inter.response.defer()
                return await inter.edit_original_message(components=ObterPainelCardDraft(inter, draft_id))

            if cid.startswith("GW_DRAFT_CARD_THUMBMODE_SELECT_"):
                draft_id = cid.replace("GW_DRAFT_CARD_THUMBMODE_SELECT_", "")
                value = inter.values[0]
                drafts = _load_drafts()
                draft = drafts.get(draft_id)
                if not isinstance(draft, dict):
                    return await self._flash_error(inter, "Rascunho nao encontrado.", lambda: ObterPainelPrincipal(inter))
                card = _resolve_card_settings(draft)
                card["thumbnail_mode"] = value
                draft["card"] = card
                drafts[draft_id] = draft
                _save_drafts(drafts)
                await inter.response.defer()
                return await inter.edit_original_message(components=ObterPainelCardDraft(inter, draft_id))


def setup(bot: commands.Bot):
    bot.add_cog(GiveawaysCommand(bot))
