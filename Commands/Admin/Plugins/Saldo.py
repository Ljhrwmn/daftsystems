import asyncio
import json
import os
import random
import string
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import disnake
from disnake import ui
from disnake.ext import commands
import mercadopago

from Functions.CarregarEmojis import *  # noqa: F403
from Functions.Config.FormasPagamentos import (  # noqa: F403
    ObterFormasPagamento,
    MercadoPagoPagamento,
    EfiBankPagamento,
    SemiAutoPagamento,
)
from Functions.VerificarPerms import *  # noqa: F403

_DB_SALDOS = "Database/Saldo/saldos.json"
_DB_TOPUPS = "Database/Saldo/topups.json"
_DB_CONFIG = "Database/Saldo/config.json"
_MAX_BALANCE = 1000.0
_PAYMENT_TIMEOUT = 10 * 60


def _ensure_parent(path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)


def _load_json(path: str, default: Any) -> Any:
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(path: str, payload: Any) -> None:
    _ensure_parent(path)
    with open(path, "w") as f:
        json.dump(payload, f, indent=4)


def _now_iso() -> str:
    return datetime.utcnow().isoformat()


def _parse_dt(value: Optional[str]) -> datetime:
    if not value:
        return datetime.min
    try:
        return datetime.fromisoformat(value)
    except Exception:
        return datetime.min


def _new_id(prefix: str = "sd") -> str:
    suffix = "".join(random.choices(string.ascii_letters + string.digits, k=8))
    return f"{prefix}_{suffix}"


def _format_currency(value: float) -> str:
    return f"R${value:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _status_text(status: str) -> str:
    mapping = {
        "draft": f"{reload} `Escolha forma`",  # noqa: F403
        "pending": f"{clock} `Pendente`",  # noqa: F403
        "paid": f"{positivo} `Pago`",  # noqa: F403
        "cancelled": f"{negativo} `Cancelado`",  # noqa: F403
        "expired": f"{negativo} `Expirado`",  # noqa: F403
        "blocked": f"{negativo} `Bloqueado`",  # noqa: F403
        "error": f"{negativo} `Erro`",  # noqa: F403
    }
    return mapping.get(status, f"{negativo} `Desconhecido`")  # noqa: F403


def _gateway_status(enabled: bool) -> str:
    return f"{positivo} `Ativo`" if enabled else f"{negativo} `Inativo`"  # noqa: F403


def _method_label(method: Optional[str]) -> str:
    labels = {
        "mercadopago": "Mercado Pago",
        "efi": "Efi Bank",
        "semiauto": "Semi Auto",
    }
    return labels.get(method or "", "-")


def _method_emoji(method: Optional[str]) -> str:
    mapping = {
        "mercadopago": mercadopagoE,  # noqa: F403
        "efi": efibankE,  # noqa: F403
        "semiauto": recibo,  # noqa: F403
    }
    return mapping.get(method or "", carteira)  # noqa: F403

def _load_saldos() -> Dict[str, Dict[str, Dict[str, Any]]]:
    return _load_json(_DB_SALDOS, {})


def _save_saldos(data: Dict[str, Dict[str, Dict[str, Any]]]) -> None:
    _save_json(_DB_SALDOS, data)


def _load_topups() -> Dict[str, Dict[str, Any]]:
    return _load_json(_DB_TOPUPS, {})


def _save_topups(data: Dict[str, Dict[str, Any]]) -> None:
    _save_json(_DB_TOPUPS, data)


def _load_config() -> Dict[str, Any]:
    data = _load_json(_DB_CONFIG, {})
    if not isinstance(data, dict):
        data = {}
    if "enabled" not in data:
        data["enabled"] = True
    return data


def _save_config(data: Dict[str, Any]) -> None:
    _save_json(_DB_CONFIG, data)


def _saldo_enabled() -> bool:
    return bool(_load_config().get("enabled", True))


def _get_balance(data: Dict[str, Dict[str, Dict[str, Any]]], guild_id: str, user_id: str) -> float:
    guild = data.get(guild_id, {})
    entry = guild.get(user_id, {})
    try:
        return float(entry.get("saldo", 0.0))
    except Exception:
        return 0.0


def _set_balance(
    data: Dict[str, Dict[str, Dict[str, Any]]],
    guild_id: str,
    user_id: str,
    balance: float,
) -> None:
    guild = data.setdefault(guild_id, {})
    guild[user_id] = {
        "saldo": round(balance, 2),
        "updated_at": _now_iso(),
    }


def _available_methods() -> List[str]:
    forms = ObterFormasPagamento()
    methods = []
    mp = forms.get("mercadopago", {})
    efi = forms.get("efi", {})
    semi = forms.get("semiauto", {})
    if mp.get("habilitado") and mp.get("configurado"):
        methods.append("mercadopago")
    if efi.get("habilitado") and efi.get("configurado"):
        methods.append("efi")
    if semi.get("habilitado") and semi.get("configurado") and semi.get("chavePix"):
        methods.append("semiauto")
    return methods


