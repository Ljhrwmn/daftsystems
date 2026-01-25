from __future__ import annotations

import asyncio
import json
import os
import re
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import disnake
from disnake import ui
from disnake.ext import commands, tasks

from Functions.CarregarEmojis import *  # noqa: F403
from Functions.Auditoria import audit_context, audit_write_json
from Functions.VerificarPerms import avaliar_permissao, tem_qualquer_permissao, verificar_acesso_sistema


_CONFIG_PATH = "Database/Tickets/compras_config.json"
_STATE_PATH = "Database/Tickets/compras_state.json"
_OPEN_TICKETS_PATH = "Database/Tickets/ticketsAbertos.json"
_TICKET_DB_PATH = "Database/Tickets/ticket.json"
_HISTORICOS_PATH = "Database/Vendas/historicos.json"
_PRODUTOS_PATH = "Database/Vendas/produtos.json"
_CARGOS_PATH = "Database/Server/cargos.json"
_CANAIS_PATH = "Database/Server/canais.json"

_CUSTOM_SELECT_PREFIX = "TicketCompraSelecionar_"
_CUSTOM_SKIP_PREFIX = "TicketCompraIgnorar_"

_PANEL_OPEN_ID = "VendasTicketCompras_Painel"
_PANEL_EXPAND_ID = "VendasTicketCompras_Expand"
_PANEL_BACK_ID = "VendasTicketCompras_Voltar"
_PANEL_TOGGLE_ENABLED = "VendasTicketCompras_ToggleEnabled"
_PANEL_EDIT_WINDOW = "VendasTicketCompras_EditWindow"
_PANEL_TOGGLE_AUTORENAME = "VendasTicketCompras_ToggleAutoRename"
_PANEL_TOGGLE_SEND_EMPTY = "VendasTicketCompras_ToggleSendEmpty"
_PANEL_EDIT_RENAME = "VendasTicketCompras_EditRename"
_PANEL_EDIT_TEXTS_A = "VendasTicketCompras_EditTextsA"
_PANEL_EDIT_TEXTS_B = "VendasTicketCompras_EditTextsB"
_PANEL_EDIT_TEXTS_C = "VendasTicketCompras_EditTextsC"
_PANEL_EDIT_CATEGORIES = "VendasTicketCompras_EditCategories"
_PANEL_TOGGLE_AUTO_OPEN = "VendasTicketCompras_ToggleAutoOpen"
_PANEL_TOGGLE_AUTO_OPEN_FORM = "VendasTicketCompras_ToggleAutoOpenForm"
_PANEL_EDIT_AUTO_OPEN = "VendasTicketCompras_EditAutoOpen"
_PANEL_TOGGLE_LOG = "VendasTicketCompras_ToggleLog"
_PANEL_TOGGLE_LOG_CHANNEL = "VendasTicketCompras_ToggleLogChannel"
_PANEL_SHOW_HELP = "VendasTicketCompras_Help"
_PANEL_HIDE_HELP = "VendasTicketCompras_HideHelp"
_PANEL_SHOW_FILTERS = "VendasTicketCompras_ShowFilters"
_PANEL_HIDE_FILTERS = "VendasTicketCompras_HideFilters"

_TICKET_ADMIN_SCOPES = [
    "ticket.panel",
    "ticket.tickets",
    "ticket.config",
    "ticket.categorias",
    "ticket.permissoes",
    "ticket.mensagens",
    "ticket.auto_close",
    "ticket.canal",
    "ticket.sync",
]

_DEFAULT_CONFIG: Dict[str, Any] = {
    "enabled": True,
    "window_hours": 24,
    "max_results": 5,
    "prompt_max_age_minutes": 30,
    "send_when_empty": False,
    "auto_rename": True,
    "categorias_apenas": [],
    "categorias_ignorar": [],
    "texts": {
        "title": "Compras encontradas",
        "subtitle": "Encontramos {count} compra(s) feita(s) por voce.",
        "helper": "Caso este ticket nao seja sobre um produto adquirido, clique em \"{skip_label}\".",
        "select_placeholder": "Selecione uma das suas ultimas compras",
        "skip_label": "Nao e sobre um produto adquirido",
        "empty": "Nenhuma compra recente encontrada neste periodo.",
        "selected_title": "Pedido selecionado",
        "selected_intro": "Ticket para tratar sobre o produto {produto}.",
        "selected_purchase_of": "Confira abaixo os detalhes da compra do {usuario}:",
        "selected_detail_title": "Detalhes",
        "selected_stats_title": "Estatisticas",
        "selected_footer": "Forneca as informacoes necessarias e aguarde a equipe.",
        "ignored_title": "Ticket sem produto adquirido",
        "ignored_body": "Voce indicou que este ticket nao e sobre uma compra recente.",
    },
    "rename": {
        "thread_template": "{produto} - {usuario}",
        "channel_template": "{produto}-{usuario}",
    },
    "auto_open": {
        "enabled": True,
        "ticket_id": "",
        "categoria_id": "",
        "allow_form_skip": False,
    },
    "log": {
        "enabled": False,
        "use_ticket_logs_channel": True,
    },
}

_DEFAULT_STATE: Dict[str, Any] = {
    "version": 1,
    "entries": {},
}