def _thumb_url(inter_or_guild: Any) -> str:
    if isinstance(inter_or_guild, disnake.Guild):
        guild = inter_or_guild
        if guild.icon:
            return guild.icon.url
        return ""
    guild = getattr(inter_or_guild, "guild", None)
    if guild and getattr(guild, "icon", None):
        return guild.icon.url
    bot_ref = getattr(inter_or_guild, "bot", None) or getattr(inter_or_guild, "client", None)
    if bot_ref and getattr(bot_ref, "user", None):
        return bot_ref.user.display_avatar.url
    user = getattr(inter_or_guild, "user", None)
    if user and getattr(user, "display_avatar", None):
        return user.display_avatar.url
    return "https://cdn.discordapp.com/embed/avatars/0.png"


def _section_with_thumb(text: str, inter_or_guild: Any) -> ui.UIComponent:
    url = _thumb_url(inter_or_guild)
    if url:
        return ui.Section(ui.TextDisplay(text), accessory=ui.Thumbnail(url))
    return ui.TextDisplay(text)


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


def _success_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{positivo} **{text}**", inter_or_guild),  # noqa: F403
        )
    ]


async def _v2_edit_response(inter: Any, components: List[ui.UIComponent]) -> None:
    await inter.response.edit_message(embeds=[], components=components)


async def _v2_edit_original(inter: Any, components: List[ui.UIComponent]) -> None:
    await inter.edit_original_message(embeds=[], components=components)

def _render_admin_panel(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    saldos = _load_saldos()
    topups = _load_topups()
    enabled = _saldo_enabled()

    total = 0.0
    for guild in saldos.values():
        for entry in guild.values():
            try:
                total += float(entry.get("saldo", 0.0))
            except Exception:
                continue

    pending = 0
    for entry in topups.values():
        if entry.get("status") == "pending":
            pending += 1

    forms = ObterFormasPagamento()
    mp = forms.get("mercadopago", {})
    efi = forms.get("efi", {})
    semi = forms.get("semiauto", {})

    header = "**Sistema de Saldo**\n-# Creditos para usuarios com PIX e controle de recargas."
    summary = (
        f"{carteira} **Sistema:** {_gateway_status(enabled)}\n"  # noqa: F403
        f"{carteira} **Saldo total:** `{_format_currency(total)}`\n"  # noqa: F403
        f"{clock} **Recargas pendentes:** `{pending}`\n"  # noqa: F403
        f"{mercadopagoE} **Mercado Pago:** {_gateway_status(bool(mp.get('habilitado') and mp.get('configurado')))}\n"  # noqa: F403
        f"{efibankE} **Efi Bank:** {_gateway_status(bool(efi.get('habilitado') and efi.get('configurado')))}\n"  # noqa: F403
        f"{recibo} **Semi Auto:** {_gateway_status(bool(semi.get('habilitado') and semi.get('configurado')))}"  # noqa: F403
    )
    toggle_label = "Desativar sistema" if enabled else "Ativar sistema"
    toggle_style = disnake.ButtonStyle.danger if enabled else disnake.ButtonStyle.success

    return [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(summary),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    label=toggle_label,
                    emoji=reload,  # noqa: F403
                    custom_id="SaldoToggle",
                    style=toggle_style,
                ),
                ui.Button(
                    label="Ver recargas",
                    emoji=reload,  # noqa: F403
                    custom_id="SaldoAdminList",
                    style=disnake.ButtonStyle.primary,
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id="GerenciarPainelVendas",
                    style=disnake.ButtonStyle.secondary,
                ),
            ),
        )
    ]


def _render_admin_list(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    topups = _load_topups()
    ordered = sorted(topups.items(), key=lambda item: _parse_dt(item[1].get("created_at")), reverse=True)
    recent = ordered[:25]

    lines = []
    for topup_id, entry in recent:
        user_id = entry.get("user_id")
        amount = entry.get("amount", 0.0)
        status = entry.get("status", "pending")
        method = _method_label(entry.get("method"))
        lines.append(
            f"`{topup_id}` | `{_format_currency(float(amount))}` | {method} | <@{user_id}> | {_status_text(status)}"
        )

    description = "```\nSem recargas cadastradas.\n```" if not lines else "```\n" + "\n".join(lines) + "\n```"

    options = []
    for topup_id, entry in recent:
        amount = entry.get("amount", 0.0)
        user_id = entry.get("user_id")
        status = entry.get("status", "pending")
        label = f"{topup_id} - {_format_currency(float(amount))}"
        desc = f"{_method_label(entry.get('method'))} | {status} | {user_id}"
        options.append(disnake.SelectOption(label=label[:100], value=topup_id, description=desc[:100]))

    select = ui.StringSelect(
        custom_id="SaldoSelecionarTopup",
        placeholder="Selecione uma recarga para ver detalhes",
        options=options if options else [disnake.SelectOption(label="Sem recargas", value="none")],
        min_values=1,
        max_values=1,
        disabled=not options,
    )

    return [
        ui.Container(
            _section_with_thumb("**Recargas recentes**\n-# Selecione uma recarga para detalhes.", inter),
            ui.Separator(),
            ui.TextDisplay(description),
            ui.Separator(),
            ui.ActionRow(select),
            ui.ActionRow(
                ui.Button(
                    label="Atualizar",
                    emoji=reload,  # noqa: F403
                    custom_id="SaldoAdminList",
                    style=disnake.ButtonStyle.secondary,
                ),
                ui.Button(
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id="GerenciarSistemaDeSaldo",
                    style=disnake.ButtonStyle.secondary,
                ),
            ),
        )
    ]

def _render_admin_detail(inter: disnake.MessageInteraction, topup: Dict[str, Any]) -> List[ui.UIComponent]:
    amount = float(topup.get("amount", 0.0))
    status = topup.get("status", "pending")
    method = topup.get("method")
    user_id = topup.get("user_id")
    created = topup.get("created_at")
    pix_code = (topup.get("payment") or {}).get("copiacola", "")
    qr_url = (topup.get("payment") or {}).get("qr_url", "")

    header = "**Detalhes da recarga**\n-# Visualize e aprove recargas."
    info = (
        f"{user} **Usuario:** <@{user_id}>\n"  # noqa: F403
        f"{carteira} **Valor:** `{_format_currency(amount)}`\n"  # noqa: F403
        f"{_method_emoji(method)} **Metodo:** `{_method_label(method)}`\n"
        f"{clock} **Status:** {_status_text(status)}\n"  # noqa: F403
        f"{reload} **Criado em:** `{created or '-'}`"  # noqa: F403
    )
    pix_block = "```\nSem copia e cola.\n```" if not pix_code else f"```\n{pix_code}\n```"

    actions = []
    if status == "pending":
        actions.append(
            ui.Button(
                label="Verificar",
                emoji=reload,  # noqa: F403
                custom_id=f"SaldoAdminCheck_{topup.get('id')}",
                style=disnake.ButtonStyle.secondary,
            )
        )
        if method == "semiauto":
            actions.append(
                ui.Button(
                    label="Aprovar",
                    emoji=positivo,  # noqa: F403
                    custom_id=f"SaldoAdminApprove_{topup.get('id')}",
                    style=disnake.ButtonStyle.success,
                )
            )
        actions.append(
            ui.Button(
                label="Cancelar",
                emoji=negativo,  # noqa: F403
                custom_id=f"SaldoAdminCancel_{topup.get('id')}",
                style=disnake.ButtonStyle.danger,
            )
        )

    actions.append(
        ui.Button(
            label="Voltar",
            emoji=voltar,  # noqa: F403
            custom_id="SaldoAdminList",
            style=disnake.ButtonStyle.secondary,
        )
    )

    rows = []
    if actions:
        row = ui.ActionRow(*actions[:5])
        rows.append(row)

    components: List[ui.UIComponent] = []
    if qr_url:
        components.append(ui.MediaGallery(disnake.MediaGalleryItem(qr_url)))
    components.append(
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(info),
            ui.Separator(),
            ui.TextDisplay("**PIX copia e cola**\n" + pix_block),
            ui.Separator(),
            *rows,
        )
    )
    return components


def _render_user_method_select(
    inter: disnake.MessageInteraction,
    topup: Dict[str, Any],
    methods: List[str],
    balance: float,
) -> List[ui.UIComponent]:
    amount = float(topup.get("amount", 0.0))
    header = "**Adicionar saldo**\n-# Escolha a forma de pagamento."
    details = (
        f"{carteira} **Saldo atual:** `{_format_currency(balance)}`\n"  # noqa: F403
        f"{dollar} **Valor da recarga:** `{_format_currency(amount)}`\n"  # noqa: F403
        f"{clock} **Limite maximo:** `{_format_currency(_MAX_BALANCE)}`"  # noqa: F403
    )

    method_buttons = []
    if "mercadopago" in methods:
        method_buttons.append(
            ui.Button(
                label="Mercado Pago",
                emoji=mercadopagoE,  # noqa: F403
                custom_id=f"SaldoMetodo_mercadopago_{topup['id']}",
                style=disnake.ButtonStyle.primary,
            )
        )
    if "efi" in methods:
        method_buttons.append(
            ui.Button(
                label="Efi Bank",
                emoji=efibankE,  # noqa: F403
                custom_id=f"SaldoMetodo_efi_{topup['id']}",
                style=disnake.ButtonStyle.primary,
            )
        )
    if "semiauto" in methods:
        method_buttons.append(
            ui.Button(
                label="Semi Auto",
                emoji=recibo,  # noqa: F403
                custom_id=f"SaldoMetodo_semiauto_{topup['id']}",
                style=disnake.ButtonStyle.primary,
            )
        )

    rows = []
    if method_buttons:
        rows.append(ui.ActionRow(*method_buttons[:5]))
    rows.append(
        ui.ActionRow(
            ui.Button(
                label="Cancelar",
                emoji=voltar,  # noqa: F403
                custom_id=f"SaldoCancelar_{topup['id']}",
                style=disnake.ButtonStyle.secondary,
            )
        )
    )

    return [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(details),
            ui.Separator(),
            *rows,
        )
    ]