def _read_json(path: str, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return default


def _write_json(path: str, payload: Any) -> None:
    def _writer(dest: str, data: Any) -> None:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        temp_path = f"{dest}.tmp"
        with open(temp_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=4, ensure_ascii=True)
        try:
            os.replace(temp_path, dest)
        except Exception:
            with open(dest, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=4, ensure_ascii=True)
            try:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except Exception:
                pass

    audit_write_json(path, payload, writer=_writer)


def _merge_dict(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_dict(merged[key], value)
        else:
            merged[key] = value
    return merged


def _load_config() -> Dict[str, Any]:
    data = _read_json(_CONFIG_PATH, {})
    if not isinstance(data, dict):
        data = {}
    merged = _merge_dict(_DEFAULT_CONFIG, data)
    if merged != data:
        _write_json(_CONFIG_PATH, merged)
    return merged


def _load_state() -> Dict[str, Any]:
    data = _read_json(_STATE_PATH, {})
    if not isinstance(data, dict):
        data = {}
    merged = _merge_dict(_DEFAULT_STATE, data)
    if merged != data:
        _write_json(_STATE_PATH, merged)
    return merged


def _format_currency(value: Any) -> str:
    try:
        value = float(value)
    except Exception:
        value = 0.0
    return f"R${value:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _parse_timestamp(raw: Any) -> Optional[datetime]:
    if not raw:
        return None
    text = str(raw).strip()
    for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except Exception:
            continue
    return None


def _render_template(text: str, **values: Any) -> str:
    if not text:
        return ""
    rendered = str(text)
    for key, value in values.items():
        rendered = rendered.replace(f"{{{key}}}", str(value))
    return rendered.strip()


def _sanitize_channel_name(text: str) -> str:
    base = re.sub(r"[\n\r\t]+", " ", text or "").strip().lower()
    base = re.sub(r"[^a-z0-9-]+", "-", base)
    base = re.sub(r"-{2,}", "-", base).strip("-")
    return (base or "ticket")[:100]


def _section_with_thumb(text: str, inter_or_guild: Any, *, thumb_url: str = "") -> ui.UIComponent:
    url = str(thumb_url or "").strip()
    if not url:
        guild = inter_or_guild if isinstance(inter_or_guild, disnake.Guild) else getattr(inter_or_guild, "guild", None)
        if guild and getattr(guild, "icon", None):
            url = guild.icon.url
    if url:
        return ui.Section(ui.TextDisplay(text), accessory=ui.Thumbnail(url))
    return ui.TextDisplay(text)


def _error_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [ui.Container(_section_with_thumb(f"{negativo} **{text}**", inter_or_guild))]  # noqa: F403


def _loading_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [ui.Container(_section_with_thumb(f"{carregarAnimado} **{text}**", inter_or_guild))]  # noqa: F403


def _bool_label(flag: bool, *, yes: str = "Sim", no: str = "Nao") -> str:
    return yes if flag else no


def _status_label(flag: bool) -> str:
    return "Ativo" if flag else "Desativado"


def _safe_int(value: Any, default: int, *, min_value: Optional[int] = None, max_value: Optional[int] = None) -> int:
    try:
        parsed = int(str(value).strip())
    except Exception:
        return default
    if min_value is not None:
        parsed = max(min_value, parsed)
    if max_value is not None:
        parsed = min(max_value, parsed)
    return parsed


def _safe_float(value: Any, default: float, *, min_value: Optional[float] = None, max_value: Optional[float] = None) -> float:
    try:
        parsed = float(str(value).strip().replace(",", "."))
    except Exception:
        return default
    if min_value is not None:
        parsed = max(min_value, parsed)
    if max_value is not None:
        parsed = min(max_value, parsed)
    return parsed


def _parse_id_list(raw: Any) -> List[str]:
    if not raw:
        return []
    parts = re.split(r"[\\s,;]+", str(raw).strip())
    seen: List[str] = []
    for part in parts:
        if not part:
            continue
        if part.isdigit() and part not in seen:
            seen.append(part)
    return seen


def _format_id_list(ids: List[Any], empty_label: str) -> str:
    if not ids:
        return empty_label
    values = [str(item) for item in ids if str(item).strip()]
    if not values:
        return empty_label
    shown = values[:4]
    extra = f" (+{len(values) - 4})" if len(values) > 4 else ""
    return f"{', '.join(shown)}{extra}"


def _get_text_value(cfg: Dict[str, Any], key: str) -> str:
    texts = cfg.get("texts", {}) if isinstance(cfg.get("texts"), dict) else {}
    default = _DEFAULT_CONFIG["texts"].get(key, "")
    value = texts.get(key, default)
    return str(value) if value is not None else ""


async def _v2_edit_response(inter: Any, components: Optional[List[ui.UIComponent]]) -> None:
    await inter.response.edit_message(embeds=[], components=components)


async def _v2_edit_original(inter: Any, components: Optional[List[ui.UIComponent]]) -> None:
    await inter.edit_original_message(embeds=[], components=components)

def _load_ticket_db() -> Dict[str, Any]:
    data = _read_json(_TICKET_DB_PATH, {})
    return data if isinstance(data, dict) else {}


def _load_support_role_id() -> Optional[int]:
    cargos = _read_json(_CARGOS_PATH, {})
    if not isinstance(cargos, dict):
        return None
    try:
        return int(cargos.get("suporte"))
    except Exception:
        return None


def _is_admin(member: disnake.Member) -> bool:
    if tem_qualquer_permissao(member.id, _TICKET_ADMIN_SCOPES):
        return True
    try:
        return bool(member.guild_permissions.administrator)
    except Exception:
        return False


def _has_any_role(member: disnake.Member, role_ids: List[str]) -> bool:
    ids = set(str(rid) for rid in role_ids if rid)
    for role in getattr(member, "roles", []):
        if str(role.id) in ids:
            return True
    return False


def _is_staff(member: disnake.Member, ticket_cfg: Dict[str, Any]) -> bool:
    if _is_admin(member):
        return True
    perm = ticket_cfg.get("config", {}) if isinstance(ticket_cfg.get("config"), dict) else {}
    perm = perm.get("permissoes", {}) if isinstance(perm.get("permissoes"), dict) else {}
    staff_roles = perm.get("staff_roles", []) if isinstance(perm.get("staff_roles"), list) else []
    if staff_roles and _has_any_role(member, [str(r) for r in staff_roles]):
        return True
    support_id = _load_support_role_id()
    if support_id and _has_any_role(member, [str(support_id)]):
        return True
    return False


def _collect_recent_purchases(
    *,
    user_id: int,
    window_hours: float,
    max_results: int,
) -> Tuple[List[Dict[str, Any]], int]:
    historicos = _read_json(_HISTORICOS_PATH, {})
    if not isinstance(historicos, dict):
        historicos = {}
    produtos = _read_json(_PRODUTOS_PATH, {})
    if not isinstance(produtos, dict):
        produtos = {}

    now = datetime.now()
    cutoff = now - timedelta(seconds=float(window_hours) * 3600.0)

    matches: List[Dict[str, Any]] = []
    for order_id, record in historicos.items():
        if not isinstance(record, dict):
            continue
        server = record.get("server", {})
        if not isinstance(server, dict):
            continue
        if str(server.get("usuario")) != str(user_id):
            continue
        info = record.get("info", {})
        if not isinstance(info, dict):
            continue
        ts = _parse_timestamp(info.get("timestamp"))
        if not ts or ts < cutoff:
            continue

        produto_id = str(record.get("produtoID") or "")
        campo_id = str(record.get("campoID") or "")
        produto_data = produtos.get(produto_id, {}) if isinstance(produtos.get(produto_id), dict) else {}
        campos = produto_data.get("campos", {}) if isinstance(produto_data.get("campos"), dict) else {}
        campo_data = campos.get(campo_id, {}) if isinstance(campos.get(campo_id), dict) else {}

        produto_nome = str(produto_data.get("nome") or "Produto")
        campo_nome = str(campo_data.get("nome") or "Campo")
        valor = info.get("valorFinal", 0)
        quantidade = info.get("quantidade", 1)

        matches.append(
            {
                "id": str(order_id),
                "produto_id": produto_id,
                "campo_id": campo_id,
                "produto_nome": produto_nome,
                "campo_nome": campo_nome,
                "valor": valor,
                "quantidade": quantidade,
                "timestamp": ts,
            }
        )

    matches.sort(key=lambda item: item["timestamp"], reverse=True)
    total = len(matches)
    limit = max(0, min(int(max_results), 25))
    return matches[:limit], total


def _format_purchase_option(item: Dict[str, Any]) -> disnake.SelectOption:
    produto = item.get("produto_nome", "Produto")
    campo = item.get("campo_nome", "Campo")
    label = f"{produto} - {campo}".strip()
    label = label[:100] or f"Pedido {item.get('id', '')}"[:100]
    ts: datetime = item["timestamp"]
    desc = f"{ts.strftime('%d/%m %H:%M')} | {_format_currency(item.get('valor'))}"
    return disnake.SelectOption(
        label=label[:100],
        value=str(item.get("id", ""))[:100],
        description=desc[:100],
        emoji=recibo,  # noqa: F403
    )


def _build_prompt_components(
    *,
    cfg: Dict[str, Any],
    purchases: List[Dict[str, Any]],
    total: int,
    open_id: str,
    guild: disnake.Guild,
    user: Optional[disnake.Member],
) -> List[ui.UIComponent]:
    texts = cfg.get("texts", {})
    skip_label = str(texts.get("skip_label", _DEFAULT_CONFIG["texts"]["skip_label"]))
    title = str(texts.get("title", _DEFAULT_CONFIG["texts"]["title"]))
    subtitle = str(texts.get("subtitle", _DEFAULT_CONFIG["texts"]["subtitle"]))
    helper = str(texts.get("helper", _DEFAULT_CONFIG["texts"]["helper"]))
    empty_text = str(texts.get("empty", _DEFAULT_CONFIG["texts"]["empty"]))
    placeholder = str(texts.get("select_placeholder", _DEFAULT_CONFIG["texts"]["select_placeholder"]))

    subtitle = subtitle.format(count=total, showing=len(purchases))
    helper = helper.format(skip_label=skip_label)

    header_lines = [f"**{title}**", f"- {subtitle}"]
    if helper:
        header_lines.append(f"- {helper}")
    header = "\n".join(header_lines)

    thumb = ""
    if user and getattr(user, "display_avatar", None):
        thumb = user.display_avatar.url

    children: List[ui.UIComponent] = [
        _section_with_thumb(header, guild, thumb_url=thumb),
        ui.Separator(),
    ]

    if purchases:
        options = [_format_purchase_option(item) for item in purchases]
        select = ui.StringSelect(
            placeholder=placeholder[:100],
            custom_id=f"{_CUSTOM_SELECT_PREFIX}{open_id}",
            options=options,
            min_values=1,
            max_values=1,
        )
        children.append(ui.ActionRow(select))
    else:
        children.append(ui.TextDisplay(empty_text))

    children.append(
        ui.ActionRow(
            ui.Button(
                label=skip_label[:80],
                style=disnake.ButtonStyle.secondary,
                custom_id=f"{_CUSTOM_SKIP_PREFIX}{open_id}",
            )
        )
    )

    return [ui.Container(*children)]


def _build_selected_components(
    *,
    cfg: Dict[str, Any],
    purchase: Dict[str, Any],
    user: disnake.Member,
) -> List[ui.UIComponent]:
    texts = cfg.get("texts", {})
    title = str(texts.get("selected_title", _DEFAULT_CONFIG["texts"]["selected_title"]))
    intro = str(texts.get("selected_intro", _DEFAULT_CONFIG["texts"]["selected_intro"]))
    purchase_of = str(texts.get("selected_purchase_of", _DEFAULT_CONFIG["texts"]["selected_purchase_of"]))
    detail_title = str(texts.get("selected_detail_title", _DEFAULT_CONFIG["texts"]["selected_detail_title"]))
    stats_title = str(texts.get("selected_stats_title", _DEFAULT_CONFIG["texts"]["selected_stats_title"]))
    footer = str(texts.get("selected_footer", _DEFAULT_CONFIG["texts"]["selected_footer"]))

    produto_nome = purchase.get("produto_nome", "Produto")
    valor = _format_currency(purchase.get("valor"))
    ts: datetime = purchase["timestamp"]
    ts_text = f"<t:{int(ts.timestamp())}:F>"

    intro = intro.format(produto=produto_nome)
    purchase_of = purchase_of.format(usuario=user.mention)

    header = f"**{title}**\n{intro}\n{purchase_of}"
    details = (
        f"**{detail_title}**\n"
        f"Produto: `{produto_nome}`\n"
        f"Valor: `{valor}`\n"
        f"Data da compra: {ts_text}"
    )
    stats = f"**{stats_title}**\nID do Pedido: `{purchase.get('id', '')}`"

    parts: List[ui.UIComponent] = [
        _section_with_thumb(header, user, thumb_url=user.display_avatar.url),
        ui.Separator(),
        ui.TextDisplay(details),
        ui.TextDisplay(stats),
    ]
    if footer:
        parts.append(ui.TextDisplay(f"-# {footer}"))
    return [ui.Container(*parts)]


def _build_ignored_components(*, cfg: Dict[str, Any], user: disnake.Member) -> List[ui.UIComponent]:
    texts = cfg.get("texts", {})
    title = str(texts.get("ignored_title", _DEFAULT_CONFIG["texts"]["ignored_title"]))
    body = str(texts.get("ignored_body", _DEFAULT_CONFIG["texts"]["ignored_body"]))
    header = f"**{title}**\n{body}"
    return [ui.Container(_section_with_thumb(header, user, thumb_url=user.display_avatar.url))]


def _build_log_components(
    *,
    guild: disnake.Guild,
    user: disnake.Member,
    purchase: Dict[str, Any],
    record: Dict[str, Any],
) -> List[ui.UIComponent]:
    produto_nome = purchase.get("produto_nome", "Produto")
    campo_nome = purchase.get("campo_nome", "Campo")
    valor = _format_currency(purchase.get("valor"))
    ts: datetime = purchase["timestamp"]
    ts_text = f"<t:{int(ts.timestamp())}:F>"
    title = "Ticket vinculado a compra"
    body = (
        f"**{title}**\n"
        f"Usuario: {user.mention}\n"
        f"Produto: `{produto_nome} - {campo_nome}`\n"
        f"Valor: `{valor}`\n"
        f"Data da compra: {ts_text}\n"
        f"ID do Pedido: `{purchase.get('id', '')}`\n"
        f"Canal: <#{record.get('channel_id')}>"
    )
    return [ui.Container(_section_with_thumb(body, guild))]


class _ConfigModal(disnake.ui.Modal):
    def __init__(
        self,
        *,
        title: str,
        components: List[ui.TextInput],
        on_submit,
    ):
        super().__init__(title=title, components=components)
        self._on_submit = on_submit

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket_compras", extra={"modal": "ConfigModal"}):
            await self._on_submit(inter)


class TicketCompras(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._state = _load_state()
        self._state_lock = asyncio.Lock()
        self._help_open_messages: set[int] = set()
        self._filters_open_messages: set[int] = set()
        self._vendas_patched = False
        self._ensure_vendas_patch()
        self._poll_open_tickets.start()

    def cog_unload(self) -> None:
        self._poll_open_tickets.cancel()

    def _ensure_vendas_patch(self) -> None:
        try:
            from Commands.Admin.Plugins import Vendas as VendasPlugin
        except Exception:
            return
        if getattr(VendasPlugin, "_ticketcompras_integrated", False):
            self._vendas_patched = True
            return
        if getattr(VendasPlugin, "_ticketcompras_patched", False):
            self._vendas_patched = True
            return
        original = getattr(VendasPlugin, "ObterPainelPrincipal", None)
        if not callable(original):
            return

        def wrapped(inter: disnake.MessageInteraction):
            base = original(inter)
            if not isinstance(base, list):
                base = []
            base = list(base)
            base.append(self._build_vendas_compras_entry(inter, _load_config()))
            return base

        VendasPlugin.ObterPainelPrincipal = wrapped
        VendasPlugin._ticketcompras_patched = True
        VendasPlugin._ticketcompras_original_painel = original
        self._vendas_patched = True


    def _panel_access_state(self, inter: disnake.MessageInteraction) -> Dict[str, Any]:
        vendas_ok, vendas_reason = verificar_acesso_sistema(inter.user.id, "vendas")
        ticket_ok, ticket_reason = verificar_acesso_sistema(inter.user.id, "ticket")
        perms_ok, perms_reason = avaliar_permissao(inter.user.id, "vendas.config")
        return {
            "vendas_ok": vendas_ok,
            "vendas_reason": vendas_reason,
            "ticket_ok": ticket_ok,
            "ticket_reason": ticket_reason,
            "perms_ok": perms_ok,
            "perms_reason": perms_reason,
        }

    async def _require_config_access(self, inter: disnake.MessageInteraction) -> bool:
        ok, reason = verificar_acesso_sistema(inter.user.id, "vendas")
        if not ok:
            await self._send_ephemeral_error(inter, reason or "Sistema de vendas bloqueado.")
            return False
        ok, reason = verificar_acesso_sistema(inter.user.id, "ticket")
        if not ok:
            await self._send_ephemeral_error(inter, reason or "Sistema de ticket bloqueado.")
            return False
        ok, reason = avaliar_permissao(inter.user.id, "vendas.config")
        if not ok:
            await self._send_ephemeral_error(inter, reason or "Faltam permissoes.")
            return False
        return True

    def _build_vendas_compras_entry(self, inter: disnake.MessageInteraction, cfg: Dict[str, Any]) -> ui.UIComponent:
        access = self._panel_access_state(inter)
        enabled = bool(cfg.get("enabled", True))
        window_hours = _safe_float(cfg.get("window_hours", 24), 24.0, min_value=1.0)
        max_results = _safe_int(cfg.get("max_results", 5), 5, min_value=1, max_value=25)

        header = (
            "**Compras em Tickets**\n"
            "-# Detecta compras recentes e sugere o produto no ticket."
        )
        status_line = f"{ligado if enabled else desligado} **Status:** `{_status_label(enabled)}`"  # noqa: F403
        detail_line = f"{clock} **Janela:** `{window_hours}h` - {caixa} **Max:** `{max_results}`"  # noqa: F403

        extra_lines: List[str] = []
        if not access["ticket_ok"]:
            extra_lines.append(f"{negativo} {access['ticket_reason'] or 'Sistema de ticket bloqueado.'}")  # noqa: F403
        if not access["vendas_ok"]:
            extra_lines.append(f"{negativo} {access['vendas_reason'] or 'Sistema de vendas bloqueado.'}")  # noqa: F403
        if access["ticket_ok"] and access["vendas_ok"] and not access["perms_ok"]:
            extra_lines.append(f"{negativo} Sem permissao em `vendas.config`.")  # noqa: F403

        details = "\n".join([status_line, detail_line] + extra_lines)
        disabled = not (access["ticket_ok"] and access["vendas_ok"] and access["perms_ok"])

        return ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(details),
            ui.ActionRow(
                ui.Button(
                    label="Configurar compras no ticket",
                    emoji=recibo,  # noqa: F403
                    style=disnake.ButtonStyle.primary,
                    custom_id=_PANEL_OPEN_ID,
                    disabled=disabled,
                ),
                ui.Button(
                    label="Ocultar",
                    emoji=voltar,  # noqa: F403
                    style=disnake.ButtonStyle.secondary,
                    custom_id=_PANEL_BACK_ID,
                ),
            ),
        )

    def _build_vendas_panel(self, inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        components: List[ui.UIComponent] = []
        try:
            from Commands.Admin.Plugins import Vendas as VendasPlugin

            base = VendasPlugin.ObterPainelPrincipal(inter)
            if isinstance(base, list):
                components.extend(base)
        except Exception:
            components.append(ui.Container(_section_with_thumb("**Painel de vendas indisponivel.**", inter)))
        return components

    def _build_ticketcompras_panel(self, inter: disnake.MessageInteraction, cfg: Dict[str, Any]) -> List[ui.UIComponent]:
        if self._is_filters_open(inter):
            return self._build_filters_panel(inter, cfg)
        return self._build_config_panel(inter, cfg, show_help=self._is_help_open(inter))

    async def _show_vendas_panel(self, inter: disnake.MessageInteraction) -> None:
        self._set_help_open(inter, False)
        self._set_filters_open(inter, False)
        panel = self._build_vendas_panel(inter)
        if inter.response.is_done():
            await inter.edit_original_message(components=panel, embeds=[])
        else:
            await inter.response.edit_message(components=panel, embeds=[])

    async def _overlay_vendas_panel(self, inter: disnake.MessageInteraction) -> None:
        await asyncio.sleep(0.25)
        try:
            if inter.message:
                await inter.message.edit(components=self._build_vendas_panel(inter), embeds=[])
        except Exception:
            pass

    def _build_config_panel(self, inter: disnake.MessageInteraction, cfg: Dict[str, Any], *, show_help: bool = False) -> List[ui.UIComponent]:
        enabled = bool(cfg.get("enabled", True))
        window_hours = _safe_float(cfg.get("window_hours", 24), 24.0, min_value=1.0)
        max_results = _safe_int(cfg.get("max_results", 5), 5, min_value=1, max_value=25)
        prompt_age = _safe_int(cfg.get("prompt_max_age_minutes", 30), 30, min_value=1, max_value=1440)
        auto_rename = bool(cfg.get("auto_rename", True))
        send_empty = bool(cfg.get("send_when_empty", True))
        auto_cfg = cfg.get("auto_open", {}) if isinstance(cfg.get("auto_open"), dict) else {}
        auto_open = bool(auto_cfg.get("enabled", True))
        auto_ticket = str(auto_cfg.get("ticket_id") or "").strip()
        auto_category = str(auto_cfg.get("categoria_id") or "").strip()
        auto_form_skip = bool(auto_cfg.get("allow_form_skip", False))
        target_ticket = auto_ticket or "auto"
        target_category = auto_category or "auto"

        header = "**TicketCompra - Configuracao**\n-# Fluxo de compras recentes dentro do ticket."
        summary = (
            f"{ligado if enabled else desligado} **Status:** `{_status_label(enabled)}`\n"  # noqa: F403
            f"{clock} **Janela de compras:** `{window_hours}h` | {caixa} **Max:** `{max_results}`\n"  # noqa: F403
            f"{clock} **Expira prompt:** `{prompt_age} min`\n"  # noqa: F403
            f"{wand} **Auto renomear:** `{_bool_label(auto_rename)}` | {mensagem} **Mostrar vazio:** `{_bool_label(send_empty)}`\n"  # noqa: F403
            f"{recibo} **Auto abrir:** `{_bool_label(auto_open)}` | {caixa} **Destino:** `{target_ticket}/{target_category}`\n"  # noqa: F403
            f"{fields} **Ignorar formulario:** `{_bool_label(auto_form_skip)}`"  # noqa: F403
        )
        notes = (
            "-# Templates: {produto} {campo} {usuario} {id} {pedido} {ticket} {categoria} {servidor}\n"
            "-# Textos suportam {count} e {showing}."
        )

        toggle_label = "Desativar sistema" if enabled else "Ativar sistema"
        toggle_style = disnake.ButtonStyle.danger if enabled else disnake.ButtonStyle.success

        parts: List[ui.UIComponent] = [
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(summary),
            ui.Separator(),
            ui.TextDisplay(notes),
            ui.ActionRow(
                ui.Button(label=toggle_label, emoji=reload, style=toggle_style, custom_id=_PANEL_TOGGLE_ENABLED),  # noqa: F403
                ui.Button(label="Janela e limites", emoji=clock, style=disnake.ButtonStyle.primary, custom_id=_PANEL_EDIT_WINDOW),  # noqa: F403
                ui.Button(
                    label="Mostrar vazio",
                    emoji=mensagem,
                    style=disnake.ButtonStyle.success if send_empty else disnake.ButtonStyle.danger,
                    custom_id=_PANEL_TOGGLE_SEND_EMPTY,
                ),  # noqa: F403
                ui.Button(
                    label="Auto renomear",
                    emoji=wand,
                    style=disnake.ButtonStyle.success if auto_rename else disnake.ButtonStyle.danger,
                    custom_id=_PANEL_TOGGLE_AUTORENAME,
                ),  # noqa: F403
                ui.Button(
                    label="Instrucoes",
                    emoji=lupa,
                    style=disnake.ButtonStyle.secondary,
                    custom_id=_PANEL_SHOW_HELP,
                ),  # noqa: F403
            ),
            ui.ActionRow(
                ui.Button(label="Templates", emoji=wand, style=disnake.ButtonStyle.primary, custom_id=_PANEL_EDIT_RENAME),  # noqa: F403
                ui.Button(label="Textos 1/3", emoji=mensagem, style=disnake.ButtonStyle.primary, custom_id=_PANEL_EDIT_TEXTS_A),  # noqa: F403
                ui.Button(label="Textos 2/3", emoji=mensagem, style=disnake.ButtonStyle.primary, custom_id=_PANEL_EDIT_TEXTS_B),  # noqa: F403
                ui.Button(label="Textos 3/3", emoji=mensagem, style=disnake.ButtonStyle.primary, custom_id=_PANEL_EDIT_TEXTS_C),  # noqa: F403
                ui.Button(label="Voltar", emoji=voltar, style=disnake.ButtonStyle.secondary, custom_id=_PANEL_BACK_ID),  # noqa: F403
            ),
            ui.ActionRow(
                ui.Button(
                    label="Auto abrir",
                    emoji=recibo,  # noqa: F403
                    style=disnake.ButtonStyle.success if auto_open else disnake.ButtonStyle.danger,
                    custom_id=_PANEL_TOGGLE_AUTO_OPEN,
                ),
                ui.Button(
                    label="Destino",
                    emoji=procurar,  # noqa: F403
                    style=disnake.ButtonStyle.primary,
                    custom_id=_PANEL_EDIT_AUTO_OPEN,
                ),
                ui.Button(
                    label="Ignorar formulario",
                    emoji=fields,  # noqa: F403
                    style=disnake.ButtonStyle.success if auto_form_skip else disnake.ButtonStyle.danger,
                    custom_id=_PANEL_TOGGLE_AUTO_OPEN_FORM,
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    label="Filtros e logs",
                    emoji=fields,
                    style=disnake.ButtonStyle.primary,
                    custom_id=_PANEL_SHOW_FILTERS,
                ),  # noqa: F403
            ),
        ]
        panels: List[ui.UIComponent] = [ui.Container(*parts)]
        if show_help:
            panels.append(self._build_help_panel(inter))
        return panels

    async def _refresh_config_panel(self, inter: disnake.MessageInteraction) -> None:
        cfg = _load_config()
        panel = self._build_ticketcompras_panel(inter, cfg)
        await _v2_edit_original(inter, panel)

    def _help_message_id(self, inter: disnake.MessageInteraction) -> Optional[int]:
        message = getattr(inter, "message", None)
        msg_id = getattr(message, "id", None) if message else None
        return int(msg_id) if msg_id else None

    def _is_help_open(self, inter: disnake.MessageInteraction) -> bool:
        msg_id = self._help_message_id(inter)
        return bool(msg_id and msg_id in self._help_open_messages)

    def _set_help_open(self, inter: disnake.MessageInteraction, value: bool) -> None:
        msg_id = self._help_message_id(inter)
        if not msg_id:
            return
        if value:
            self._help_open_messages.add(msg_id)
        else:
            self._help_open_messages.discard(msg_id)

    def _is_filters_open(self, inter: disnake.MessageInteraction) -> bool:
        msg_id = self._help_message_id(inter)
        return bool(msg_id and msg_id in self._filters_open_messages)

    def _set_filters_open(self, inter: disnake.MessageInteraction, value: bool) -> None:
        msg_id = self._help_message_id(inter)
        if not msg_id:
            return
        if value:
            self._filters_open_messages.add(msg_id)
        else:
            self._filters_open_messages.discard(msg_id)

    def _build_filters_panel(self, inter: disnake.MessageInteraction, cfg: Dict[str, Any]) -> List[ui.UIComponent]:
        only_ids = cfg.get("categorias_apenas", []) if isinstance(cfg.get("categorias_apenas"), list) else []
        ignore_ids = cfg.get("categorias_ignorar", []) if isinstance(cfg.get("categorias_ignorar"), list) else []
        log_cfg = cfg.get("log", {}) if isinstance(cfg.get("log"), dict) else {}
        log_enabled = bool(log_cfg.get("enabled", False))
        log_channel = bool(log_cfg.get("use_ticket_logs_channel", True))

        filters = (
            f"{fields} **Categorias**\n"  # noqa: F403
            f"-# Somente: `{_format_id_list(only_ids, 'todas')}`\n"
            f"-# Ignorar: `{_format_id_list(ignore_ids, 'nenhuma')}`"
        )
        logs = (
            f"{db} **Log**\n"  # noqa: F403
            f"-# Ativo: `{_bool_label(log_enabled)}`\n"
            f"-# Canal tickets: `{_bool_label(log_channel)}`"
        )

        return [
            ui.Container(
                _section_with_thumb("**Filtros e logs**", inter),
                ui.Separator(),
                ui.TextDisplay(filters),
                ui.Separator(),
                ui.TextDisplay(logs),
                ui.ActionRow(
                    ui.Button(label="Categorias", emoji=fields, style=disnake.ButtonStyle.primary, custom_id=_PANEL_EDIT_CATEGORIES),  # noqa: F403
                    ui.Button(
                        label="Log",
                        emoji=db,
                        style=disnake.ButtonStyle.success if log_enabled else disnake.ButtonStyle.danger,
                        custom_id=_PANEL_TOGGLE_LOG,
                    ),  # noqa: F403
                    ui.Button(
                        label="Canal de logs",
                        emoji=canalText,
                        style=disnake.ButtonStyle.primary,
                        custom_id=_PANEL_TOGGLE_LOG_CHANNEL,
                    ),  # noqa: F403
                    ui.Button(
                        label="Voltar",
                        emoji=voltar,  # noqa: F403
                        style=disnake.ButtonStyle.secondary,
                        custom_id=_PANEL_HIDE_FILTERS,
                    ),
                ),
            )
        ]

    def _build_help_panel(self, inter: disnake.MessageInteraction) -> ui.UIComponent:
        header = "**Instrucoes - TicketCompra**"
        body = (
            "1) Ative o sistema e ajuste a janela (horas), max resultados e expira prompt.\n"
            "2) Se nao quiser aviso quando nao houver compras, deixe 'Mostrar vazio' desativado.\n"
            "3) Para renomear o ticket, ative 'Auto renomear' e configure os templates.\n"
            "4) Use 'Categorias' para limitar onde o prompt aparece (somente/ignorar).\n"
            "5) Ajuste os textos do prompt em Textos 1/3, 2/3 e 3/3.\n"
            "6) Opcional: ative Log para registrar vinculos com compras nos logs do ticket.\n"
            "7) Configure 'Auto abrir' para criar tickets de compras automaticamente.\n"
            "8) Permissoes: precisa de vendas.config e modulos vendas/ticket ativos."
        )
        tips = (
            "-# Dica: o prompt so aparece nos primeiros minutos do ticket (expira prompt).\n"
            "-# Dica: templates aceitam {produto} {campo} {usuario} {pedido} {ticket} {categoria} {servidor}."
        )
        return ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(body),
            ui.Separator(),
            ui.TextDisplay(tips),
            ui.ActionRow(
                ui.Button(
                    label="Ocultar instrucoes",
                    emoji=voltar,  # noqa: F403
                    style=disnake.ButtonStyle.secondary,
                    custom_id=_PANEL_HIDE_HELP,
                )
            ),
        )

    def _toggle_config_path(self, cfg: Dict[str, Any], path: List[str]) -> Dict[str, Any]:
        ref: Dict[str, Any] = cfg
        for key in path[:-1]:
            if not isinstance(ref.get(key), dict):
                ref[key] = {}
            ref = ref[key]
        last = path[-1]
        ref[last] = not bool(ref.get(last, False))
        return cfg

    async def _open_window_modal(self, inter: disnake.MessageInteraction) -> None:
        cfg = _load_config()
        components = [
            ui.TextInput(
                label="Janela de compras (horas)",
                custom_id="window_hours",
                style=disnake.TextInputStyle.short,
                max_length=6,
                value=str(cfg.get("window_hours", 24)),
            ),
            ui.TextInput(
                label="Max resultados (1-25)",
                custom_id="max_results",
                style=disnake.TextInputStyle.short,
                max_length=2,
                value=str(cfg.get("max_results", 5)),
            ),
            ui.TextInput(
                label="Tempo max do prompt (min)",
                custom_id="prompt_age",
                style=disnake.TextInputStyle.short,
                max_length=4,
                value=str(cfg.get("prompt_max_age_minutes", 30)),
            ),
        ]

        async def on_submit(modal_inter: disnake.ModalInteraction) -> None:
            if not await self._require_config_access(modal_inter):
                return
            window_hours = _safe_float(
                modal_inter.text_values.get("window_hours"),
                float(cfg.get("window_hours", 24)),
                min_value=1.0,
                max_value=720.0,
            )
            max_results = _safe_int(
                modal_inter.text_values.get("max_results"),
                int(cfg.get("max_results", 5)),
                min_value=1,
                max_value=25,
            )
            prompt_age = _safe_int(
                modal_inter.text_values.get("prompt_age"),
                int(cfg.get("prompt_max_age_minutes", 30)),
                min_value=1,
                max_value=1440,
            )
            new_cfg = _load_config()
            new_cfg["window_hours"] = window_hours
            new_cfg["max_results"] = max_results
            new_cfg["prompt_max_age_minutes"] = prompt_age
            _write_json(_CONFIG_PATH, new_cfg)
            await _v2_edit_response(modal_inter, _loading_components(modal_inter, "Salvando..."))
            await self._refresh_config_panel(modal_inter)

        await inter.response.send_modal(_ConfigModal(title="Janela e Limites", components=components, on_submit=on_submit))

    async def _open_auto_open_modal(self, inter: disnake.MessageInteraction) -> None:
        cfg = _load_config()
        auto_cfg = cfg.get("auto_open", {}) if isinstance(cfg.get("auto_open"), dict) else {}
        components = [
            ui.TextInput(
                label="Ticket ID (vazio = auto)",
                custom_id="ticket_id",
                style=disnake.TextInputStyle.short,
                max_length=120,
                value=str(auto_cfg.get("ticket_id") or "")[:120],
            ),
            ui.TextInput(
                label="Categoria ID (vazio = auto)",
                custom_id="categoria_id",
                style=disnake.TextInputStyle.short,
                max_length=120,
                value=str(auto_cfg.get("categoria_id") or "")[:120],
            ),
        ]

        async def on_submit(modal_inter: disnake.ModalInteraction) -> None:
            if not await self._require_config_access(modal_inter):
                return
            new_cfg = _load_config()
            new_auto = new_cfg.get("auto_open", {}) if isinstance(new_cfg.get("auto_open"), dict) else {}
            new_auto["ticket_id"] = (modal_inter.text_values.get("ticket_id") or "").strip()
            new_auto["categoria_id"] = (modal_inter.text_values.get("categoria_id") or "").strip()
            new_cfg["auto_open"] = new_auto
            _write_json(_CONFIG_PATH, new_cfg)
            await _v2_edit_response(modal_inter, _loading_components(modal_inter, "Salvando..."))
            await self._refresh_config_panel(modal_inter)

        await inter.response.send_modal(_ConfigModal(title="Destino do ticket", components=components, on_submit=on_submit))

    async def _open_rename_modal(self, inter: disnake.MessageInteraction) -> None:
        cfg = _load_config()
        rename_cfg = cfg.get("rename", {}) if isinstance(cfg.get("rename"), dict) else {}
        components = [
            ui.TextInput(
                label="Template do thread",
                custom_id="thread_template",
                style=disnake.TextInputStyle.short,
                max_length=80,
                value=str(rename_cfg.get("thread_template", "{produto} - {usuario}"))[:80],
            ),
            ui.TextInput(
                label="Template do canal",
                custom_id="channel_template",
                style=disnake.TextInputStyle.short,
                max_length=80,
                value=str(rename_cfg.get("channel_template", "{produto}-{usuario}"))[:80],
            ),
        ]

        async def on_submit(modal_inter: disnake.ModalInteraction) -> None:
            if not await self._require_config_access(modal_inter):
                return
            thread_template = (modal_inter.text_values.get("thread_template") or "").strip()
            channel_template = (modal_inter.text_values.get("channel_template") or "").strip()
            if not thread_template:
                thread_template = "{produto} - {usuario}"
            if not channel_template:
                channel_template = "{produto}-{usuario}"
            new_cfg = _load_config()
            rename_cfg = new_cfg.get("rename", {}) if isinstance(new_cfg.get("rename"), dict) else {}
            rename_cfg["thread_template"] = thread_template[:80]
            rename_cfg["channel_template"] = channel_template[:80]
            new_cfg["rename"] = rename_cfg
            _write_json(_CONFIG_PATH, new_cfg)
            await _v2_edit_response(modal_inter, _loading_components(modal_inter, "Salvando..."))
            await self._refresh_config_panel(modal_inter)

        await inter.response.send_modal(_ConfigModal(title="Templates de Renomear", components=components, on_submit=on_submit))

    async def _open_categories_modal(self, inter: disnake.MessageInteraction) -> None:
        cfg = _load_config()
        only_ids = cfg.get("categorias_apenas", []) if isinstance(cfg.get("categorias_apenas"), list) else []
        ignore_ids = cfg.get("categorias_ignorar", []) if isinstance(cfg.get("categorias_ignorar"), list) else []
        components = [
            ui.TextInput(
                label="Somente categorias (IDs)",
                custom_id="only_ids",
                style=disnake.TextInputStyle.paragraph,
                max_length=400,
                value=" ".join([str(cid) for cid in only_ids])[:400],
                placeholder="Separe por espaco ou virgula. Vazio = todas.",
                required=False,
            ),
            ui.TextInput(
                label="Ignorar categorias (IDs)",
                custom_id="ignore_ids",
                style=disnake.TextInputStyle.paragraph,
                max_length=400,
                value=" ".join([str(cid) for cid in ignore_ids])[:400],
                placeholder="Separe por espaco ou virgula. Vazio = nenhuma.",
                required=False,
            ),
        ]

        async def on_submit(modal_inter: disnake.ModalInteraction) -> None:
            if not await self._require_config_access(modal_inter):
                return
            only_list = _parse_id_list(modal_inter.text_values.get("only_ids"))
            ignore_list = _parse_id_list(modal_inter.text_values.get("ignore_ids"))
            new_cfg = _load_config()
            new_cfg["categorias_apenas"] = only_list
            new_cfg["categorias_ignorar"] = ignore_list
            _write_json(_CONFIG_PATH, new_cfg)
            await _v2_edit_response(modal_inter, _loading_components(modal_inter, "Salvando..."))
            await self._refresh_config_panel(modal_inter)

        await inter.response.send_modal(_ConfigModal(title="Categorias do Ticket", components=components, on_submit=on_submit))

    async def _open_texts_modal(self, inter: disnake.MessageInteraction, step: str) -> None:
        cfg = _load_config()
        if step == "A":
            fields = [
                ("title", "Titulo"),
                ("subtitle", "Subtitulo"),
                ("helper", "Ajuda"),
                ("select_placeholder", "Placeholder do seletor"),
                ("skip_label", "Label do botao 'Nao'"),
            ]
        elif step == "B":
            fields = [
                ("empty", "Texto sem compras"),
                ("selected_title", "Titulo do pedido"),
                ("selected_intro", "Intro do pedido"),
                ("selected_purchase_of", "Texto do usuario"),
                ("selected_detail_title", "Titulo detalhes"),
            ]
        else:
            fields = [
                ("selected_stats_title", "Titulo estatisticas"),
                ("selected_footer", "Rodape do pedido"),
                ("ignored_title", "Titulo ignorado"),
                ("ignored_body", "Texto ignorado"),
            ]

        components: List[ui.TextInput] = []
        for key, label in fields:
            components.append(
                ui.TextInput(
                    label=label,
                    custom_id=key,
                    style=disnake.TextInputStyle.paragraph,
                    max_length=400,
                    value=_get_text_value(cfg, key)[:400],
                )
            )

        async def on_submit(modal_inter: disnake.ModalInteraction) -> None:
            if not await self._require_config_access(modal_inter):
                return
            new_cfg = _load_config()
            texts = new_cfg.get("texts", {}) if isinstance(new_cfg.get("texts"), dict) else {}
            for key, _label in fields:
                raw = (modal_inter.text_values.get(key) or "").strip()
                if not raw:
                    raw = _DEFAULT_CONFIG["texts"].get(key, "")
                texts[key] = raw
            new_cfg["texts"] = texts
            _write_json(_CONFIG_PATH, new_cfg)
            await _v2_edit_response(modal_inter, _loading_components(modal_inter, "Salvando..."))
            await self._refresh_config_panel(modal_inter)

        await inter.response.send_modal(_ConfigModal(title=f"Textos ({step}/3)", components=components, on_submit=on_submit))

    @tasks.loop(seconds=5)
    async def _poll_open_tickets(self) -> None:
        if not self.bot.is_ready():
            return
        cfg = _load_config()
        if not cfg.get("enabled", True):
            return

        open_tickets = _read_json(_OPEN_TICKETS_PATH, {})
        if not isinstance(open_tickets, dict):
            open_tickets = {}

        await self._cleanup_state(open_tickets)

        now_ts = time.time()
        for open_id, record in open_tickets.items():
            if not isinstance(record, dict):
                continue
            if str(open_id) in self._state.get("entries", {}):
                continue
            if record.get("closed_at"):
                continue

            created_at = float(record.get("created_at") or now_ts)

            ticket_id = str(record.get("ticketID") or "")
            category_id = str(record.get("categoriaID") or "")
            ticket_data = _load_ticket_db().get(ticket_id, {})
            if not isinstance(ticket_data, dict):
                continue

            ticket_cfg = ticket_data.get("config", {}) if isinstance(ticket_data.get("config"), dict) else {}
            per_ticket_cfg = ticket_cfg.get("compras") if isinstance(ticket_cfg.get("compras"), dict) else {}
            effective_cfg = _merge_dict(cfg, per_ticket_cfg)
            if not effective_cfg.get("enabled", True):
                await self._mark_state(open_id, record, status="skipped", message_id=None)
                continue

            max_age = float(effective_cfg.get("prompt_max_age_minutes", cfg.get("prompt_max_age_minutes", 30))) * 60.0
            if max_age > 0 and (now_ts - created_at) > max_age:
                await self._mark_state(open_id, record, status="skipped", message_id=None)
                continue

            categorias_apenas = effective_cfg.get("categorias_apenas", [])
            if isinstance(categorias_apenas, list) and categorias_apenas:
                if category_id not in [str(cid) for cid in categorias_apenas]:
                    await self._mark_state(open_id, record, status="skipped", message_id=None)
                    continue
            categorias_ignorar = effective_cfg.get("categorias_ignorar", [])
            if isinstance(categorias_ignorar, list) and category_id in [str(cid) for cid in categorias_ignorar]:
                await self._mark_state(open_id, record, status="skipped", message_id=None)
                continue

            user_id = record.get("user_id")
            channel_id = record.get("channel_id")
            if not user_id or not channel_id:
                await self._mark_state(open_id, record, status="failed", message_id=None)
                continue

            guild = self.bot.get_guild(int(record.get("guild_id") or 0))
            if not guild:
                await self._mark_state(open_id, record, status="failed", message_id=None)
                continue

            user = guild.get_member(int(user_id))
            channel = guild.get_channel_or_thread(int(channel_id))
            if not user or not channel:
                await self._mark_state(open_id, record, status="failed", message_id=None)
                continue

            ok, _ = verificar_acesso_sistema(user.id, "vendas")
            if not ok:
                await self._mark_state(open_id, record, status="skipped", message_id=None)
                continue
            ok, _ = verificar_acesso_sistema(user.id, "ticket")
            if not ok:
                await self._mark_state(open_id, record, status="skipped", message_id=None)
                continue

            window_hours = float(effective_cfg.get("window_hours", 24))
            max_results = int(effective_cfg.get("max_results", 5))
            purchases, total = _collect_recent_purchases(
                user_id=user.id, window_hours=window_hours, max_results=max_results
            )
            if not purchases and not effective_cfg.get("send_when_empty", True):
                await self._mark_state(open_id, record, status="skipped", message_id=None)
                continue

            components = _build_prompt_components(
                cfg=effective_cfg,
                purchases=purchases,
                total=total,
                open_id=str(open_id),
                guild=guild,
                user=user,
            )
            try:
                message = await channel.send(components=components)
            except Exception:
                await self._mark_state(open_id, record, status="failed", message_id=None)
                continue
            await self._mark_state(open_id, record, status="sent", message_id=message.id)

    @_poll_open_tickets.before_loop
    async def _wait_for_ready(self) -> None:
        await self.bot.wait_until_ready()

    async def _cleanup_state(self, open_tickets: Dict[str, Any]) -> None:
        entries = self._state.get("entries", {})
        if not isinstance(entries, dict) or not entries:
            return
        open_ids = {str(oid) for oid in open_tickets.keys()}
        stale = [oid for oid in entries.keys() if oid not in open_ids]
        if not stale:
            return
        async with self._state_lock:
            for oid in stale:
                self._state["entries"].pop(oid, None)
            _write_json(_STATE_PATH, self._state)

    async def _mark_state(self, open_id: str, record: Dict[str, Any], *, status: str, message_id: Optional[int]) -> None:
        async with self._state_lock:
            entries = self._state.setdefault("entries", {})
            entries[str(open_id)] = {
                "status": status,
                "ticket_id": record.get("ticketID"),
                "categoria_id": record.get("categoriaID"),
                "channel_id": record.get("channel_id"),
                "user_id": record.get("user_id"),
                "message_id": message_id,
                "updated_at": time.time(),
            }
            _write_json(_STATE_PATH, self._state)

    def _find_open_record(self, open_id: Optional[str], channel_id: Optional[int]) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
        open_tickets = _read_json(_OPEN_TICKETS_PATH, {})
        if not isinstance(open_tickets, dict):
            return None, None
        if open_id and open_id in open_tickets:
            record = open_tickets.get(open_id)
            if isinstance(record, dict):
                return open_id, record
        if channel_id:
            for oid, record in open_tickets.items():
                if not isinstance(record, dict):
                    continue
                if str(record.get("channel_id")) == str(channel_id):
                    return str(oid), record
        return None, None

    def _get_effective_cfg(self, ticket_id: str) -> Dict[str, Any]:
        cfg = _load_config()
        ticket_data = _load_ticket_db().get(ticket_id, {})
        if isinstance(ticket_data, dict):
            ticket_cfg = ticket_data.get("config", {}) if isinstance(ticket_data.get("config"), dict) else {}
            per_ticket_cfg = ticket_cfg.get("compras") if isinstance(ticket_cfg.get("compras"), dict) else {}
            return _merge_dict(cfg, per_ticket_cfg)
        return cfg

    async def _send_log(self, guild: disnake.Guild, record: Dict[str, Any], purchase: Dict[str, Any], cfg: Dict[str, Any]) -> None:
        log_cfg = cfg.get("log", {})
        if not isinstance(log_cfg, dict) or not log_cfg.get("enabled", False):
            return
        channel_id = None
        if log_cfg.get("use_ticket_logs_channel", True):
            canais = _read_json(_CANAIS_PATH, {})
            if isinstance(canais, dict):
                channel_id = canais.get("tickets")
        if not channel_id:
            return
        channel = guild.get_channel(int(channel_id))
        user = guild.get_member(int(record.get("user_id") or 0))
        if not channel or not user:
            return
        try:
            await channel.send(components=_build_log_components(guild=guild, user=user, purchase=purchase, record=record))
        except Exception:
            pass

    async def _ensure_allowed(self, inter: disnake.MessageInteraction, record: Dict[str, Any], ticket_data: Dict[str, Any]) -> bool:
        ok, reason = verificar_acesso_sistema(inter.user.id, "ticket")
        if not ok:
            await self._send_ephemeral_error(inter, reason or "Sistema de ticket bloqueado.")
            return False
        if not isinstance(inter.user, disnake.Member):
            await self._send_ephemeral_error(inter, "Use este painel dentro de um servidor.")
            return False
        if str(inter.user.id) == str(record.get("user_id")):
            return True
        if _is_staff(inter.user, ticket_data):
            return True
        await self._send_ephemeral_error(inter, "Somente o autor do ticket ou a equipe pode usar este painel.")
        return False

    async def _send_ephemeral_error(self, inter: disnake.MessageInteraction, text: str) -> None:
        components = _error_components(inter, text)
        if inter.response.is_done():
            await inter.followup.send(components=components, ephemeral=True)
        else:
            await inter.response.send_message(components=components, ephemeral=True)

    async def _rename_ticket(self, channel: disnake.abc.GuildChannel, cfg: Dict[str, Any], record: Dict[str, Any], purchase: Dict[str, Any]) -> None:
        if not cfg.get("auto_rename", True):
            return
        modo = str(record.get("modo_criacao", "thread_privada"))
        templates = cfg.get("rename", {}) if isinstance(cfg.get("rename"), dict) else {}
        template = templates.get("thread_template") if modo != "canal_privado" else templates.get("channel_template")
        if not template:
            template = "{produto} - {usuario}" if modo != "canal_privado" else "{produto}-{usuario}"

        guild = getattr(channel, "guild", None)
        user_id = record.get("user_id")
        user = guild.get_member(int(user_id)) if guild and user_id else None
        categoria_nome = ""
        ticket_nome = ""
        ticket_data = _load_ticket_db().get(str(record.get("ticketID") or ""), {})
        if isinstance(ticket_data, dict):
            ticket_nome = str(ticket_data.get("nome", "Ticket"))
            categorias = ticket_data.get("categorias", {}) if isinstance(ticket_data.get("categorias"), dict) else {}
            categoria = categorias.get(str(record.get("categoriaID") or ""), {})
            if isinstance(categoria, dict):
                categoria_nome = str(categoria.get("nome", "Categoria"))

        name_raw = _render_template(
            str(template),
            produto=purchase.get("produto_nome", "Produto"),
            campo=purchase.get("campo_nome", "Campo"),
            usuario=user.display_name if user else str(record.get("user_id", "")),
            id=record.get("user_id"),
            pedido=purchase.get("id", ""),
            ticket=ticket_nome,
            categoria=categoria_nome,
            servidor=guild.name if guild else "",
        )
        name_raw = re.sub(r"[\n\r\t]+", " ", name_raw).strip()
        if not name_raw:
            return
        if modo == "canal_privado":
            new_name = _sanitize_channel_name(name_raw)
        else:
            new_name = name_raw[:100]
        try:
            await channel.edit(name=new_name)
        except Exception:
            pass

    @commands.Cog.listener("on_dropdown")
    async def on_dropdown(self, inter: disnake.MessageInteraction) -> None:
        cid = getattr(inter.component, "custom_id", "") or ""
        if not cid.startswith(_CUSTOM_SELECT_PREFIX):
            return
        open_id = cid.replace(_CUSTOM_SELECT_PREFIX, "").strip()
        selected_id = ""
        if inter.values:
            selected_id = str(inter.values[0])

        channel_id = getattr(inter.channel, "id", None)
        open_id, record = self._find_open_record(open_id, channel_id)
        if not record or not open_id:
            return await self._send_ephemeral_error(inter, "Ticket nao encontrado.")

        ticket_id = str(record.get("ticketID") or "")
        ticket_data = _load_ticket_db().get(ticket_id, {})
        if not isinstance(ticket_data, dict):
            return await self._send_ephemeral_error(inter, "Ticket nao encontrado.")

        if not await self._ensure_allowed(inter, record, ticket_data):
            return

        cfg = self._get_effective_cfg(ticket_id)
        purchases, _ = _collect_recent_purchases(
            user_id=int(record.get("user_id") or 0),
            window_hours=float(cfg.get("window_hours", 24)),
            max_results=int(cfg.get("max_results", 5)),
        )
        purchase = next((item for item in purchases if str(item.get("id")) == selected_id), None)
        if not purchase:
            return await self._send_ephemeral_error(inter, "Compra nao encontrada ou fora do periodo.")

        selected_components = _build_selected_components(cfg=cfg, purchase=purchase, user=inter.user)
        if inter.response.is_done():
            try:
                await inter.message.edit(components=selected_components)
            except Exception:
                await inter.followup.send(components=selected_components, ephemeral=True)
        else:
            await inter.response.edit_message(components=selected_components)

        try:
            await self._rename_ticket(inter.channel, cfg, record, purchase)
        except Exception:
            pass

        await self._mark_state(open_id, record, status="selected", message_id=getattr(inter.message, "id", None))
        await self._send_log(inter.guild, record, purchase, cfg)

    @commands.Cog.listener("on_button_click")
    async def on_button_click(self, inter: disnake.MessageInteraction) -> None:
        cid = getattr(inter.component, "custom_id", "") or ""
        with audit_context(inter=inter, source="panel.ticket_compras", extra={"custom_id": cid}):
            if cid == "GerenciarPainelVendas":
                if not self._vendas_patched:
                    asyncio.create_task(self._overlay_vendas_panel(inter))
                return
    
            async def _edit_message(components: List[ui.UIComponent]) -> None:
                if inter.response.is_done():
                    await inter.edit_original_message(components=components, embeds=[])
                else:
                    await inter.response.edit_message(components=components, embeds=[])
    
            if cid == _PANEL_OPEN_ID:
                if not await self._require_config_access(inter):
                    return
                self._set_filters_open(inter, False)
                panel = self._build_ticketcompras_panel(inter, _load_config())
                await _edit_message(panel)
                return
    
            if cid == _PANEL_EXPAND_ID:
                if not await self._require_config_access(inter):
                    return
                self._set_filters_open(inter, False)
                panel = self._build_ticketcompras_panel(inter, _load_config())
                await _edit_message(panel)
                return
    
            if cid == _PANEL_SHOW_HELP:
                if not await self._require_config_access(inter):
                    return
                self._set_help_open(inter, True)
                self._set_filters_open(inter, False)
                panel = self._build_ticketcompras_panel(inter, _load_config())
                await _edit_message(panel)
                return
    
            if cid == _PANEL_HIDE_HELP:
                if not await self._require_config_access(inter):
                    return
                self._set_help_open(inter, False)
                panel = self._build_ticketcompras_panel(inter, _load_config())
                await _edit_message(panel)
                return
    
            if cid == _PANEL_SHOW_FILTERS:
                if not await self._require_config_access(inter):
                    return
                self._set_filters_open(inter, True)
                self._set_help_open(inter, False)
                panel = self._build_ticketcompras_panel(inter, _load_config())
                await _edit_message(panel)
                return
    
            if cid == _PANEL_HIDE_FILTERS:
                if not await self._require_config_access(inter):
                    return
                self._set_filters_open(inter, False)
                panel = self._build_ticketcompras_panel(inter, _load_config())
                await _edit_message(panel)
                return
    
            if cid == _PANEL_BACK_ID:
                await self._show_vendas_panel(inter)
                return
    
            if cid in {
                _PANEL_TOGGLE_ENABLED,
                _PANEL_TOGGLE_AUTORENAME,
                _PANEL_TOGGLE_SEND_EMPTY,
                _PANEL_TOGGLE_AUTO_OPEN,
                _PANEL_TOGGLE_AUTO_OPEN_FORM,
                _PANEL_TOGGLE_LOG,
                _PANEL_TOGGLE_LOG_CHANNEL,
            }:
                if not await self._require_config_access(inter):
                    return
                cfg = _load_config()
                if cid == _PANEL_TOGGLE_ENABLED:
                    cfg = self._toggle_config_path(cfg, ["enabled"])
                elif cid == _PANEL_TOGGLE_AUTORENAME:
                    cfg = self._toggle_config_path(cfg, ["auto_rename"])
                elif cid == _PANEL_TOGGLE_SEND_EMPTY:
                    cfg = self._toggle_config_path(cfg, ["send_when_empty"])
                elif cid == _PANEL_TOGGLE_AUTO_OPEN:
                    cfg = self._toggle_config_path(cfg, ["auto_open", "enabled"])
                elif cid == _PANEL_TOGGLE_AUTO_OPEN_FORM:
                    cfg = self._toggle_config_path(cfg, ["auto_open", "allow_form_skip"])
                elif cid == _PANEL_TOGGLE_LOG:
                    cfg = self._toggle_config_path(cfg, ["log", "enabled"])
                elif cid == _PANEL_TOGGLE_LOG_CHANNEL:
                    cfg = self._toggle_config_path(cfg, ["log", "use_ticket_logs_channel"])
                _write_json(_CONFIG_PATH, cfg)
                await _edit_message(_loading_components(inter, "Atualizando..."))
                await self._refresh_config_panel(inter)
                return
    
            if cid == _PANEL_EDIT_WINDOW:
                if not await self._require_config_access(inter):
                    return
                return await self._open_window_modal(inter)

            if cid == _PANEL_EDIT_AUTO_OPEN:
                if not await self._require_config_access(inter):
                    return
                return await self._open_auto_open_modal(inter)

            if cid == _PANEL_EDIT_RENAME:
                if not await self._require_config_access(inter):
                    return
                return await self._open_rename_modal(inter)
    
            if cid == _PANEL_EDIT_CATEGORIES:
                if not await self._require_config_access(inter):
                    return
                return await self._open_categories_modal(inter)
    
            if cid == _PANEL_EDIT_TEXTS_A:
                if not await self._require_config_access(inter):
                    return
                return await self._open_texts_modal(inter, "A")
    
            if cid == _PANEL_EDIT_TEXTS_B:
                if not await self._require_config_access(inter):
                    return
                return await self._open_texts_modal(inter, "B")
    
            if cid == _PANEL_EDIT_TEXTS_C:
                if not await self._require_config_access(inter):
                    return
                return await self._open_texts_modal(inter, "C")
    
            if not cid.startswith(_CUSTOM_SKIP_PREFIX):
                return
    
            open_id = cid.replace(_CUSTOM_SKIP_PREFIX, "").strip()
            channel_id = getattr(inter.channel, "id", None)
            open_id, record = self._find_open_record(open_id, channel_id)
            if not record or not open_id:
                return await self._send_ephemeral_error(inter, "Ticket nao encontrado.")
    
            ticket_id = str(record.get("ticketID") or "")
            ticket_data = _load_ticket_db().get(ticket_id, {})
            if not isinstance(ticket_data, dict):
                return await self._send_ephemeral_error(inter, "Ticket nao encontrado.")
    
            if not await self._ensure_allowed(inter, record, ticket_data):
                return
    
            cfg = self._get_effective_cfg(ticket_id)
            components = _build_ignored_components(cfg=cfg, user=inter.user)
            if inter.response.is_done():
                try:
                    await inter.message.edit(components=components)
                except Exception:
                    await inter.followup.send(components=components, ephemeral=True)
            else:
                await inter.response.edit_message(components=components)
            await self._mark_state(open_id, record, status="ignored", message_id=getattr(inter.message, "id", None))
    
    
def setup(bot: commands.Bot) -> None:
    bot.add_cog(TicketCompras(bot))