def _render_user_payment(inter: disnake.MessageInteraction, topup: Dict[str, Any]) -> List[ui.UIComponent]:
    amount = float(topup.get("amount", 0.0))
    status = topup.get("status", "pending")
    method = topup.get("method")
    pix_code = (topup.get("payment") or {}).get("copiacola", "")
    qr_url = (topup.get("payment") or {}).get("qr_url", "")
    created = topup.get("created_at")

    header = "**Recarga de saldo**\n-# Pix gerado com sucesso."
    info = (
        f"{_method_emoji(method)} **Metodo:** `{_method_label(method)}`\n"
        f"{carteira} **Valor:** `{_format_currency(amount)}`\n"  # noqa: F403
        f"{clock} **Status:** {_status_text(status)}\n"  # noqa: F403
        f"{reload} **Criado em:** `{created or '-'}`"  # noqa: F403
    )
    pix_block = "```\nSem copia e cola.\n```" if not pix_code else f"```\n{pix_code}\n```"
    help_text = (
        "Use o QR Code ou o PIX copia e cola.\n"
        "-# Pagamentos aprovados liberam o saldo automaticamente."
    )

    action_row = []
    if method in ("mercadopago", "efi"):
        action_row.append(
            ui.Button(
                label="Verificar pagamento",
                emoji=lupa,  # noqa: F403
                custom_id=f"SaldoCheck_{topup['id']}",
                style=disnake.ButtonStyle.secondary,
            )
        )

    action_row.append(
        ui.Button(
            label="Atualizar",
            emoji=reload,  # noqa: F403
            custom_id=f"SaldoRefresh_{topup['id']}",
            style=disnake.ButtonStyle.secondary,
        )
    )
    if status == "pending":
        action_row.append(
            ui.Button(
                label="Cancelar pagamento",
                emoji=apagar,  # noqa: F403
                custom_id=f"SaldoCancelar_{topup['id']}",
                style=disnake.ButtonStyle.danger,
            )
        )

    components: List[ui.UIComponent] = []
    if qr_url:
        components.append(ui.MediaGallery(disnake.MediaGalleryItem(qr_url)))
    components.append(
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(info),
            ui.Separator(),
            ui.TextDisplay("**PIX copia e cola**\n" + pix_block),
            ui.Separator(),
            ui.TextDisplay(help_text),
            ui.Separator(),
            ui.ActionRow(*action_row[:5]),
        )
    )
    if method == "semiauto":
        components.append(
            ui.Container(
                ui.TextDisplay(
                    f"{recibo} **Pagamento Semi Auto**\n-# Envie o comprovante para a equipe aprovar sua recarga."  # noqa: F403
                )
            )
        )
    return components


class SaldoCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._payment_tasks: Dict[str, asyncio.Task] = {}
        self.bot.loop.create_task(self._resume_pending_topups())

    def _track_task(self, topup_id: str) -> None:
        if topup_id in self._payment_tasks:
            return
        task = self.bot.loop.create_task(self._monitor_payment(topup_id))
        self._payment_tasks[topup_id] = task

    def cog_unload(self) -> None:
        for task in self._payment_tasks.values():
            task.cancel()
        self._payment_tasks.clear()

    async def _resume_pending_topups(self) -> None:
        await self.bot.wait_until_ready()
        topups = _load_topups()
        for topup_id, entry in topups.items():
            if entry.get("status") != "pending":
                continue
            if entry.get("method") not in ("mercadopago", "efi"):
                continue
            self._track_task(topup_id)

    def _find_user_pending_topup(
        self, topups: Dict[str, Dict[str, Any]], guild_id: str, user_id: str
    ) -> Optional[Dict[str, Any]]:
        matches = []
        for topup_id, entry in topups.items():
            if entry.get("guild_id") != guild_id:
                continue
            if entry.get("user_id") != user_id:
                continue
            if entry.get("status") in ("draft", "pending"):
                clone = dict(entry)
                clone["id"] = topup_id
                matches.append(clone)
        if not matches:
            return None
        matches.sort(key=lambda item: _parse_dt(item.get("created_at")), reverse=True)
        return matches[0]

    def _create_topup(self, guild_id: str, user_id: str, amount: float) -> Dict[str, Any]:
        topups = _load_topups()
        topup_id = _new_id()
        payload = {
            "id": topup_id,
            "guild_id": guild_id,
            "user_id": user_id,
            "amount": round(amount, 2),
            "status": "draft",
            "method": None,
            "payment": {},
            "created_at": _now_iso(),
        }
        topups[topup_id] = payload
        _save_topups(topups)
        return payload

    def _update_topup(self, topup_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        topups = _load_topups()
        entry = topups.get(topup_id)
        if not isinstance(entry, dict):
            return None
        entry.update(updates)
        topups[topup_id] = entry
        _save_topups(topups)
        entry["id"] = topup_id
        return entry

    async def _cancel_topup(
        self,
        topup_id: str,
        topup: Dict[str, Any],
        reason: str,
        notify_user: bool,
        notify_text: str,
    ) -> Dict[str, Any]:
        method = topup.get("method")
        payment = topup.get("payment") or {}
        if method == "mercadopago":
            payment_id = payment.get("payment_id")
            if payment_id:
                MercadoPagoPagamento.CancelarPagamento(str(payment_id))
        updates = {
            "status": "cancelled",
            "cancelled_at": _now_iso(),
            "cancel_reason": reason,
        }
        updated = self._update_topup(topup_id, updates) or {"id": topup_id, **topup}
        self._payment_tasks.pop(topup_id, None)
        if notify_user:
            await self._notify_user(int(topup["user_id"]), notify_text)
        return updated

    def _apply_credit(self, topup: Dict[str, Any]) -> float:
        guild_id = str(topup.get("guild_id"))
        user_id = str(topup.get("user_id"))
        amount = float(topup.get("amount", 0.0))
        saldos = _load_saldos()
        current = _get_balance(saldos, guild_id, user_id)
        new_balance = min(_MAX_BALANCE, current + amount)
        credited = round(new_balance - current, 2)
        _set_balance(saldos, guild_id, user_id, new_balance)
        _save_saldos(saldos)
        self._update_topup(
            topup["id"],
            {
                "status": "paid",
                "credited": credited,
                "paid_at": _now_iso(),
            },
        )
        return credited
    async def _notify_user(self, user_id: int, message: str) -> None:
        try:
            user = self.bot.get_user(user_id) or await self.bot.fetch_user(user_id)
        except Exception:
            return
        try:
            await user.send(message)
        except Exception:
            return

    async def _check_payment_status(self, topup: Dict[str, Any]) -> str:
        method = topup.get("method")
        payment = topup.get("payment") or {}
        if method == "mercadopago":
            payment_id = payment.get("payment_id")
            if not payment_id:
                return "error"
            forms = ObterFormasPagamento()
            access_key = forms.get("mercadopago", {}).get("access_key")
            if not access_key:
                return "error"
            sdk = mercadopago.SDK(str(access_key))
            try:
                payment_info = sdk.payment().get(payment_id)["response"]
            except Exception:
                return "pending"
            status = payment_info.get("status")
            if status == "approved":
                if MercadoPagoPagamento.VerificarBancoBloqueado(payment_info):
                    return "blocked"
                return "approved"
            if status in ("pending", "in_process"):
                return "pending"
            return "cancelled"
        if method == "efi":
            txid = payment.get("txid")
            if not txid:
                return "error"
            status = EfiBankPagamento.VerificarPagamento(txid, "saldo")
            if status is True:
                return "approved"
            if status == "Bloqueado":
                return "blocked"
            if status == "Cancelled":
                return "cancelled"
            return "pending"
        return "pending"

    async def _monitor_payment(self, topup_id: str) -> None:
        started = time.monotonic()
        while True:
            topups = _load_topups()
            topup = topups.get(topup_id)
            if not isinstance(topup, dict):
                self._payment_tasks.pop(topup_id, None)
                return
            if topup.get("status") != "pending":
                self._payment_tasks.pop(topup_id, None)
                return
            if time.monotonic() - started > _PAYMENT_TIMEOUT:
                self._update_topup(topup_id, {"status": "expired"})
                await self._notify_user(
                    int(topup["user_id"]),
                    f"{negativo} Sua recarga expirou. Use /saldo novamente para gerar outro PIX.",  # noqa: F403
                )
                self._payment_tasks.pop(topup_id, None)
                return
            status = await self._check_payment_status(topup)
            if status == "approved":
                credited = self._apply_credit({"id": topup_id, **topup})
                await self._notify_user(
                    int(topup["user_id"]),
                    f"{positivo} Recarga aprovada! Creditos adicionados: `{_format_currency(credited)}`.",  # noqa: F403
                )
                self._payment_tasks.pop(topup_id, None)
                return
            if status == "blocked":
                self._update_topup(topup_id, {"status": "blocked"})
                await self._notify_user(
                    int(topup["user_id"]),
                    f"{negativo} Pagamento bloqueado. Seu PIX foi recusado.",  # noqa: F403
                )
                self._payment_tasks.pop(topup_id, None)
                return
            if status == "cancelled":
                self._update_topup(topup_id, {"status": "expired"})
                await self._notify_user(
                    int(topup["user_id"]),
                    f"{negativo} Pagamento expirado ou cancelado.",  # noqa: F403
                )
                self._payment_tasks.pop(topup_id, None)
                return
            await asyncio.sleep(5)

    def _generate_payment(self, topup: Dict[str, Any], method: str) -> Tuple[Optional[str], Optional[str], Dict[str, Any]]:
        amount = float(topup.get("amount", 0.0))
        try:
            if method == "mercadopago":
                qr_code, qr_url, payment_id = MercadoPagoPagamento.GerarPagamento(amount)
                return qr_code, qr_url, {"payment_id": payment_id}
            if method == "efi":
                qr_code, qr_url, txid = EfiBankPagamento.GerarPagamento(amount)
                return qr_code, qr_url, {"txid": txid}
            if method == "semiauto":
                qr_code, qr_url = SemiAutoPagamento.GerarPagamento()
                return qr_code, qr_url, {}
        except Exception:
            return None, None, {}
        return None, None, {}

    @commands.slash_command(name="saldo", description="Adicionar saldo via PIX")
    async def saldo(self, inter: disnake.MessageCommandInteraction, valor: float):
        if not VerificarDM(inter):
            return await inter.response.send_message(
                f"{negativo} Use este comando apenas em servidores.", ephemeral=True  # noqa: F403
            )
        await inter.response.defer(ephemeral=True, with_message=False)

        try:
            amount = round(float(valor), 2)
        except Exception:
            return await inter.followup.send(
                f"{negativo} Valor invalido.", ephemeral=True  # noqa: F403
            )

        if amount <= 0:
            return await inter.followup.send(
                f"{negativo} O valor deve ser maior que zero.", ephemeral=True  # noqa: F403
            )

        saldos = _load_saldos()
        guild_id = str(inter.guild.id)
        user_id = str(inter.user.id)
        current_balance = _get_balance(saldos, guild_id, user_id)
        allowed = round(_MAX_BALANCE - current_balance, 2)
        if allowed <= 0:
            return await inter.followup.send(
                f"{negativo} Seu saldo ja atingiu o limite de `{_format_currency(_MAX_BALANCE)}`.",  # noqa: F403
                ephemeral=True,
            )
        if amount > allowed:
            return await inter.followup.send(
                f"{negativo} Limite de saldo atingido. Valor maximo disponivel: `{_format_currency(allowed)}`.",  # noqa: F403
                ephemeral=True,
            )

        topups = _load_topups()
        existing = self._find_user_pending_topup(topups, guild_id, user_id)
        if not _saldo_enabled():
            if existing:
                if existing.get("status") != "draft":
                    components = _render_user_payment(inter, existing)
                    if existing.get("method") in ("mercadopago", "efi"):
                        self._track_task(existing["id"])
                    return await inter.followup.send(components=components, ephemeral=True)
            return await inter.followup.send(
                f"{negativo} O sistema de saldo esta desativado.", ephemeral=True  # noqa: F403
            )

        notice = None
        if existing:
            try:
                existing_amount = round(float(existing.get("amount", 0.0)), 2)
            except Exception:
                existing_amount = amount
            if round(amount, 2) != existing_amount:
                if existing.get("status") == "draft":
                    existing = self._update_topup(
                        existing["id"],
                        {"amount": round(amount, 2), "payment": {}, "method": None},
                    ) or existing
                else:
                    await self._cancel_topup(
                        existing["id"],
                        existing,
                        "novo_valor",
                        False,
                        "",
                    )
                    existing = None
                    notice = f"{negativo} Pagamento anterior cancelado para gerar o novo PIX."  # noqa: F403

        methods = _available_methods()
        if not methods:
            return await inter.followup.send(
                f"{negativo} Nenhuma forma de pagamento esta habilitada.", ephemeral=True  # noqa: F403
            )

        if existing:
            if existing.get("status") == "draft":
                components = _render_user_method_select(inter, existing, methods, current_balance)
            else:
                components = _render_user_payment(inter, existing)
                if existing.get("method") in ("mercadopago", "efi"):
                    self._track_task(existing["id"])
            return await inter.followup.send(components=components, ephemeral=True)

        topup = self._create_topup(guild_id, user_id, amount)
        if len(methods) == 1:
            method = methods[0]
            qr_code, qr_url, meta = self._generate_payment(topup, method)
            if not qr_code:
                self._update_topup(topup["id"], {"status": "error"})
                return await inter.followup.send(
                    components=_error_components(inter, "Falha ao gerar pagamento."),
                    ephemeral=True,
                )
            updated = self._update_topup(
                topup["id"],
                {
                    "status": "pending",
                    "method": method,
                    "payment": {
                        "copiacola": qr_code,
                        "qr_url": qr_url,
                        **meta,
                    },
                },
            )
            if updated and method in ("mercadopago", "efi"):
                self._track_task(updated["id"])
            components = _render_user_payment(inter, updated or topup)
            return await inter.followup.send(
                content=notice,
                components=components,
                ephemeral=True,
            )

        components = _render_user_method_select(inter, topup, methods, current_balance)
        await inter.followup.send(
            content=notice,
            components=components,
            ephemeral=True,
        )
    @commands.Cog.listener("on_button_click")
    async def SaldoButtonListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id

        if cid == "GerenciarSistemaDeSaldo":
            if not verificar_permissao(inter.user.id):
                return await inter.response.send_message(
                    f"{negativo} Faltam permissoes.", ephemeral=True  # noqa: F403
                )
            await _v2_edit_response(inter, _loading_components(inter, "Carregando painel..."))
            await _v2_edit_original(inter, _render_admin_panel(inter))
            return

        if cid == "SaldoToggle":
            if not verificar_permissao(inter.user.id):
                return await inter.response.send_message(
                    f"{negativo} Faltam permissoes.", ephemeral=True  # noqa: F403
                )
            cfg = _load_config()
            cfg["enabled"] = not bool(cfg.get("enabled", True))
            _save_config(cfg)
            await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
            await _v2_edit_original(inter, _render_admin_panel(inter))
            return

        if cid == "SaldoAdminList":
            if not verificar_permissao(inter.user.id):
                return await inter.response.send_message(
                    f"{negativo} Faltam permissoes.", ephemeral=True  # noqa: F403
                )
            await _v2_edit_response(inter, _loading_components(inter, "Carregando recargas..."))
            await _v2_edit_original(inter, _render_admin_list(inter))
            return

        if cid.startswith("SaldoMetodo_"):
            parts = cid.split("_", 2)
            if len(parts) < 3:
                return
            method = parts[1]
            topup_id = parts[2]
            topups = _load_topups()
            topup = topups.get(topup_id)
            if not isinstance(topup, dict) or topup.get("user_id") != str(inter.user.id):
                return await inter.response.send_message(
                    f"{negativo} Recarga nao encontrada.", ephemeral=True  # noqa: F403
                )
            if topup.get("status") != "draft":
                components = _render_user_payment(inter, {"id": topup_id, **topup})
                return await _v2_edit_response(inter, components)
            if method not in _available_methods():
                return await inter.response.send_message(
                    f"{negativo} Forma de pagamento indisponivel.", ephemeral=True  # noqa: F403
                )
            await _v2_edit_response(inter, _loading_components(inter, "Gerando PIX..."))
            qr_code, qr_url, meta = self._generate_payment({**topup, "id": topup_id}, method)
            if not qr_code:
                self._update_topup(topup_id, {"status": "error"})
                return await _v2_edit_response(inter, _error_components(inter, "Falha ao gerar pagamento."))
            updated = self._update_topup(
                topup_id,
                {
                    "status": "pending",
                    "method": method,
                    "payment": {
                        "copiacola": qr_code,
                        "qr_url": qr_url,
                        **meta,
                    },
                },
            )
            if updated and method in ("mercadopago", "efi"):
                self._track_task(updated["id"])
            components = _render_user_payment(inter, updated or topup)
            return await _v2_edit_original(inter, components)

        if cid.startswith("SaldoCancelar_"):
            topup_id = cid.replace("SaldoCancelar_", "")
            topups = _load_topups()
            topup = topups.get(topup_id)
            if not isinstance(topup, dict) or topup.get("user_id") != str(inter.user.id):
                return await inter.response.send_message(
                    f"{negativo} Recarga nao encontrada.", ephemeral=True  # noqa: F403
                )
            status = topup.get("status")
            if status not in ("draft", "pending"):
                return await inter.response.send_message(
                    f"{negativo} Esta recarga ja foi finalizada.", ephemeral=True  # noqa: F403
                )
            await _v2_edit_response(inter, _loading_components(inter, "Cancelando pagamento..."))
            await self._cancel_topup(
                topup_id,
                topup,
                "user_cancel",
                True,
                f"{negativo} Sua recarga foi cancelada.",  # noqa: F403
            )
            return await _v2_edit_original(inter, _success_components(inter, "Recarga cancelada."))

        if cid.startswith("SaldoRefresh_"):
            topup_id = cid.replace("SaldoRefresh_", "")
            topups = _load_topups()
            topup = topups.get(topup_id)
            if not isinstance(topup, dict) or topup.get("user_id") != str(inter.user.id):
                return await inter.response.send_message(
                    f"{negativo} Recarga nao encontrada.", ephemeral=True  # noqa: F403
                )
            components = _render_user_payment(inter, {"id": topup_id, **topup})
            return await _v2_edit_response(inter, components)

        if cid.startswith("SaldoCheck_"):
            topup_id = cid.replace("SaldoCheck_", "")
            topups = _load_topups()
            topup = topups.get(topup_id)
            if not isinstance(topup, dict) or topup.get("user_id") != str(inter.user.id):
                return await inter.response.send_message(
                    f"{negativo} Recarga nao encontrada.", ephemeral=True  # noqa: F403
                )
            if topup.get("status") != "pending":
                components = _render_user_payment(inter, {"id": topup_id, **topup})
                return await _v2_edit_response(inter, components)
            await _v2_edit_response(inter, _loading_components(inter, "Verificando pagamento..."))
            status = await self._check_payment_status(topup)
            if status == "approved":
                credited = self._apply_credit({"id": topup_id, **topup})
                await self._notify_user(
                    int(topup["user_id"]),
                    f"{positivo} Recarga aprovada! Creditos adicionados: `{_format_currency(credited)}`.",  # noqa: F403
                )
            elif status == "blocked":
                self._update_topup(topup_id, {"status": "blocked"})
            elif status == "cancelled":
                self._update_topup(topup_id, {"status": "expired"})
            updated = _load_topups().get(topup_id, topup)
            components = _render_user_payment(inter, {"id": topup_id, **updated})
            return await _v2_edit_original(inter, components)

        if cid.startswith("SaldoAdminApprove_"):
            if not verificar_permissao(inter.user.id):
                return await inter.response.send_message(
                    f"{negativo} Faltam permissoes.", ephemeral=True  # noqa: F403
                )
            topup_id = cid.replace("SaldoAdminApprove_", "")
            topups = _load_topups()
            topup = topups.get(topup_id)
            if not isinstance(topup, dict):
                return await inter.response.send_message(
                    f"{negativo} Recarga nao encontrada.", ephemeral=True  # noqa: F403
                )
            if topup.get("status") != "pending":
                components = _render_admin_detail(inter, {"id": topup_id, **topup})
                return await _v2_edit_response(inter, components)
            credited = self._apply_credit({"id": topup_id, **topup})
            await self._notify_user(
                int(topup["user_id"]),
                f"{positivo} Recarga aprovada manualmente. Creditos adicionados: `{_format_currency(credited)}`.",  # noqa: F403
            )
            updated = _load_topups().get(topup_id, topup)
            components = _render_admin_detail(inter, {"id": topup_id, **updated})
            return await _v2_edit_original(inter, components)

        if cid.startswith("SaldoAdminCancel_"):
            if not verificar_permissao(inter.user.id):
                return await inter.response.send_message(
                    f"{negativo} Faltam permissoes.", ephemeral=True  # noqa: F403
                )
            topup_id = cid.replace("SaldoAdminCancel_", "")
            topups = _load_topups()
            topup = topups.get(topup_id)
            if not isinstance(topup, dict):
                return await inter.response.send_message(
                    f"{negativo} Recarga nao encontrada.", ephemeral=True  # noqa: F403
                )
            if topup.get("status") not in ("pending", "draft"):
                components = _render_admin_detail(inter, {"id": topup_id, **topup})
                return await _v2_edit_response(inter, components)
            await _v2_edit_response(inter, _loading_components(inter, "Cancelando pagamento..."))
            await self._cancel_topup(
                topup_id,
                topup,
                "admin_cancel",
                True,
                f"{negativo} Sua recarga foi cancelada pela equipe.",  # noqa: F403
            )
            updated = _load_topups().get(topup_id, topup)
            components = _render_admin_detail(inter, {"id": topup_id, **updated})
            return await _v2_edit_original(inter, components)

        if cid.startswith("SaldoAdminCheck_"):
            if not verificar_permissao(inter.user.id):
                return await inter.response.send_message(
                    f"{negativo} Faltam permissoes.", ephemeral=True  # noqa: F403
                )
            topup_id = cid.replace("SaldoAdminCheck_", "")
            topups = _load_topups()
            topup = topups.get(topup_id)
            if not isinstance(topup, dict):
                return await inter.response.send_message(
                    f"{negativo} Recarga nao encontrada.", ephemeral=True  # noqa: F403
                )
            if topup.get("status") != "pending":
                components = _render_admin_detail(inter, {"id": topup_id, **topup})
                return await _v2_edit_response(inter, components)
            await _v2_edit_response(inter, _loading_components(inter, "Verificando pagamento..."))
            status = await self._check_payment_status(topup)
            if status == "approved":
                credited = self._apply_credit({"id": topup_id, **topup})
                await self._notify_user(
                    int(topup["user_id"]),
                    f"{positivo} Recarga aprovada. Creditos adicionados: `{_format_currency(credited)}`.",  # noqa: F403
                )
            elif status == "blocked":
                self._update_topup(topup_id, {"status": "blocked"})
            elif status == "cancelled":
                self._update_topup(topup_id, {"status": "expired"})
            updated = _load_topups().get(topup_id, topup)
            components = _render_admin_detail(inter, {"id": topup_id, **updated})
            return await _v2_edit_original(inter, components)
    @commands.Cog.listener("on_dropdown")
    async def SaldoDropdownListener(self, inter: disnake.MessageInteraction):
        if inter.component.custom_id != "SaldoSelecionarTopup":
            return
        if not verificar_permissao(inter.user.id):
            return await inter.response.send_message(
                f"{negativo} Faltam permissoes.", ephemeral=True  # noqa: F403
            )
        value = inter.values[0]
        if value == "none":
            return await inter.response.send_message(
                f"{negativo} Nenhuma recarga encontrada.", ephemeral=True  # noqa: F403
            )
        topups = _load_topups()
        topup = topups.get(value)
        if not isinstance(topup, dict):
            return await inter.response.send_message(
                f"{negativo} Recarga nao encontrada.", ephemeral=True  # noqa: F403
            )
        components = _render_admin_detail(inter, {"id": value, **topup})
        await _v2_edit_response(inter, components)


def setup(bot: commands.Bot):
    bot.add_cog(SaldoCommand(bot))
