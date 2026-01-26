import asyncio
import json
import os
import random
import string
import time
from datetime import datetime, timedelta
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
from Functions.Auditoria import audit_context, audit_write_json
from Functions.VerificarPerms import *  # noqa: F403


# =========================
# Arquivos / Configurações
# =========================

_DB_SALDOS = "Database/Saldo/saldos.json"
_DB_TOPUPS = "Database/Saldo/topups.json"
_DB_CONFIG = "Database/Saldo/config.json"

_DEFAULT_MAX_BALANCE = 1000.0
_DEFAULT_PAYMENT_TIMEOUT = 10 * 60  # 10 minutos

_ADMIN_PAGE_SIZE = 12
_USER_HISTORY_SIZE = 10

# Atualização ao vivo do painel do admin (lista)
_DEFAULT_ADMIN_LIVE_INTERVAL = 5  # segundos
_DEFAULT_ADMIN_LIVE_DURATION = 2 * 60  # 2 minutos

_SALDO_CUSTOM_ID_PREFIXES = (
    "SaldoAdminApprove_",
    "SaldoAdminCancel_",
    "SaldoAdminCheck_",
    "SaldoAdminLive_",
    "SaldoAdminRefresh_",
    "SaldoAdminSelect_",
    "SaldoAdminShowPix_",
    "SaldoCancelar_",
    "SaldoCheck_",
    "SaldoMetodo_",
    "SaldoRefresh_",
    "SaldoProof_",
    "SaldoUserBack_",
    "SaldoUserHistory_",
    "SaldoUserSelect_",
)
_SALDO_CUSTOM_ID_EXACT = {
    "GerenciarSistemaDeSaldo",
    "SaldoAdminList",
    "SaldoAdminSettings",
    "SaldoToggle",
    "SaldoWalletAdd",
    "SaldoWalletBack",
    "SaldoWalletRefresh",
}

_SALDO_ADMIN_PREFIXES = (
    "SaldoAdmin",
)
_SALDO_ADMIN_EXACT = {
    "GerenciarSistemaDeSaldo",
    "SaldoAdminList",
    "SaldoAdminSettings",
    "SaldoToggle",
}

def _is_saldo_custom_id(cid: str) -> bool:
    if not cid:
        return False
    if cid in _SALDO_CUSTOM_ID_EXACT:
        return True
    for prefix in _SALDO_CUSTOM_ID_PREFIXES:
        if cid.startswith(prefix):
            return True
    return False


def _is_saldo_admin_custom_id(cid: str) -> bool:
    if not cid:
        return False
    if cid in _SALDO_ADMIN_EXACT:
        return True
    for prefix in _SALDO_ADMIN_PREFIXES:
        if cid.startswith(prefix):
            return True
    return False


# =========================
# Utilidades de persistência
# =========================


def _ensure_parent(path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)


def _load_json(path: str, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(path: str, payload: Any) -> None:
    """
    Escrita atômica: escreve em arquivo temporário e faz replace.
    Evita ler JSON quebrado em leituras concorrentes.
    """
    def _writer(dest: str, data: Any) -> None:
        _ensure_parent(dest)
        tmp = f"{dest}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        os.replace(tmp, dest)

    audit_write_json(path, payload, writer=_writer)


def _now_utc() -> datetime:
    return datetime.utcnow()


def _now_iso() -> str:
    return _now_utc().replace(microsecond=0).isoformat()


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


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def _format_currency(value: float) -> str:
    return f"R${value:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _fmt_short_dt(iso: Optional[str]) -> str:
    dt = _parse_dt(iso)
    if dt == datetime.min:
        return "-"
    return dt.strftime("%d/%m %H:%M")


def _fmt_long_dt(iso: Optional[str]) -> str:
    dt = _parse_dt(iso)
    if dt == datetime.min:
        return "-"
    return dt.strftime("%d/%m/%Y %H:%M:%S")


def _human_ttl(seconds: int) -> str:
    if seconds <= 0:
        return "00:00"
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


# =========================
# Banco: Saldo / Recargas
# =========================


def _load_saldos() -> Dict[str, Dict[str, Dict[str, Any]]]:
    data = _load_json(_DB_SALDOS, {})
    return data if isinstance(data, dict) else {}


def _save_saldos(data: Dict[str, Dict[str, Dict[str, Any]]]) -> None:
    _save_json(_DB_SALDOS, data)


def _load_topups() -> Dict[str, Dict[str, Any]]:
    data = _load_json(_DB_TOPUPS, {})
    return data if isinstance(data, dict) else {}


def _save_topups(data: Dict[str, Dict[str, Any]]) -> None:
    _save_json(_DB_TOPUPS, data)


def _load_config() -> Dict[str, Any]:
    data = _load_json(_DB_CONFIG, {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("enabled", True)
    data.setdefault("max_balance", _DEFAULT_MAX_BALANCE)
    data.setdefault("payment_timeout", _DEFAULT_PAYMENT_TIMEOUT)
    data.setdefault("admin_live_interval", _DEFAULT_ADMIN_LIVE_INTERVAL)
    data.setdefault("admin_live_duration", _DEFAULT_ADMIN_LIVE_DURATION)
    return data


def _save_config(data: Dict[str, Any]) -> None:
    _save_json(_DB_CONFIG, data)


def _saldo_enabled() -> bool:
    return bool(_load_config().get("enabled", True))


def _max_balance() -> float:
    return _safe_float(_load_config().get("max_balance", _DEFAULT_MAX_BALANCE), _DEFAULT_MAX_BALANCE)


def _payment_timeout() -> int:
    try:
        return int(_load_config().get("payment_timeout", _DEFAULT_PAYMENT_TIMEOUT))
    except Exception:
        return _DEFAULT_PAYMENT_TIMEOUT


def _admin_live_interval() -> int:
    try:
        return int(_load_config().get("admin_live_interval", _DEFAULT_ADMIN_LIVE_INTERVAL))
    except Exception:
        return _DEFAULT_ADMIN_LIVE_INTERVAL


def _admin_live_duration() -> int:
    try:
        return int(_load_config().get("admin_live_duration", _DEFAULT_ADMIN_LIVE_DURATION))
    except Exception:
        return _DEFAULT_ADMIN_LIVE_DURATION


def _get_balance(data: Dict[str, Dict[str, Dict[str, Any]]], guild_id: str, user_id: str) -> float:
    guild = data.get(guild_id, {})
    entry = guild.get(user_id, {})
    return _safe_float(entry.get("saldo", 0.0), 0.0)


def _set_balance(
    data: Dict[str, Dict[str, Dict[str, Any]]],
    guild_id: str,
    user_id: str,
    balance: float,
) -> None:
    guild = data.setdefault(guild_id, {})
    guild[user_id] = {"saldo": round(balance, 2), "updated_at": _now_iso()}


def _available_methods() -> List[str]:
    forms = ObterFormasPagamento()
    methods: List[str] = []

    mp = forms.get("mercadopago", {}) if isinstance(forms, dict) else {}
    efi = forms.get("efi", {}) if isinstance(forms, dict) else {}
    semi = forms.get("semiauto", {}) if isinstance(forms, dict) else {}

    if mp.get("habilitado") and mp.get("configurado"):
        methods.append("mercadopago")
    if efi.get("habilitado") and efi.get("configurado"):
        methods.append("efi")
    if semi.get("habilitado") and semi.get("configurado") and semi.get("chavePix"):
        methods.append("semiauto")
    return methods


# =========================
# Formatação: método / status
# =========================


def _status_text(status: str) -> str:
    mapping = {
        "draft": f"{carregarAnimado} `Aguardando metodo`",  # noqa: F403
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
    labels = {"mercadopago": "Mercado Pago", "efi": "Efi Bank", "semiauto": "Semi Auto"}
    return labels.get(method or "", "-")


def _method_emoji(method: Optional[str]) -> str:
    mapping = {
        "mercadopago": mercadopagoE,  # noqa: F403
        "efi": efibankE,  # noqa: F403
        "semiauto": recibo,  # noqa: F403
    }
    return mapping.get(method or "", carteira)  # noqa: F403


def _expires_at(topup: Dict[str, Any]) -> Optional[datetime]:
    created = _parse_dt(topup.get("created_at"))
    if created == datetime.min:
        return None
    return created + timedelta(seconds=_payment_timeout())


def _expires_in_seconds(topup: Dict[str, Any]) -> Optional[int]:
    if topup.get("status") != "pending":
        return None
    exp = _expires_at(topup)
    if not exp:
        return None
    return int((exp - _now_utc()).total_seconds())


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 3)] + "..."


def _latest_proof(topup: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    proofs = topup.get("proofs")
    if isinstance(proofs, list):
        for entry in reversed(proofs):
            if isinstance(entry, dict):
                return entry
    return None


def _format_proof_block(topup: Dict[str, Any]) -> str:
    proof = _latest_proof(topup)
    if not proof:
        return "```\nNenhum comprovante enviado.\n```"
    lines: List[str] = []
    at = _fmt_long_dt(proof.get("at"))
    if at and at != "-":
        lines.append(f"Enviado em: {at}")
    content = str(proof.get("content") or "").strip()
    note = str(proof.get("note") or "").strip()
    if content:
        lines.append(f"Comprovante: {_truncate(content, 800)}")
    if note:
        lines.append(f"Obs: {_truncate(note, 400)}")
    return "```\n" + "\n".join(lines) + "\n```"


def _get_proof_channel_id() -> Optional[int]:
    canais = _load_json("Database/Server/canais.json", {})
    if not isinstance(canais, dict):
        return None
    for key in ("vendas", "logs", "sistema", "tickets"):
        value = canais.get(key)
        if value:
            try:
                return int(value)
            except Exception:
                continue
    return None


# =========================
# UI helpers (Components v2)
# =========================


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
    user_obj = getattr(inter_or_guild, "user", None)
    if user_obj and getattr(user_obj, "display_avatar", None):
        return user_obj.display_avatar.url
    return "https://cdn.discordapp.com/embed/avatars/0.png"


def _section_with_thumb(text: str, inter_or_guild: Any) -> ui.UIComponent:
    url = _thumb_url(inter_or_guild)
    if url:
        return ui.Section(ui.TextDisplay(text), accessory=ui.Thumbnail(url))
    return ui.TextDisplay(text)


def _ui_header(inter: Any, title: str, subtitle: str = "") -> ui.UIComponent:
    if subtitle:
        return _section_with_thumb(f"**{title}**\n-# {subtitle}", inter)
    return _section_with_thumb(f"**{title}**", inter)


def _loading_components(inter: Any, text: str) -> List[ui.UIComponent]:
    return [ui.Container(_ui_header(inter, f"{carregarAnimado} {text}"))]  # noqa: F403


def _error_components(inter: Any, text: str) -> List[ui.UIComponent]:
    return [ui.Container(_ui_header(inter, f"{negativo} {text}"))]  # noqa: F403


def _success_components(inter: Any, text: str) -> List[ui.UIComponent]:
    return [ui.Container(_ui_header(inter, f"{positivo} {text}"))]  # noqa: F403


async def _v2_edit_response(inter: disnake.MessageInteraction, components: List[ui.UIComponent]) -> None:
    await inter.response.edit_message(embeds=[], components=components)


async def _v2_edit_original(inter: disnake.MessageInteraction, components: List[ui.UIComponent]) -> None:
    await inter.edit_original_message(embeds=[], components=components)


async def _toast(inter: disnake.MessageInteraction, content: str) -> None:
    try:
        await inter.followup.send(content=content, ephemeral=True)
    except Exception:
        pass


# =========================
# UI: Admin (Dashboard / Lista / Detalhes)
# =========================


def _sum_balances_for_guild(saldos: Dict[str, Dict[str, Dict[str, Any]]], guild_id: str) -> Tuple[float, int]:
    total = 0.0
    users = 0
    guild = saldos.get(guild_id, {})
    if not isinstance(guild, dict):
        return 0.0, 0
    for entry in guild.values():
        if not isinstance(entry, dict):
            continue
        val = _safe_float(entry.get("saldo", 0.0), 0.0)
        if val > 0:
            users += 1
        total += val
    return total, users


def _count_topups_for_guild(
    topups: Dict[str, Dict[str, Any]],
    guild_id: str,
) -> Dict[str, int]:
    counts: Dict[str, int] = {
        "draft": 0,
        "pending": 0,
        "paid": 0,
        "cancelled": 0,
        "expired": 0,
        "blocked": 0,
        "error": 0,
        "total": 0,
    }
    for entry in topups.values():
        if not isinstance(entry, dict):
            continue
        if entry.get("guild_id") != guild_id:
            continue
        status = entry.get("status", "pending")
        counts["total"] += 1
        if status in counts:
            counts[status] += 1
        else:
            counts["error"] += 1
    return counts


def _render_admin_dashboard(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    cfg = _load_config()
    enabled = bool(cfg.get("enabled", True))

    guild_id = str(inter.guild.id) if inter.guild else "0"

    saldos = _load_saldos()
    topups = _load_topups()

    total_balance, users_with_balance = _sum_balances_for_guild(saldos, guild_id)
    counts = _count_topups_for_guild(topups, guild_id)

    forms = ObterFormasPagamento()
    mp = forms.get("mercadopago", {}) if isinstance(forms, dict) else {}
    efi = forms.get("efi", {}) if isinstance(forms, dict) else {}
    semi = forms.get("semiauto", {}) if isinstance(forms, dict) else {}

    mp_on = bool(mp.get("habilitado") and mp.get("configurado"))
    efi_on = bool(efi.get("habilitado") and efi.get("configurado"))
    semi_on = bool(semi.get("habilitado") and semi.get("configurado") and semi.get("chavePix"))

    summary = (
        f"{carteira} **Sistema:** {_gateway_status(enabled)}\n"  # noqa: F403
        f"{dollar} **Saldo total (servidor):** `{_format_currency(total_balance)}`\n"  # noqa: F403
        f"{users} **Usuarios com saldo:** `{users_with_balance}`\n"  # noqa: F403
        f"{clock} **Pendentes:** `{counts['pending']}` | "  # noqa: F403
        f"{positivo} **Pagas:** `{counts['paid']}` | "  # noqa: F403
        f"{negativo} **Finalizadas:** `{counts['cancelled'] + counts['expired'] + counts['blocked']}`\n"  # noqa: F403
        f"{mercadopagoE} **Mercado Pago:** {_gateway_status(mp_on)}\n"  # noqa: F403
        f"{efibankE} **Efi Bank:** {_gateway_status(efi_on)}\n"  # noqa: F403
        f"{recibo} **Semi Auto:** {_gateway_status(semi_on)}\n"  # noqa: F403
        f"{config2} **Limites:** Max `{_format_currency(_max_balance())}` | "  # noqa: F403
        f"{clock} **Timeout:** `{int(_payment_timeout()/60)}min`\n"  # noqa: F403
        f"{clock} **Live:** `{_admin_live_interval()}s` | `{int(_admin_live_duration()/60)}min`"  # noqa: F403
    )

    toggle_label = "Desativar sistema" if enabled else "Ativar sistema"
    toggle_style = disnake.ButtonStyle.danger if enabled else disnake.ButtonStyle.success
    toggle_emoji = desligado if enabled else ligado

    return [
        ui.Container(
            _ui_header(inter, "Painel do Saldo (Admin)", "Monitoramento e gestao de recargas em tempo real."),
            ui.Separator(),
            ui.TextDisplay(summary),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    label=f"Pendentes ({counts['pending']})",
                    emoji=clock,  # noqa: F403
                    custom_id="SaldoAdminList_pending_0",
                    style=disnake.ButtonStyle.primary,
                ),
                ui.Button(
                    label="Todas",
                    emoji=db,  # noqa: F403
                    custom_id="SaldoAdminList_all_0",
                    style=disnake.ButtonStyle.secondary,
                ),
                ui.Button(
                    label="Pagas",
                    emoji=positivo,  # noqa: F403
                    custom_id="SaldoAdminList_paid_0",
                    style=disnake.ButtonStyle.secondary,
                ),
                ui.Button(
                    label="Finalizadas",
                    emoji=negativo,  # noqa: F403
                    custom_id="SaldoAdminList_final_0",
                    style=disnake.ButtonStyle.secondary,
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    label=toggle_label,
                    emoji=toggle_emoji,  # noqa: F403
                    custom_id="SaldoToggle",
                    style=toggle_style,
                ),
                ui.Button(
                    label="Configurar",
                    emoji=config2,  # noqa: F403
                    custom_id="SaldoAdminSettings",
                    style=disnake.ButtonStyle.secondary,
                ),
                ui.Button(
                    label="Atualizar",
                    emoji=atualizado,  # noqa: F403
                    custom_id="GerenciarSistemaDeSaldo",
                    style=disnake.ButtonStyle.secondary,
                ),
                ui.Button(
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id="GerenciarPainelVendas",
                    style=disnake.ButtonStyle.secondary,
                ),
            ),
        )
    ]


def _filter_topups_for_admin(
    topups: Dict[str, Dict[str, Any]],
    guild_id: str,
    filter_key: str,
) -> List[Tuple[str, Dict[str, Any]]]:
    # filter_key: pending / all / paid / final / draft
    filtered: List[Tuple[str, Dict[str, Any]]] = []
    for topup_id, entry in topups.items():
        if not isinstance(entry, dict):
            continue
        if entry.get("guild_id") != guild_id:
            continue
        status = entry.get("status", "pending")
        if filter_key == "all":
            pass
        elif filter_key == "final":
            if status not in ("cancelled", "expired", "blocked"):
                continue
        else:
            if status != filter_key:
                continue
        clone = dict(entry)
        clone["id"] = topup_id
        filtered.append((topup_id, clone))

    filtered.sort(key=lambda item: _parse_dt(item[1].get("created_at")), reverse=True)
    return filtered


def _render_admin_list(
    inter: disnake.MessageInteraction,
    filter_key: str = "pending",
    page: int = 0,
    live: bool = False,
    live_until_iso: Optional[str] = None,
) -> List[ui.UIComponent]:
    topups = _load_topups()
    guild_id = str(inter.guild.id) if inter.guild else "0"

    items = _filter_topups_for_admin(topups, guild_id, filter_key)
    total = len(items)

    page_size = _ADMIN_PAGE_SIZE
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = max(0, min(page, total_pages - 1))
    start = page * page_size
    end = start + page_size
    page_items = items[start:end]

    # Header / summary
    filter_name_map = {
        "pending": "Pendentes",
        "paid": "Pagas",
        "final": "Finalizadas",
        "draft": "Rascunhos",
        "all": "Todas",
    }
    filter_name = filter_name_map.get(filter_key, filter_key)

    live_emoji = ligado if live else desligado
    if live:
        live_tag = f"{live_emoji} **LIVE**"
        if live_until_iso:
            live_tag += f" | {clock} ate `{_fmt_short_dt(live_until_iso)}`"
    else:
        live_tag = f"{live_emoji} Live desligado"

    counts = _count_topups_for_guild(topups, guild_id)
    summary = (
        f"{clock} **Pendentes:** `{counts['pending']}` | "  # noqa: F403
        f"{positivo} **Pagas:** `{counts['paid']}` | "  # noqa: F403
        f"{negativo} **Finalizadas:** `{counts['cancelled'] + counts['expired'] + counts['blocked']}`\n"  # noqa: F403
        f"{fields} **Lista:** `{filter_name}` | Pagina `{page + 1}/{total_pages}` | Itens `{total}`\n"  # noqa: F403
        f"{live_tag}\n"
        f"-# Dica: ative o LIVE para atualizar automaticamente."
    )

    # Body
    if not page_items:
        body = "```\nSem recargas neste filtro.\n```"
    else:
        lines: List[str] = []
        header = f"{'#':<2} {'Data':<11} {'TTL':<5} {'St':<9} {'Valor':<12} {'Metodo':<11} {'Usuario':<18} {'ID':<12}"
        lines.append(header)
        lines.append("-" * len(header))
        for idx, (topup_id, entry) in enumerate(page_items, start=1 + start):
            created = _fmt_short_dt(entry.get("created_at"))
            status = entry.get("status", "pending")
            ttl = _expires_in_seconds(entry)
            ttl_txt = _human_ttl(ttl) if isinstance(ttl, int) else "--:--"
            amount = _format_currency(_safe_float(entry.get("amount", 0.0), 0.0))
            method = _method_label(entry.get("method"))
            user_id = str(entry.get("user_id") or "-")
            user_txt = user_id
            if user_id.isdigit():
                user_txt = f"<@{user_id}>"
            short_id = topup_id[:12]
            status_short = status.upper()[:9]
            line = (
                f"{idx:<2} {created:<11} {ttl_txt:<5} {status_short:<9} "
                f"{amount:<12} {method:<11} {user_txt:<18} {short_id:<12}"
            )
            lines.append(line)
        body = "```\n" + "\n".join(lines) + "\n```"

    # Select options
    options: List[disnake.SelectOption] = []
    for topup_id, entry in page_items[:25]:
        amount = _format_currency(_safe_float(entry.get("amount", 0.0), 0.0))
        status = entry.get("status", "pending")
        user_id = str(entry.get("user_id") or "-")
        label = f"{amount} | {user_id}"
        desc = f"{_method_label(entry.get('method'))} | {status} | {_fmt_short_dt(entry.get('created_at'))}"
        options.append(disnake.SelectOption(label=label[:100], value=topup_id, description=desc[:100]))

    select = ui.StringSelect(
        custom_id=f"SaldoAdminSelect_{filter_key}_{page}",
        placeholder="Abrir detalhes de uma recarga...",
        options=options if options else [disnake.SelectOption(label="Sem recargas", value="none")],
        min_values=1,
        max_values=1,
        disabled=not bool(options),
    )

    # Buttons
    prev_disabled = page <= 0
    next_disabled = page >= total_pages - 1

    live_label = "LIVE: ON" if live else "LIVE: OFF"
    live_style = disnake.ButtonStyle.success if live else disnake.ButtonStyle.secondary

    return [
        ui.Container(
            _ui_header(inter, f"{carteira} Recargas | {filter_name}", "Gerencie, verifique e cancele recargas."),
            ui.Separator(),
            ui.TextDisplay(summary),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    label=f"Pendentes ({counts['pending']})",
                    emoji=clock,  # noqa: F403
                    custom_id="SaldoAdminList_pending_0",
                    style=disnake.ButtonStyle.primary if filter_key == "pending" else disnake.ButtonStyle.secondary,
                ),
                ui.Button(
                    label=f"Pagas ({counts['paid']})",
                    emoji=positivo,  # noqa: F403
                    custom_id="SaldoAdminList_paid_0",
                    style=disnake.ButtonStyle.primary if filter_key == "paid" else disnake.ButtonStyle.secondary,
                ),
                ui.Button(
                    label=f"Finalizadas ({counts['cancelled'] + counts['expired'] + counts['blocked']})",
                    emoji=negativo,  # noqa: F403
                    custom_id="SaldoAdminList_final_0",
                    style=disnake.ButtonStyle.primary if filter_key == "final" else disnake.ButtonStyle.secondary,
                ),
                ui.Button(
                    label=f"Rascunhos ({counts['draft']})",
                    emoji=save,  # noqa: F403
                    custom_id="SaldoAdminList_draft_0",
                    style=disnake.ButtonStyle.primary if filter_key == "draft" else disnake.ButtonStyle.secondary,
                ),
                ui.Button(
                    label=f"Todas ({counts['total']})",
                    emoji=db,  # noqa: F403
                    custom_id="SaldoAdminList_all_0",
                    style=disnake.ButtonStyle.primary if filter_key == "all" else disnake.ButtonStyle.secondary,
                ),
            ),
            ui.Separator(),
            ui.TextDisplay(body),
            ui.Separator(),
            ui.ActionRow(select),
            ui.ActionRow(
                ui.Button(
                    label="Anterior",
                    emoji=voltar,  # noqa: F403
                    custom_id=f"SaldoAdminList_{filter_key}_{page-1}",
                    style=disnake.ButtonStyle.secondary,
                    disabled=prev_disabled,
                ),
                ui.Button(
                    label="Proximo",
                    emoji=arrow,  # noqa: F403
                    custom_id=f"SaldoAdminList_{filter_key}_{page+1}",
                    style=disnake.ButtonStyle.secondary,
                    disabled=next_disabled,
                ),
                ui.Button(
                    label="Atualizar",
                    emoji=atualizado,  # noqa: F403
                    custom_id=f"SaldoAdminRefresh_{filter_key}_{page}",
                    style=disnake.ButtonStyle.primary,
                ),
                ui.Button(
                    label=live_label,
                    emoji=live_emoji,  # noqa: F403
                    custom_id=f"SaldoAdminLive_{filter_key}_{page}",
                    style=live_style,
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


def _render_admin_detail(
    inter: disnake.MessageInteraction,
    topup: Dict[str, Any],
    back_filter: str = "pending",
    back_page: int = 0,
) -> List[ui.UIComponent]:
    amount = _safe_float(topup.get("amount", 0.0), 0.0)
    status = str(topup.get("status", "pending"))
    method = topup.get("method")
    user_id = str(topup.get("user_id") or "-")

    created = topup.get("created_at")
    paid_at = topup.get("paid_at")
    cancelled_at = topup.get("cancelled_at")
    credited = _safe_float(topup.get("credited", 0.0), 0.0)

    payment = topup.get("payment") or {}
    pix_code = str(payment.get("copiacola") or "")
    qr_url = str(payment.get("qr_url") or "")
    payment_id = payment.get("payment_id")
    txid = payment.get("txid")

    ttl = _expires_in_seconds(topup)
    ttl_txt = _human_ttl(ttl) if isinstance(ttl, int) else "--:--"

    # Histórico
    history = topup.get("history")
    history_lines: List[str] = []
    if isinstance(history, list):
        for h in history[-6:][::-1]:
            if not isinstance(h, dict):
                continue
            at = _fmt_short_dt(h.get("at"))
            ev = h.get("event") or "update"
            if ev == "status":
                history_lines.append(f"{at} | {h.get('from')} -> {h.get('to')} ({h.get('by')})")
            else:
                history_lines.append(f"{at} | {ev} ({h.get('by')})")
    history_block = "```\nSem historico.\n```" if not history_lines else "```\n" + "\n".join(history_lines) + "\n```"

    header_title = f"{carteira} Admin | Recarga {topup.get('id', '-')}"
    header_sub = "Detalhes, acoes e auditoria."
    info = (
        f"{user} **Usuario:** <@{user_id}> (`{user_id}`)\n"  # noqa: F403
        f"{carteira} **Valor:** `{_format_currency(amount)}`\n"  # noqa: F403
        f"{_method_emoji(method)} **Metodo:** `{_method_label(method)}`\n"
        f"{clock} **Status:** {_status_text(status)}\n"  # noqa: F403
        f"{clock} **Tempo restante:** `{ttl_txt}`\n"  # noqa: F403
        f"{clock} **Criado em:** `{_fmt_long_dt(created)}`\n"  # noqa: F403
        f"{positivo} **Pago em:** `{_fmt_long_dt(paid_at)}` | {dollar} **Credito:** `{_format_currency(credited)}`\n"  # noqa: F403
        f"{negativo} **Cancelado em:** `{_fmt_long_dt(cancelled_at)}`\n"  # noqa: F403
        f"{fields} **Meta:** payment_id `{payment_id or '-'}` | txid `{txid or '-'}`"  # noqa: F403
    )

    proof_block = ""
    if method == "semiauto" or _latest_proof(topup):
        proof_block = _format_proof_block(topup)

    # Ações
    actions: List[ui.Button] = []
    if status == "pending":
        if method in ("mercadopago", "efi"):
            actions.append(
                ui.Button(
                    label="Verificar",
                    emoji=lupa,  # noqa: F403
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

    if pix_code:
        actions.append(
            ui.Button(
                label="Mostrar PIX",
                emoji=pix,  # noqa: F403
                custom_id=f"SaldoAdminShowPix_{topup.get('id')}",
                style=disnake.ButtonStyle.secondary,
            )
        )

    if qr_url:
        actions.append(
            ui.Button(
                label="Abrir QR",
                style=disnake.ButtonStyle.link,
                url=qr_url,
            )
        )

    actions.append(
        ui.Button(
            label="Voltar",
            emoji=voltar,  # noqa: F403
            custom_id=f"SaldoAdminList_{back_filter}_{back_page}",
            style=disnake.ButtonStyle.secondary,
        )
    )

    rows: List[ui.UIComponent] = []
    for i in range(0, len(actions), 5):
        rows.append(ui.ActionRow(*actions[i : i + 5]))

    container_items: List[ui.UIComponent] = [
        _ui_header(inter, header_title, header_sub),
        ui.Separator(),
        ui.TextDisplay(info),
        ui.Separator(),
    ]

    if proof_block:
        container_items.extend(
            [
                ui.TextDisplay(f"{recibo} **Comprovante**\n{proof_block}"),  # noqa: F403
                ui.Separator(),
            ]
        )

    container_items.append(ui.TextDisplay(f"**Historico (ultimos eventos)**\n{history_block}"))
    container_items.append(ui.Separator())
    container_items.extend(rows)

    return [
        ui.Container(
            *container_items,
        )
    ]


# =========================
# UI: Usuário (Fluxo /saldo)
# =========================


def _render_user_wallet(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    guild_id = str(inter.guild.id) if inter.guild else "0"
    user_id = str(inter.user.id) if getattr(inter, "user", None) else "0"

    cfg = _load_config()
    enabled = bool(cfg.get("enabled", True))

    saldos = _load_saldos()
    entry = saldos.get(guild_id, {}).get(user_id, {}) if isinstance(saldos.get(guild_id, {}), dict) else {}
    balance = _safe_float(entry.get("saldo", 0.0), 0.0)
    updated_at = entry.get("updated_at")

    max_bal = _max_balance()
    allowed = max(0.0, round(max_bal - balance, 2))

    topups = _load_topups()
    items: List[Tuple[str, Dict[str, Any]]] = []
    for topup_id, value in topups.items():
        if not isinstance(value, dict):
            continue
        if value.get("guild_id") != guild_id:
            continue
        if str(value.get("user_id")) != user_id:
            continue
        clone = dict(value)
        clone["id"] = topup_id
        items.append((topup_id, clone))
    items.sort(key=lambda it: _parse_dt(it[1].get("created_at")), reverse=True)

    pending = sum(1 for _, entry in items if str(entry.get("status")) in {"draft", "pending"})
    total = len(items)

    if not items:
        recent_block = "```\nNenhuma recarga encontrada.\n```"
    else:
        lines = []
        header = f"{'Data':<11} {'Status':<9} {'Valor':<12} {'Metodo':<11}"
        lines.append(header)
        lines.append("-" * len(header))
        for _, entry in items[:3]:
            created = _fmt_short_dt(entry.get("created_at"))
            status = str(entry.get("status", "pending")).upper()[:9]
            amount = _format_currency(_safe_float(entry.get("amount", 0.0), 0.0))
            method = _method_label(entry.get("method"))
            lines.append(f"{created:<11} {status:<9} {amount:<12} {method:<11}")
        recent_block = "```\n" + "\n".join(lines) + "\n```"

    details_lines = [
        f"{carteira} **Saldo atual:** `{_format_currency(balance)}`",  # noqa: F403
        f"{dollar} **Disponivel para recarga:** `{_format_currency(allowed)}`",  # noqa: F403
        f"{config2} **Limite:** `{_format_currency(max_bal)}`",  # noqa: F403
        f"{clock} **Atualizado:** `{_fmt_long_dt(updated_at)}`",  # noqa: F403
        f"{clock} **Pendentes:** `{pending}` | {db} **Recargas:** `{total}`",  # noqa: F403
        f"{carteira} **Sistema:** {_gateway_status(enabled)}",  # noqa: F403
    ]
    if not enabled:
        details_lines.append(f"{negativo} Sistema de saldo desativado no momento.")  # noqa: F403

    return [
        ui.Container(
            _ui_header(inter, f"{carteira} Carteira | Meu saldo", "Resumo do saldo e recargas."),  # noqa: F403
            ui.Separator(),
            ui.TextDisplay("\n".join(details_lines)),
            ui.Separator(),
            ui.TextDisplay(f"{db} **Ultimas recargas**\n{recent_block}"),  # noqa: F403
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    label="Adicionar saldo",
                    emoji=mais2,  # noqa: F403
                    custom_id="SaldoWalletAdd",
                    style=disnake.ButtonStyle.primary,
                    disabled=not enabled,
                ),
                ui.Button(
                    label="Minhas recargas",
                    emoji=db,  # noqa: F403
                    custom_id="SaldoUserHistory_wallet",
                    style=disnake.ButtonStyle.secondary,
                ),
                ui.Button(
                    label="Atualizar",
                    emoji=atualizado,  # noqa: F403
                    custom_id="SaldoWalletRefresh",
                    style=disnake.ButtonStyle.secondary,
                ),
            ),
        )
    ]


def _render_user_method_select(
    inter: disnake.MessageInteraction,
    topup: Dict[str, Any],
    methods: List[str],
    balance: float,
) -> List[ui.UIComponent]:
    amount = _safe_float(topup.get("amount", 0.0), 0.0)
    max_bal = _max_balance()

    after = min(max_bal, balance + amount)
    ttl = int(_payment_timeout() / 60)

    header = f"{carteira} Carteira | Adicionar saldo"
    subtitle = "Escolha a forma de pagamento para gerar o PIX."

    details = (
        f"{carteira} **Saldo atual:** `{_format_currency(balance)}`\n"  # noqa: F403
        f"{dollar} **Recarga:** `{_format_currency(amount)}`\n"  # noqa: F403
        f"{mais2} **Apos credito:** `{_format_currency(after)}`\n"  # noqa: F403
        f"{config2} **Limite maximo:** `{_format_currency(max_bal)}` | {clock} **Expira em:** `{ttl}min`"  # noqa: F403
    )

    method_buttons: List[ui.Button] = []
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

    action_rows: List[ui.UIComponent] = []
    if method_buttons:
        action_rows.append(ui.ActionRow(*method_buttons[:5]))

    action_rows.append(
        ui.ActionRow(
            ui.Button(
                label="Cancelar",
                emoji=apagar,  # noqa: F403
                custom_id=f"SaldoCancelar_{topup['id']}",
                style=disnake.ButtonStyle.secondary,
            ),
            ui.Button(
                label="Minhas recargas",
                emoji=db,  # noqa: F403
                custom_id=f"SaldoUserHistory_{topup['id']}",
                style=disnake.ButtonStyle.secondary,
            ),
        )
    )

    tips_lines = ["-# Pagamentos aprovados liberam o saldo automaticamente."]
    if "semiauto" in methods:
        tips_lines.append("-# Semi Auto exige comprovante e aprovacao manual.")
    if any(m in methods for m in ("mercadopago", "efi")):
        tips_lines.append("-# Caso o pagamento nao caia, clique em **Verificar pagamento**.")
    tips_text = f"{wand} **Dicas**\n" + "\n".join(tips_lines)  # noqa: F403

    return [
        ui.Container(
            _ui_header(inter, header, subtitle),
            ui.Separator(),
            ui.TextDisplay(details),
            ui.Separator(),
            ui.TextDisplay(tips_text),
            ui.Separator(),
            *action_rows,
        )
    ]


def _render_user_payment(inter: disnake.MessageInteraction, topup: Dict[str, Any]) -> List[ui.UIComponent]:
    amount = _safe_float(topup.get("amount", 0.0), 0.0)
    status = str(topup.get("status", "pending"))
    method = topup.get("method")

    payment = topup.get("payment") or {}
    pix_code = str(payment.get("copiacola") or "")
    qr_url = str(payment.get("qr_url") or "")

    created = topup.get("created_at")
    paid_at = topup.get("paid_at")
    credited = _safe_float(topup.get("credited", 0.0), 0.0)

    proof = _latest_proof(topup)
    proof_block = ""
    if method == "semiauto" or proof:
        proof_block = _format_proof_block(topup)

    ttl = _expires_in_seconds(topup)
    ttl_txt = _human_ttl(ttl) if isinstance(ttl, int) else "--:--"

    title_map = {
        "pending": "PIX gerado",
        "paid": "Recarga aprovada",
        "cancelled": "Recarga cancelada",
        "expired": "Recarga expirada",
        "blocked": "Pagamento bloqueado",
        "error": "Falha na recarga",
        "draft": "Escolha a forma de pagamento",
    }
    header = f"{carteira} Carteira | {title_map.get(status, 'Recarga')}"
    subtitle = "Use o QR Code ou o PIX copia e cola."

    info = (
        f"{_method_emoji(method)} **Metodo:** `{_method_label(method)}`\n"
        f"{carteira} **Valor:** `{_format_currency(amount)}`\n"  # noqa: F403
        f"{clock} **Status:** {_status_text(status)}\n"  # noqa: F403
        f"{clock} **Tempo restante:** `{ttl_txt}`\n"  # noqa: F403
        f"{clock} **Criado em:** `{_fmt_long_dt(created)}`\n"  # noqa: F403
        f"{positivo} **Pago em:** `{_fmt_long_dt(paid_at)}` | {dollar} **Credito:** `{_format_currency(credited)}`"  # noqa: F403
    )

    if proof:
        info += f"\n{recibo} **Comprovante enviado:** `{_fmt_long_dt(proof.get('at'))}`"  # noqa: F403

    pix_block = "```\nSem copia e cola.\n```" if not pix_code else f"```\n{pix_code}\n```"

    if method == "semiauto":
        help_text = (
            f"{recibo} **Pagamento Semi Auto**\n"  # noqa: F403
            "-# Envie o comprovante para a equipe aprovar sua recarga.\n"
            "-# A aprovacao e manual e pode levar alguns minutos."
        )
    else:
        help_text = (
            f"{recibo} **Precisa de ajuda?**\n"  # noqa: F403
            "-# Se voce pagou e ainda esta pendente, aguarde 1-2 minutos e clique em **Verificar pagamento**.\n"
            "-# Em caso de erro, gere um novo PIX com `/saldo`."
        )

    buttons: List[ui.Button] = []

    if status == "pending":
        if method == "semiauto":
            proof_label = "Enviar comprovante" if not proof else "Reenviar comprovante"
            buttons.append(
                ui.Button(
                    label=proof_label,
                    emoji=recibo,  # noqa: F403
                    custom_id=f"SaldoProof_{topup['id']}",
                    style=disnake.ButtonStyle.primary,
                )
            )
        elif method in ("mercadopago", "efi"):
            buttons.append(
                ui.Button(
                    label="Verificar pagamento",
                    emoji=lupa,  # noqa: F403
                    custom_id=f"SaldoCheck_{topup['id']}",
                    style=disnake.ButtonStyle.secondary,
                )
            )

    buttons.append(
        ui.Button(
            label="Atualizar",
            emoji=atualizado,  # noqa: F403
            custom_id=f"SaldoRefresh_{topup['id']}",
            style=disnake.ButtonStyle.secondary,
        )
    )

    if status in ("draft", "pending"):
        buttons.append(
            ui.Button(
                label="Cancelar",
                emoji=apagar,  # noqa: F403
                custom_id=f"SaldoCancelar_{topup['id']}",
                style=disnake.ButtonStyle.danger,
            )
        )

    buttons.append(
        ui.Button(
            label="Minhas recargas",
            emoji=db,  # noqa: F403
            custom_id=f"SaldoUserHistory_{topup['id']}",
            style=disnake.ButtonStyle.secondary,
        )
    )

    if qr_url:
        buttons.append(
            ui.Button(
                label="Abrir QR",
                style=disnake.ButtonStyle.link,
                url=qr_url,
            )
        )

    rows: List[ui.UIComponent] = []
    for i in range(0, len(buttons), 5):
        rows.append(ui.ActionRow(*buttons[i : i + 5]))

    components: List[ui.UIComponent] = []

    if qr_url:
        components.append(ui.MediaGallery(disnake.MediaGalleryItem(qr_url)))

    container_items: List[ui.UIComponent] = [
        _ui_header(inter, header, subtitle),
        ui.Separator(),
        ui.TextDisplay(info),
        ui.Separator(),
        ui.TextDisplay(f"{pix} **PIX copia e cola**\n{pix_block}"),
    ]

    if proof_block:
        container_items.extend(
            [
                ui.Separator(),
                ui.TextDisplay(f"{recibo} **Comprovante**\n{proof_block}"),  # noqa: F403
            ]
        )

    container_items.extend(
        [
            ui.Separator(),
            ui.TextDisplay(help_text),
            ui.Separator(),
            *rows,
        ]
    )

    components.append(
        ui.Container(
            *container_items,
        )
    )

    return components


def _render_user_history(
    inter: disnake.MessageInteraction,
    user_id: str,
    back_topup_id: str,
) -> List[ui.UIComponent]:
    topups = _load_topups()
    guild_id = str(inter.guild.id) if inter.guild else "0"

    items: List[Tuple[str, Dict[str, Any]]] = []
    for topup_id, entry in topups.items():
        if not isinstance(entry, dict):
            continue
        if entry.get("guild_id") != guild_id:
            continue
        if str(entry.get("user_id")) != str(user_id):
            continue
        clone = dict(entry)
        clone["id"] = topup_id
        items.append((topup_id, clone))

    items.sort(key=lambda it: _parse_dt(it[1].get("created_at")), reverse=True)
    items = items[:_USER_HISTORY_SIZE]

    if not items:
        body = "```\nVoce ainda nao tem recargas neste servidor.\n```"
    else:
        lines = []
        header = f"{'#':<2} {'Data':<11} {'Status':<9} {'Valor':<12} {'Metodo':<11} {'ID':<12}"
        lines.append(header)
        lines.append("-" * len(header))
        for idx, (topup_id, entry) in enumerate(items, start=1):
            created = _fmt_short_dt(entry.get("created_at"))
            status = str(entry.get("status", "pending")).upper()[:9]
            amount = _format_currency(_safe_float(entry.get("amount", 0.0), 0.0))
            method = _method_label(entry.get("method"))
            short_id = topup_id[:12]
            lines.append(f"{idx:<2} {created:<11} {status:<9} {amount:<12} {method:<11} {short_id:<12}")
        body = "```\n" + "\n".join(lines) + "\n```"

    options: List[disnake.SelectOption] = []
    for topup_id, entry in items[:25]:
        amount = _format_currency(_safe_float(entry.get("amount", 0.0), 0.0))
        status = str(entry.get("status", "pending"))
        label = f"{amount} | {status}"
        desc = f"{_method_label(entry.get('method'))} | {_fmt_short_dt(entry.get('created_at'))}"
        options.append(disnake.SelectOption(label=label[:100], value=topup_id, description=desc[:100]))

    select = ui.StringSelect(
        custom_id=f"SaldoUserSelect_{back_topup_id}",
        placeholder="Abrir uma recarga do historico...",
        options=options if options else [disnake.SelectOption(label="Sem recargas", value="none")],
        min_values=1,
        max_values=1,
        disabled=not bool(options),
    )

    back_custom_id = "SaldoWalletBack" if back_topup_id == "wallet" else f"SaldoUserBack_{back_topup_id}"

    return [
        ui.Container(
            _ui_header(inter, f"{carteira} Carteira | Minhas recargas", "Historico resumido das suas recargas."),
            ui.Separator(),
            ui.TextDisplay(body),
            ui.Separator(),
            ui.ActionRow(select),
            ui.ActionRow(
                ui.Button(
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id=back_custom_id,
                    style=disnake.ButtonStyle.secondary,
                )
            ),
        )
    ]


# =========================
# Modal: Configuracoes e recarga rapida
# =========================


class SaldoSettingsModal(disnake.ui.Modal):
    def __init__(self):
        cfg = _load_config()
        components = [
            disnake.ui.TextInput(
                label="Saldo maximo (R$)",
                custom_id="max_balance",
                style=disnake.TextInputStyle.short,
                required=False,
                value=str(cfg.get("max_balance", "")),
            ),
            disnake.ui.TextInput(
                label="Timeout do PIX (min)",
                custom_id="payment_timeout",
                style=disnake.TextInputStyle.short,
                required=False,
                value=str(int((cfg.get("payment_timeout", _DEFAULT_PAYMENT_TIMEOUT) or 0) / 60)),
            ),
            disnake.ui.TextInput(
                label="LIVE intervalo (seg)",
                custom_id="admin_live_interval",
                style=disnake.TextInputStyle.short,
                required=False,
                value=str(cfg.get("admin_live_interval", _DEFAULT_ADMIN_LIVE_INTERVAL)),
            ),
            disnake.ui.TextInput(
                label="LIVE duracao (min)",
                custom_id="admin_live_duration",
                style=disnake.TextInputStyle.short,
                required=False,
                value=str(int((cfg.get("admin_live_duration", _DEFAULT_ADMIN_LIVE_DURATION) or 0) / 60)),
            ),
        ]
        super().__init__(title="Configurar saldo", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        raw_max = (inter.text_values.get("max_balance") or "").strip()
        raw_timeout = (inter.text_values.get("payment_timeout") or "").strip()
        raw_interval = (inter.text_values.get("admin_live_interval") or "").strip()
        raw_duration = (inter.text_values.get("admin_live_duration") or "").strip()

        cfg = _load_config()

        if raw_max:
            try:
                max_balance = float(raw_max.replace(",", "."))
            except Exception:
                return await inter.response.send_message(
                    f"{negativo} Informe um valor valido para saldo maximo.",  # noqa: F403
                    ephemeral=True,
                )
            if max_balance < 0:
                return await inter.response.send_message(
                    f"{negativo} O saldo maximo nao pode ser negativo.",  # noqa: F403
                    ephemeral=True,
                )
            cfg["max_balance"] = round(max_balance, 2)

        if raw_timeout:
            try:
                minutes = int(float(raw_timeout.replace(",", ".")))
            except Exception:
                return await inter.response.send_message(
                    f"{negativo} Informe um timeout valido em minutos.",  # noqa: F403
                    ephemeral=True,
                )
            if minutes < 1:
                return await inter.response.send_message(
                    f"{negativo} Timeout minimo: 1 minuto.",  # noqa: F403
                    ephemeral=True,
                )
            cfg["payment_timeout"] = int(minutes * 60)

        if raw_interval:
            try:
                interval = int(float(raw_interval.replace(",", ".")))
            except Exception:
                return await inter.response.send_message(
                    f"{negativo} Informe um intervalo valido em segundos.",  # noqa: F403
                    ephemeral=True,
                )
            if interval < 3:
                return await inter.response.send_message(
                    f"{negativo} Intervalo minimo: 3 segundos.",  # noqa: F403
                    ephemeral=True,
                )
            cfg["admin_live_interval"] = interval

        if raw_duration:
            try:
                duration = int(float(raw_duration.replace(",", ".")))
            except Exception:
                return await inter.response.send_message(
                    f"{negativo} Informe uma duracao valida em minutos.",  # noqa: F403
                    ephemeral=True,
                )
            if duration < 1:
                return await inter.response.send_message(
                    f"{negativo} Duracao minima: 1 minuto.",  # noqa: F403
                    ephemeral=True,
                )
            cfg["admin_live_duration"] = int(duration * 60)

        await _v2_edit_response(inter, _loading_components(inter, "Salvando configuracoes..."))
        with audit_context(inter=inter, source="panel.saldo", extra={"modal": "SaldoSettings"}):
            _save_config(cfg)
        await _v2_edit_original(inter, _render_admin_dashboard(inter))
        await _toast(inter, f"{positivo} Configuracoes atualizadas.")  # noqa: F403


class SaldoAmountModal(disnake.ui.Modal):
    def __init__(self, system: "SaldoCommand"):
        self.system = system
        components = [
            disnake.ui.TextInput(
                label="Valor da recarga (ex: 19.90)",
                custom_id="amount",
                style=disnake.TextInputStyle.short,
                required=True,
            )
        ]
        super().__init__(title="Adicionar saldo", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        raw_amount = (inter.text_values.get("amount") or "").strip()
        try:
            amount = float(raw_amount.replace(",", "."))
        except Exception:
            return await inter.response.send_message(
                f"{negativo} Informe um valor valido.",  # noqa: F403
                ephemeral=True,
            )
        if amount <= 0:
            return await inter.response.send_message(
                f"{negativo} O valor deve ser maior que zero.",  # noqa: F403
                ephemeral=True,
            )

        with audit_context(inter=inter, source="panel.saldo", extra={"modal": "SaldoAmount"}):
            await self.system._handle_wallet_amount(inter, amount)


# =========================
# Modal: Comprovante (Semi Auto)
# =========================


class SaldoProofModal(disnake.ui.Modal):
    def __init__(self, system: "SaldoCommand", topup_id: str, has_proof: bool):
        self.system = system
        self.topup_id = topup_id

        title = "Reenviar comprovante" if has_proof else "Enviar comprovante"
        components = [
            disnake.ui.TextInput(
                label="Comprovante (link ou detalhes)",
                custom_id="proof",
                style=disnake.TextInputStyle.paragraph,
                max_length=1000,
            ),
            disnake.ui.TextInput(
                label="Observacoes (opcional)",
                custom_id="note",
                style=disnake.TextInputStyle.paragraph,
                required=False,
                max_length=500,
            ),
        ]
        super().__init__(title=title, components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        proof = inter.text_values.get("proof", "").strip()
        note = inter.text_values.get("note", "").strip()
        with audit_context(inter=inter, source="panel.saldo", extra={"modal": "SaldoProof"}):
            await self.system._handle_proof_submit(inter, self.topup_id, proof, note)


# =========================
# Cog
# =========================


class SaldoCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._payment_tasks: Dict[str, asyncio.Task] = {}

        # admin live: message_id -> task/state
        self._admin_live_tasks: Dict[int, asyncio.Task] = {}
        self._admin_live_state: Dict[int, Dict[str, Any]] = {}

        self.bot.loop.create_task(self._resume_pending_topups())

    # -----------------
    # Tasks management
    # -----------------

    def _track_task(self, topup_id: str) -> None:
        if topup_id in self._payment_tasks:
            return
        task = self.bot.loop.create_task(self._monitor_payment(topup_id))
        self._payment_tasks[topup_id] = task

    def _stop_track(self, topup_id: str) -> None:
        task = self._payment_tasks.pop(topup_id, None)
        if task:
            task.cancel()

    def _stop_admin_live(self, message_id: int) -> None:
        task = self._admin_live_tasks.pop(message_id, None)
        if task:
            task.cancel()
        self._admin_live_state.pop(message_id, None)

    def cog_unload(self) -> None:
        for task in self._payment_tasks.values():
            task.cancel()
        self._payment_tasks.clear()

        for task in self._admin_live_tasks.values():
            task.cancel()
        self._admin_live_tasks.clear()
        self._admin_live_state.clear()

    async def _resume_pending_topups(self) -> None:
        await self.bot.wait_until_ready()
        topups = _load_topups()
        timeout = _payment_timeout()

        for topup_id, entry in topups.items():
            if not isinstance(entry, dict):
                continue
            if entry.get("status") != "pending":
                continue
            if entry.get("method") not in ("mercadopago", "efi"):
                continue

            created = _parse_dt(entry.get("created_at"))
            if created != datetime.min:
                if (_now_utc() - created).total_seconds() >= timeout:
                    # Expira no boot se já passou do tempo
                    self._update_topup(
                        topup_id,
                        {"status": "expired", "expired_at": _now_iso()},
                        actor="system",
                    )
                    await self._notify_user(
                        int(entry.get("user_id", 0)),
                        f"{negativo} Sua recarga expirou. Use /saldo novamente para gerar outro PIX.",  # noqa: F403
                    )
                    continue

            self._track_task(topup_id)

    # -----------------
    # Topups helpers
    # -----------------

    def _find_user_pending_topup(
        self,
        topups: Dict[str, Dict[str, Any]],
        guild_id: str,
        user_id: str,
    ) -> Optional[Dict[str, Any]]:
        matches: List[Dict[str, Any]] = []
        for topup_id, entry in topups.items():
            if not isinstance(entry, dict):
                continue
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

    async def _build_topup_components(
        self,
        inter: disnake.Interaction,
        amount: float,
    ) -> Tuple[Optional[str], Optional[List[ui.UIComponent]], Optional[str]]:
        try:
            amount = round(float(amount), 2)
        except Exception:
            return None, None, "Valor invalido."

        if amount <= 0:
            return None, None, "O valor deve ser maior que zero."

        if not getattr(inter, "guild", None):
            return None, None, "Use este comando apenas em servidores."

        cfg = _load_config()
        if not bool(cfg.get("enabled", True)):
            topups = _load_topups()
            existing = self._find_user_pending_topup(topups, str(inter.guild.id), str(inter.user.id))
            if existing and existing.get("status") == "pending":
                comps = _render_user_payment(inter, existing)
                if existing.get("method") in ("mercadopago", "efi"):
                    self._track_task(existing["id"])
                return None, comps, None
            return None, None, "O sistema de saldo está desativado."

        guild_id = str(inter.guild.id)
        user_id = str(inter.user.id)

        saldos = _load_saldos()
        current_balance = _get_balance(saldos, guild_id, user_id)

        max_bal = _max_balance()
        allowed = round(max_bal - current_balance, 2)

        if allowed <= 0:
            return None, None, f"Seu saldo ja atingiu o limite de `{_format_currency(max_bal)}`."

        if amount > allowed:
            return None, None, f"Limite atingido. Valor maximo disponivel: `{_format_currency(allowed)}`."

        topups = _load_topups()
        existing = self._find_user_pending_topup(topups, guild_id, user_id)

        notice: Optional[str] = None

        if existing:
            existing_amount = _safe_float(existing.get("amount", 0.0), amount)
            if round(amount, 2) != round(existing_amount, 2):
                if existing.get("status") == "draft":
                    existing = self._update_topup(
                        existing["id"],
                        {"amount": round(amount, 2), "payment": {}, "method": None, "status": "draft"},
                        actor=f"user:{user_id}",
                    ) or existing
                else:
                    await self._cancel_topup(
                        existing["id"],
                        existing,
                        "novo_valor",
                        notify_user=False,
                        notify_text="",
                        actor=f"user:{user_id}",
                    )
                    existing = None
                    notice = f"{negativo} Pagamento anterior cancelado para gerar o novo PIX."  # noqa: F403

        methods = _available_methods()
        if not methods:
            return None, None, "Nenhuma forma de pagamento está habilitada."

        if existing:
            if existing.get("status") == "draft":
                comps = _render_user_method_select(inter, existing, methods, current_balance)
            else:
                comps = _render_user_payment(inter, existing)
                if existing.get("method") in ("mercadopago", "efi"):
                    self._track_task(existing["id"])
            return notice, comps, None

        topup = self._create_topup(guild_id, user_id, amount)

        if len(methods) == 1:
            method = methods[0]
            qr_code, qr_url, meta = self._generate_payment(topup, method)
            if not qr_code:
                self._update_topup(topup["id"], {"status": "error"}, actor="system")
                return None, _error_components(inter, "Falha ao gerar pagamento."), None

            updated = self._update_topup(
                topup["id"],
                {
                    "status": "pending",
                    "method": method,
                    "payment": {"copiacola": qr_code, "qr_url": qr_url, **meta},
                },
                actor="system",
            )

            if updated and method in ("mercadopago", "efi"):
                self._track_task(updated["id"])

            comps = _render_user_payment(inter, updated or topup)
            return notice, comps, None

        comps = _render_user_method_select(inter, topup, methods, current_balance)
        return notice, comps, None

    async def _handle_wallet_amount(self, inter: disnake.ModalInteraction, amount: float) -> None:
        await _v2_edit_response(inter, _loading_components(inter, "Gerando recarga..."))
        notice, comps, error = await self._build_topup_components(inter, amount)
        if error:
            await _v2_edit_original(inter, _error_components(inter, error))
            return
        if not comps:
            await _v2_edit_original(inter, _error_components(inter, "Nao foi possivel iniciar a recarga."))
            return
        await _v2_edit_original(inter, comps)
        if notice:
            await _toast(inter, notice)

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
            "updated_at": _now_iso(),
            "history": [
                {
                    "at": _now_iso(),
                    "by": "system",
                    "event": "created",
                    "status": "draft",
                    "amount": round(amount, 2),
                }
            ],
        }
        topups[topup_id] = payload
        _save_topups(topups)
        return payload

    def _update_topup(self, topup_id: str, updates: Dict[str, Any], actor: str = "system") -> Optional[Dict[str, Any]]:
        topups = _load_topups()
        entry = topups.get(topup_id)
        if not isinstance(entry, dict):
            return None

        old_status = str(entry.get("status", "pending"))
        new_status = str(updates.get("status", old_status))

        if not isinstance(entry.get("history"), list):
            entry["history"] = []

        entry.update(updates)
        entry["updated_at"] = _now_iso()

        if new_status != old_status:
            entry["history"].append(
                {"at": _now_iso(), "by": actor, "event": "status", "from": old_status, "to": new_status}
            )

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
        actor: str,
    ) -> Dict[str, Any]:
        method = topup.get("method")
        payment = topup.get("payment") or {}

        if method == "mercadopago":
            payment_id = payment.get("payment_id")
            if payment_id:
                try:
                    MercadoPagoPagamento.CancelarPagamento(str(payment_id))
                except Exception:
                    pass

        updates = {
            "status": "cancelled",
            "cancelled_at": _now_iso(),
            "cancel_reason": reason,
        }
        updated = self._update_topup(topup_id, updates, actor=actor) or {"id": topup_id, **topup}

        self._stop_track(topup_id)

        if notify_user:
            await self._notify_user(int(topup.get("user_id", 0)), notify_text)

        return updated

    def _apply_credit(self, topup: Dict[str, Any], actor: str = "system") -> float:
        guild_id = str(topup.get("guild_id"))
        user_id = str(topup.get("user_id"))
        amount = _safe_float(topup.get("amount", 0.0), 0.0)

        max_bal = _max_balance()

        saldos = _load_saldos()
        current = _get_balance(saldos, guild_id, user_id)
        new_balance = min(max_bal, current + amount)
        credited = round(new_balance - current, 2)

        _set_balance(saldos, guild_id, user_id, new_balance)
        _save_saldos(saldos)

        self._update_topup(
            str(topup.get("id")),
            {"status": "paid", "credited": credited, "paid_at": _now_iso()},
            actor=actor,
        )
        return credited

    async def _notify_user(self, user_id: int, message: str) -> None:
        if not user_id:
            return
        try:
            user_obj = self.bot.get_user(user_id) or await self.bot.fetch_user(user_id)
        except Exception:
            return
        try:
            await user_obj.send(message)
        except Exception:
            return

    def _append_proof(self, topup_id: str, user_id: str, content: str, note: str) -> Optional[Dict[str, Any]]:
        topups = _load_topups()
        entry = topups.get(topup_id)
        if not isinstance(entry, dict):
            return None

        proofs = entry.get("proofs")
        if not isinstance(proofs, list):
            proofs = []

        payload: Dict[str, Any] = {
            "at": _now_iso(),
            "by": f"user:{user_id}",
            "user_id": str(user_id),
            "content": content,
        }
        if note:
            payload["note"] = note

        proofs.append(payload)
        entry["proofs"] = proofs
        entry["last_proof_at"] = payload["at"]

        if not isinstance(entry.get("history"), list):
            entry["history"] = []
        entry["history"].append({"at": payload["at"], "by": f"user:{user_id}", "event": "proof"})

        entry["updated_at"] = _now_iso()
        topups[topup_id] = entry
        _save_topups(topups)

        entry["id"] = topup_id
        return entry

    async def _send_proof_log(
        self,
        inter: disnake.ModalInteraction,
        topup: Dict[str, Any],
        proof: Dict[str, Any],
    ) -> None:
        channel_id = _get_proof_channel_id()
        if not channel_id or not inter.guild:
            return
        channel = inter.guild.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(channel_id)
            except Exception:
                return
        if channel is None:
            return

        amount = _format_currency(_safe_float(topup.get("amount", 0.0), 0.0))
        method_label = _method_label(topup.get("method"))
        status = str(topup.get("status", "pending"))

        content = _truncate(str(proof.get("content") or "").strip(), 900)
        note = _truncate(str(proof.get("note") or "").strip(), 700)

        proof_at = _parse_dt(proof.get("at"))
        if proof_at == datetime.min:
            proof_at = _now_utc()

        embed = disnake.Embed(
            title="Comprovante recebido",
            description="Novo comprovante enviado para recarga semi auto.",
            color=disnake.Color.orange(),
            timestamp=proof_at,
        )
        embed.add_field(name="Usuario", value=f"{inter.user.mention} (`{inter.user.id}`)", inline=False)
        embed.add_field(
            name="Recarga",
            value=f"ID `{topup.get('id')}` | {amount} | {method_label} | {status}",
            inline=False,
        )
        if content:
            embed.add_field(name="Comprovante", value=content, inline=False)
        if note:
            embed.add_field(name="Observacoes", value=note, inline=False)
        if inter.guild.icon:
            embed.set_footer(text=inter.guild.name, icon_url=inter.guild.icon.url)
        else:
            embed.set_footer(text=inter.guild.name)

        try:
            await channel.send(embed=embed)
        except Exception:
            return

    async def _handle_proof_submit(
        self,
        inter: disnake.ModalInteraction,
        topup_id: str,
        content: str,
        note: str,
    ) -> None:
        if not content:
            return await inter.response.send_message(f"{negativo} Informe o comprovante.", ephemeral=True)  # noqa: F403

        topups = _load_topups()
        topup = topups.get(topup_id)
        if not isinstance(topup, dict) or str(topup.get("user_id")) != str(inter.user.id):
            return await inter.response.send_message(f"{negativo} Recarga nao encontrada.", ephemeral=True)  # noqa: F403

        if topup.get("status") != "pending" or topup.get("method") != "semiauto":
            comps = _render_user_payment(inter, {"id": topup_id, **topup})
            await inter.response.edit_message(embeds=[], components=comps)
            await _toast(inter, f"{negativo} Esta recarga nao aceita comprovante agora.")  # noqa: F403
            return

        updated = self._append_proof(topup_id, str(inter.user.id), content, note)
        if not updated:
            return await inter.response.send_message(f"{negativo} Falha ao salvar comprovante.", ephemeral=True)  # noqa: F403

        proof = _latest_proof(updated) or {}
        await self._send_proof_log(inter, updated, proof)

        comps = _render_user_payment(inter, updated)
        await inter.response.edit_message(embeds=[], components=comps)
        await _toast(inter, f"{positivo} Comprovante enviado. Aguarde aprovacao da equipe.")  # noqa: F403

    # -----------------
    # Gateways
    # -----------------

    async def _check_payment_status(self, topup: Dict[str, Any]) -> str:
        method = topup.get("method")
        payment = topup.get("payment") or {}

        if method == "mercadopago":
            payment_id = payment.get("payment_id")
            if not payment_id:
                return "error"

            forms = ObterFormasPagamento()
            access_key = forms.get("mercadopago", {}).get("access_key") if isinstance(forms, dict) else None
            if not access_key:
                return "error"

            sdk = mercadopago.SDK(str(access_key))
            try:
                payment_info = sdk.payment().get(payment_id)["response"]
            except Exception:
                return "pending"

            status = payment_info.get("status")
            if status == "approved":
                try:
                    if MercadoPagoPagamento.VerificarBancoBloqueado(payment_info):
                        return "blocked"
                except Exception:
                    pass
                return "approved"

            if status in ("pending", "in_process"):
                return "pending"
            return "cancelled"

        if method == "efi":
            txid = payment.get("txid")
            if not txid:
                return "error"
            try:
                status = EfiBankPagamento.VerificarPagamento(txid, "saldo")
            except Exception:
                return "pending"

            if status is True:
                return "approved"
            if status == "Bloqueado":
                return "blocked"
            if status == "Cancelled":
                return "cancelled"
            return "pending"

        return "pending"

    async def _monitor_payment(self, topup_id: str) -> None:
        interval = 5
        timeout = _payment_timeout()

        while True:
            topups = _load_topups()
            topup = topups.get(topup_id)

            if not isinstance(topup, dict):
                self._payment_tasks.pop(topup_id, None)
                return

            if topup.get("status") != "pending":
                self._payment_tasks.pop(topup_id, None)
                return

            created = _parse_dt(topup.get("created_at"))
            if created == datetime.min:
                created = _now_utc()

            if (_now_utc() - created).total_seconds() >= timeout:
                self._update_topup(topup_id, {"status": "expired", "expired_at": _now_iso()}, actor="system")
                await self._notify_user(
                    int(topup.get("user_id", 0)),
                    f"{negativo} Sua recarga expirou. Use /saldo novamente para gerar outro PIX.",  # noqa: F403
                )
                self._payment_tasks.pop(topup_id, None)
                return

            status = await self._check_payment_status(topup)

            if status == "approved":
                credited = self._apply_credit({"id": topup_id, **topup}, actor="system")
                await self._notify_user(
                    int(topup.get("user_id", 0)),
                    f"{positivo} Recarga aprovada! Créditos adicionados: `{_format_currency(credited)}`.",  # noqa: F403
                )
                self._payment_tasks.pop(topup_id, None)
                return

            if status == "blocked":
                self._update_topup(topup_id, {"status": "blocked", "blocked_at": _now_iso()}, actor="system")
                await self._notify_user(
                    int(topup.get("user_id", 0)),
                    f"{negativo} Pagamento bloqueado. Seu PIX foi recusado.",  # noqa: F403
                )
                self._payment_tasks.pop(topup_id, None)
                return

            if status == "cancelled":
                self._update_topup(topup_id, {"status": "expired", "expired_at": _now_iso()}, actor="system")
                await self._notify_user(
                    int(topup.get("user_id", 0)),
                    f"{negativo} Pagamento expirado ou cancelado.",  # noqa: F403
                )
                self._payment_tasks.pop(topup_id, None)
                return

            await asyncio.sleep(interval)

    def _generate_payment(self, topup: Dict[str, Any], method: str) -> Tuple[Optional[str], Optional[str], Dict[str, Any]]:
        amount = _safe_float(topup.get("amount", 0.0), 0.0)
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

    # -----------------
    # Slash command
    # -----------------

    @commands.slash_command(name="saldo", description="Adicionar saldo via PIX")
    async def saldo(self, inter: disnake.ApplicationCommandInteraction, valor: float):
        if not VerificarDM(inter):
            return await inter.response.send_message(
                f"{negativo} Use este comando apenas em servidores.", ephemeral=True  # noqa: F403
            )

        await inter.response.defer(ephemeral=True, with_message=False)

        with audit_context(inter=inter, source="command.saldo", extra={"command": "saldo"}):
            notice, comps, error = await self._build_topup_components(inter, valor)

        if error:
            return await inter.followup.send(f"{negativo} {error}", ephemeral=True)  # noqa: F403

        if not comps:
            return await inter.followup.send(
                f"{negativo} Não foi possível iniciar a recarga.",  # noqa: F403
                ephemeral=True,
            )

        await inter.followup.send(content=notice, components=comps, ephemeral=True)

    @commands.slash_command(name="carteira", description="Ver saldo e recargas")
    async def carteira(self, inter: disnake.ApplicationCommandInteraction):
        if not VerificarDM(inter):
            return await inter.response.send_message(
                f"{negativo} Use este comando apenas em servidores.", ephemeral=True  # noqa: F403
            )

        await inter.response.defer(ephemeral=True, with_message=False)
        await inter.followup.send(components=_render_user_wallet(inter), ephemeral=True)

    # -----------------
    # Admin live loop
    # -----------------

    async def _admin_live_loop(self, message_id: int) -> None:
        """
        Atualiza automaticamente a mensagem do painel do admin enquanto LIVE estiver ativo.
        """
        try:
            state = self._admin_live_state.get(message_id)
            if not state:
                return

            channel_id = int(state["channel_id"])
            guild_id = str(state.get("guild_id") or "0")
            filter_key = str(state.get("filter_key") or "pending")
            page = int(state.get("page") or 0)

            duration = int(state.get("duration") or _admin_live_duration())
            interval = int(state.get("interval") or _admin_live_interval())

            end_at = _now_utc() + timedelta(seconds=duration)
            state["live_until_iso"] = end_at.replace(microsecond=0).isoformat()

            channel = self.bot.get_channel(channel_id)
            if channel is None:
                channel = await self.bot.fetch_channel(channel_id)

            while _now_utc() < end_at:
                if message_id not in self._admin_live_state:
                    return

                try:
                    msg = await channel.fetch_message(message_id)
                except Exception:
                    self._stop_admin_live(message_id)
                    return

                guild_obj = getattr(channel, "guild", None) or self.bot.get_guild(int(guild_id))
                # cria um "contexto" mínimo compatível com os renderers (precisa ter .guild)
                ctx = type(
                    "SaldoLiveCtx",
                    (),
                    {
                        "guild": guild_obj,
                        "bot": self.bot,
                        "user": getattr(self.bot, "user", None),
                    },
                )()

                comps = _render_admin_list(
                    ctx,  # type: ignore
                    filter_key=filter_key,
                    page=page,
                    live=True,
                    live_until_iso=state.get("live_until_iso"),
                )
                try:
                    await msg.edit(embeds=[], components=comps)
                except Exception:
                    pass

                await asyncio.sleep(max(3, interval))

            self._stop_admin_live(message_id)

            try:
                msg = await channel.fetch_message(message_id)
                guild_obj = getattr(channel, "guild", None) or self.bot.get_guild(int(guild_id))
                ctx = type(
                    "SaldoLiveCtx",
                    (),
                    {
                        "guild": guild_obj,
                        "bot": self.bot,
                        "user": getattr(self.bot, "user", None),
                    },
                )()
                comps = _render_admin_list(ctx, filter_key=filter_key, page=page, live=False)  # type: ignore
                await msg.edit(embeds=[], components=comps)
            except Exception:
                pass
        except asyncio.CancelledError:
            return
        except Exception:
            self._stop_admin_live(message_id)

    # -----------------
    # Listeners
    # -----------------

    @commands.Cog.listener("on_button_click")
    async def SaldoButtonListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        is_admin_action = _is_saldo_admin_custom_id(cid)
        if is_admin_action:
            ok, reason = verificar_acesso_sistema(inter.user.id, "saldo")
            if not ok:
                return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)
            ok, reason = avaliar_permissao(inter.user.id, "vendas.saldo")
            if not ok:
                return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)

        with audit_context(inter=inter, source="panel.saldo", extra={"custom_id": cid}):
            # =================
            # ADMIN: Dashboard
            # =================
            if cid == "GerenciarSistemaDeSaldo":
                if not verificar_permissao(inter.user.id, "vendas.saldo"):
                    return await inter.response.send_message(f"{negativo} Faltam permissões.", ephemeral=True)  # noqa: F403
                # se estava em LIVE, desliga ao sair da lista
                self._stop_admin_live(inter.message.id)
                await _v2_edit_response(inter, _loading_components(inter, "Carregando painel..."))
                await _v2_edit_original(inter, _render_admin_dashboard(inter))
                return

            if cid == "SaldoToggle":
                if not verificar_permissao(inter.user.id, "vendas.saldo"):
                    return await inter.response.send_message(f"{negativo} Faltam permissões.", ephemeral=True)  # noqa: F403
                self._stop_admin_live(inter.message.id)
                cfg = _load_config()
                cfg["enabled"] = not bool(cfg.get("enabled", True))
                _save_config(cfg)
                await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
                await _v2_edit_original(inter, _render_admin_dashboard(inter))
                await _toast(inter, f"{positivo} Configuração atualizada.")  # noqa: F403
                return

            if cid == "SaldoAdminSettings":
                if not verificar_permissao(inter.user.id, "vendas.saldo"):
                    return await inter.response.send_message(f"{negativo} Faltam permissões.", ephemeral=True)  # noqa: F403
                self._stop_admin_live(inter.message.id)
                await inter.response.send_modal(SaldoSettingsModal())
                return

            # =================
            # ADMIN: Lista
            # =================
            if cid.startswith("SaldoAdminList"):
                if not verificar_permissao(inter.user.id, "vendas.saldo"):
                    return await inter.response.send_message(f"{negativo} Faltam permissões.", ephemeral=True)  # noqa: F403

                # compat: "SaldoAdminList" antigo
                if cid == "SaldoAdminList":
                    filter_key = "pending"
                    page = 0
                else:
                    parts = cid.split("_")
                    # SaldoAdminList_<filter>_<page>
                    if len(parts) >= 3:
                        filter_key = parts[1]
                        try:
                            page = int(parts[2])
                        except Exception:
                            page = 0
                    else:
                        filter_key = "pending"
                        page = 0

                self._stop_admin_live(inter.message.id)

                await _v2_edit_response(inter, _loading_components(inter, "Carregando recargas..."))
                await _v2_edit_original(inter, _render_admin_list(inter, filter_key=filter_key, page=page, live=False))
                return

            # =================
            # USER: Carteira
            # =================
            if cid == "SaldoWalletRefresh":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando carteira..."))
                await _v2_edit_original(inter, _render_user_wallet(inter))
                return

            if cid == "SaldoWalletBack":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando carteira..."))
                await _v2_edit_original(inter, _render_user_wallet(inter))
                return

            if cid == "SaldoWalletAdd":
                await inter.response.send_modal(SaldoAmountModal(self))
                return

        if cid.startswith("SaldoAdminRefresh_"):
            if not verificar_permissao(inter.user.id, "vendas.saldo"):
                return await inter.response.send_message(f"{negativo} Faltam permissões.", ephemeral=True)  # noqa: F403

            parts = cid.split("_")
            # SaldoAdminRefresh_<filter>_<page>
            filter_key = parts[1] if len(parts) > 2 else "pending"
            try:
                page = int(parts[2]) if len(parts) > 2 else 0
            except Exception:
                page = 0

            message_id = inter.message.id
            live_state = self._admin_live_state.get(message_id)
            live_enabled = message_id in self._admin_live_tasks
            live_until = live_state.get("live_until_iso") if live_state else None

            await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
            await _v2_edit_original(
                inter,
                _render_admin_list(
                    inter,
                    filter_key=filter_key,
                    page=page,
                    live=live_enabled,
                    live_until_iso=live_until,
                ),
            )
            return

        if cid.startswith("SaldoAdminLive_"):
            if not verificar_permissao(inter.user.id, "vendas.saldo"):
                return await inter.response.send_message(f"{negativo} Faltam permissões.", ephemeral=True)  # noqa: F403

            parts = cid.split("_")
            # SaldoAdminLive_<filter>_<page>
            filter_key = parts[1] if len(parts) > 2 else "pending"
            try:
                page = int(parts[2]) if len(parts) > 2 else 0
            except Exception:
                page = 0

            message_id = inter.message.id
            # Toggle
            if message_id in self._admin_live_tasks:
                self._stop_admin_live(message_id)
                await _v2_edit_response(inter, _render_admin_list(inter, filter_key=filter_key, page=page, live=False))
                await _toast(inter, f"{desligado} LIVE desativado.")
                return

            self._admin_live_state[message_id] = {
                "channel_id": int(inter.channel.id),
                "guild_id": str(inter.guild.id) if inter.guild else "0",
                "filter_key": filter_key,
                "page": page,
                "duration": _admin_live_duration(),
                "interval": _admin_live_interval(),
            }
            task = self.bot.loop.create_task(self._admin_live_loop(message_id))
            self._admin_live_tasks[message_id] = task

            live_until = (_now_utc() + timedelta(seconds=_admin_live_duration())).replace(microsecond=0).isoformat()
            self._admin_live_state[message_id]["live_until_iso"] = live_until

            await _v2_edit_response(
                inter,
                _render_admin_list(inter, filter_key=filter_key, page=page, live=True, live_until_iso=live_until),
            )
            await _toast(inter, f"{ligado} LIVE ativado! A lista sera atualizada automaticamente.")
            return

        # =================
        # ADMIN: Detalhe / Ações
        # =================
        if cid.startswith("SaldoAdminShowPix_"):
            if not verificar_permissao(inter.user.id, "vendas.saldo"):
                return await inter.response.send_message(f"{negativo} Faltam permissões.", ephemeral=True)  # noqa: F403
            topup_id = cid.replace("SaldoAdminShowPix_", "")
            topup = _load_topups().get(topup_id)
            if not isinstance(topup, dict):
                return await inter.response.send_message(f"{negativo} Recarga não encontrada.", ephemeral=True)  # noqa: F403
            pix = (topup.get("payment") or {}).get("copiacola") or ""
            if not pix:
                return await inter.response.send_message(f"{negativo} Sem PIX copia e cola.", ephemeral=True)  # noqa: F403
            await inter.response.send_message(f"**PIX copia e cola**\n```\n{pix}\n```", ephemeral=True)
            return

        if cid.startswith("SaldoAdminApprove_"):
            if not verificar_permissao(inter.user.id, "vendas.saldo"):
                return await inter.response.send_message(f"{negativo} Faltam permissões.", ephemeral=True)  # noqa: F403
            topup_id = cid.replace("SaldoAdminApprove_", "")
            topups = _load_topups()
            topup = topups.get(topup_id)
            if not isinstance(topup, dict):
                return await inter.response.send_message(f"{negativo} Recarga não encontrada.", ephemeral=True)  # noqa: F403

            if topup.get("status") != "pending":
                return await _v2_edit_response(inter, _render_admin_detail(inter, {"id": topup_id, **topup}))

            await _v2_edit_response(inter, _loading_components(inter, "Aprovando manualmente..."))
            credited = self._apply_credit({"id": topup_id, **topup}, actor=f"admin:{inter.user.id}")
            await self._notify_user(
                int(topup.get("user_id", 0)),
                f"{positivo} Recarga aprovada manualmente. Créditos adicionados: `{_format_currency(credited)}`.",  # noqa: F403
            )
            updated = _load_topups().get(topup_id, topup)
            await _v2_edit_original(inter, _render_admin_detail(inter, {"id": topup_id, **updated}))
            await _toast(inter, f"{positivo} Recarga aprovada e creditada.")  # noqa: F403
            return

        if cid.startswith("SaldoAdminCancel_"):
            if not verificar_permissao(inter.user.id, "vendas.saldo"):
                return await inter.response.send_message(f"{negativo} Faltam permissões.", ephemeral=True)  # noqa: F403
            topup_id = cid.replace("SaldoAdminCancel_", "")
            topups = _load_topups()
            topup = topups.get(topup_id)
            if not isinstance(topup, dict):
                return await inter.response.send_message(f"{negativo} Recarga não encontrada.", ephemeral=True)  # noqa: F403

            if topup.get("status") not in ("pending", "draft"):
                return await _v2_edit_response(inter, _render_admin_detail(inter, {"id": topup_id, **topup}))

            await _v2_edit_response(inter, _loading_components(inter, "Cancelando pagamento..."))
            await self._cancel_topup(
                topup_id,
                topup,
                "admin_cancel",
                notify_user=True,
                notify_text=f"{negativo} Sua recarga foi cancelada pela equipe.",  # noqa: F403
                actor=f"admin:{inter.user.id}",
            )
            updated = _load_topups().get(topup_id, topup)
            await _v2_edit_original(inter, _render_admin_detail(inter, {"id": topup_id, **updated}))
            await _toast(inter, f"{positivo} Recarga cancelada.")  # noqa: F403
            return

        if cid.startswith("SaldoAdminCheck_"):
            if not verificar_permissao(inter.user.id, "vendas.saldo"):
                return await inter.response.send_message(f"{negativo} Faltam permissões.", ephemeral=True)  # noqa: F403
            topup_id = cid.replace("SaldoAdminCheck_", "")
            topups = _load_topups()
            topup = topups.get(topup_id)
            if not isinstance(topup, dict):
                return await inter.response.send_message(f"{negativo} Recarga não encontrada.", ephemeral=True)  # noqa: F403

            if topup.get("status") != "pending":
                return await _v2_edit_response(inter, _render_admin_detail(inter, {"id": topup_id, **topup}))

            if topup.get("method") == "semiauto":
                return await inter.response.send_message(
                    f"{recibo} Pagamento semi auto exige aprovacao manual.", ephemeral=True  # noqa: F403
                )

            await _v2_edit_response(inter, _loading_components(inter, "Verificando pagamento..."))
            status = await self._check_payment_status(topup)

            if status == "approved":
                credited = self._apply_credit({"id": topup_id, **topup}, actor=f"admin:{inter.user.id}")
                await self._notify_user(
                    int(topup.get("user_id", 0)),
                    f"{positivo} Recarga aprovada. Créditos adicionados: `{_format_currency(credited)}`.",  # noqa: F403
                )
                await _toast(inter, f"{positivo} Pagamento aprovado e crédito aplicado.")  # noqa: F403
            elif status == "blocked":
                self._update_topup(
                    topup_id,
                    {"status": "blocked", "blocked_at": _now_iso()},
                    actor=f"admin:{inter.user.id}",
                )
                await _toast(inter, f"{negativo} Pagamento bloqueado.")  # noqa: F403
            elif status == "cancelled":
                self._update_topup(
                    topup_id,
                    {"status": "expired", "expired_at": _now_iso()},
                    actor=f"admin:{inter.user.id}",
                )
                await _toast(inter, f"{negativo} Pagamento cancelado/expirado.")  # noqa: F403
            else:
                await _toast(inter, f"{clock} Ainda pendente.")  # noqa: F403

            updated = _load_topups().get(topup_id, topup)
            await _v2_edit_original(inter, _render_admin_detail(inter, {"id": topup_id, **updated}))
            return

        # =================
        # USER: Selecionar método
        # =================
        if cid.startswith("SaldoMetodo_"):
            parts = cid.split("_", 2)
            if len(parts) < 3:
                return
            method = parts[1]
            topup_id = parts[2]

            topups = _load_topups()
            topup = topups.get(topup_id)
            if not isinstance(topup, dict) or str(topup.get("user_id")) != str(inter.user.id):
                return await inter.response.send_message(f"{negativo} Recarga não encontrada.", ephemeral=True)  # noqa: F403

            if topup.get("status") != "draft":
                comps = _render_user_payment(inter, {"id": topup_id, **topup})
                return await _v2_edit_response(inter, comps)

            if method not in _available_methods():
                return await inter.response.send_message(f"{negativo} Forma de pagamento indisponível.", ephemeral=True)  # noqa: F403

            await _v2_edit_response(inter, _loading_components(inter, "Gerando PIX..."))
            qr_code, qr_url, meta = self._generate_payment({**topup, "id": topup_id}, method)
            if not qr_code:
                self._update_topup(topup_id, {"status": "error"}, actor="system")
                await _v2_edit_original(inter, _error_components(inter, "Falha ao gerar pagamento."))
                await _toast(inter, f"{negativo} Não foi possível gerar o PIX. Tente novamente.")  # noqa: F403
                return

            updated = self._update_topup(
                topup_id,
                {"status": "pending", "method": method, "payment": {"copiacola": qr_code, "qr_url": qr_url, **meta}},
                actor="system",
            )

            if updated and method in ("mercadopago", "efi"):
                self._track_task(updated["id"])

            comps = _render_user_payment(inter, updated or {"id": topup_id, **topup})
            await _v2_edit_original(inter, comps)

            ttl_min = int(_payment_timeout() / 60)
            await _toast(inter, f"{positivo} PIX gerado! Ele expira em ~{ttl_min}min.")  # noqa: F403
            return

        # =================
        # USER: Comprovante (Semi Auto)
        # =================
        if cid.startswith("SaldoProof_"):
            topup_id = cid.replace("SaldoProof_", "")
            topups = _load_topups()
            topup = topups.get(topup_id)
            if not isinstance(topup, dict) or str(topup.get("user_id")) != str(inter.user.id):
                return await inter.response.send_message(f"{negativo} Recarga nAśo encontrada.", ephemeral=True)  # noqa: F403

            if topup.get("status") != "pending" or topup.get("method") != "semiauto":
                comps = _render_user_payment(inter, {"id": topup_id, **topup})
                return await _v2_edit_response(inter, comps)

            has_proof = bool(_latest_proof(topup))
            await inter.response.send_modal(SaldoProofModal(self, topup_id, has_proof))
            return

        # =================
        # USER: Cancelar
        # =================
        if cid.startswith("SaldoCancelar_"):
            topup_id = cid.replace("SaldoCancelar_", "")
            topups = _load_topups()
            topup = topups.get(topup_id)
            if not isinstance(topup, dict) or str(topup.get("user_id")) != str(inter.user.id):
                return await inter.response.send_message(f"{negativo} Recarga não encontrada.", ephemeral=True)  # noqa: F403

            status = topup.get("status")
            if status not in ("draft", "pending"):
                return await inter.response.send_message(f"{negativo} Esta recarga já foi finalizada.", ephemeral=True)  # noqa: F403

            await _v2_edit_response(inter, _loading_components(inter, "Cancelando..."))
            await self._cancel_topup(
                topup_id,
                topup,
                "user_cancel",
                notify_user=False,
                notify_text="",
                actor=f"user:{inter.user.id}",
            )
            await _v2_edit_original(inter, _success_components(inter, "Recarga cancelada."))
            await _toast(inter, f"{positivo} Pagamento cancelado com sucesso.")  # noqa: F403
            return

        # =================
        # USER: Atualizar
        # =================
        if cid.startswith("SaldoRefresh_"):
            topup_id = cid.replace("SaldoRefresh_", "")
            topups = _load_topups()
            topup = topups.get(topup_id)
            if not isinstance(topup, dict) or str(topup.get("user_id")) != str(inter.user.id):
                return await inter.response.send_message(f"{negativo} Recarga não encontrada.", ephemeral=True)  # noqa: F403
            comps = _render_user_payment(inter, {"id": topup_id, **topup})
            await _v2_edit_response(inter, comps)
            return

        # =================
        # USER: Verificar
        # =================
        if cid.startswith("SaldoCheck_"):
            topup_id = cid.replace("SaldoCheck_", "")
            topups = _load_topups()
            topup = topups.get(topup_id)
            if not isinstance(topup, dict) or str(topup.get("user_id")) != str(inter.user.id):
                return await inter.response.send_message(f"{negativo} Recarga não encontrada.", ephemeral=True)  # noqa: F403

            if topup.get("status") != "pending":
                comps = _render_user_payment(inter, {"id": topup_id, **topup})
                return await _v2_edit_response(inter, comps)

            if topup.get("method") == "semiauto":
                return await inter.response.send_message(
                    f"{recibo} Pagamento semi auto depende de aprovacao manual. Envie o comprovante.",  # noqa: F403
                    ephemeral=True,
                )

            await _v2_edit_response(inter, _loading_components(inter, "Verificando pagamento..."))
            status = await self._check_payment_status(topup)

            toast_msg = f"{clock} Pagamento ainda pendente."  # noqa: F403
            if status == "approved":
                credited = self._apply_credit({"id": topup_id, **topup}, actor="system")
                toast_msg = f"{positivo} Pagamento aprovado! Créditos adicionados: `{_format_currency(credited)}`."  # noqa: F403
                await self._notify_user(
                    int(topup.get("user_id", 0)),
                    f"{positivo} Recarga aprovada! Créditos adicionados: `{_format_currency(credited)}`.",  # noqa: F403
                )
                self._stop_track(topup_id)
            elif status == "blocked":
                self._update_topup(topup_id, {"status": "blocked", "blocked_at": _now_iso()}, actor="system")
                toast_msg = f"{negativo} Pagamento bloqueado pelo gateway."  # noqa: F403
                self._stop_track(topup_id)
            elif status == "cancelled":
                self._update_topup(topup_id, {"status": "expired", "expired_at": _now_iso()}, actor="system")
                toast_msg = f"{negativo} Pagamento cancelado/expirado."  # noqa: F403
                self._stop_track(topup_id)

            updated = _load_topups().get(topup_id, topup)
            await _v2_edit_original(inter, _render_user_payment(inter, {"id": topup_id, **updated}))
            await _toast(inter, toast_msg)
            return

        # =================
        # USER: Histórico
        # =================
        if cid.startswith("SaldoUserHistory_"):
            back_topup_id = cid.replace("SaldoUserHistory_", "")
            if back_topup_id != "wallet":
                topups = _load_topups()
                topup = topups.get(back_topup_id)
                if not isinstance(topup, dict) or str(topup.get("user_id")) != str(inter.user.id):
                    return await inter.response.send_message(f"{negativo} Recarga não encontrada.", ephemeral=True)  # noqa: F403

            await _v2_edit_response(inter, _render_user_history(inter, str(inter.user.id), back_topup_id))
            return

        if cid.startswith("SaldoUserBack_"):
            back_topup_id = cid.replace("SaldoUserBack_", "")
            if back_topup_id == "wallet":
                await _v2_edit_response(inter, _render_user_wallet(inter))
                return
            topup = _load_topups().get(back_topup_id)
            if not isinstance(topup, dict) or str(topup.get("user_id")) != str(inter.user.id):
                return await inter.response.send_message(f"{negativo} Recarga não encontrada.", ephemeral=True)  # noqa: F403

            # volta para a tela original (rascunho -> escolher método / pendente -> pagamento)
            if str(topup.get("status")) == "draft":
                methods = _available_methods()
                saldos = _load_saldos()
                guild_id = str(inter.guild.id) if inter.guild else str(topup.get("guild_id", "0"))
                user_id = str(inter.user.id)
                balance = _get_balance(saldos, guild_id, user_id)
                if not methods:
                    return await _v2_edit_response(inter, _error_components(inter, "Nenhuma forma de pagamento disponível."))
                await _v2_edit_response(
                    inter, _render_user_method_select(inter, {"id": back_topup_id, **topup}, methods, balance)
                )
                return

            await _v2_edit_response(inter, _render_user_payment(inter, {"id": back_topup_id, **topup}))
            return

    @commands.Cog.listener("on_dropdown")
    async def SaldoDropdownListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        with audit_context(inter=inter, source="panel.saldo", extra={"custom_id": cid}):
            if _is_saldo_admin_custom_id(cid):
                ok, reason = verificar_acesso_sistema(inter.user.id, "saldo")
                if not ok:
                    return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)
    
            # ADMIN select
            if cid.startswith("SaldoAdminSelect_"):
                if not verificar_permissao(inter.user.id, "vendas.saldo"):
                    return await inter.response.send_message(f"{negativo} Faltam permissões.", ephemeral=True)  # noqa: F403
    
                parts = cid.split("_")
                filter_key = parts[1] if len(parts) >= 3 else "pending"
                try:
                    page = int(parts[2]) if len(parts) >= 3 else 0
                except Exception:
                    page = 0
    
                value = inter.values[0]
                if value == "none":
                    return await inter.response.send_message(f"{negativo} Nenhuma recarga encontrada.", ephemeral=True)  # noqa: F403
    
                topup = _load_topups().get(value)
                if not isinstance(topup, dict):
                    return await inter.response.send_message(f"{negativo} Recarga não encontrada.", ephemeral=True)  # noqa: F403
    
                # ao abrir detalhes, desliga LIVE para não sobrescrever a tela
                self._stop_admin_live(inter.message.id)
    
                comps = _render_admin_detail(inter, {"id": value, **topup}, back_filter=filter_key, back_page=page)
                await _v2_edit_response(inter, comps)
                return
    
            # USER select
            if cid.startswith("SaldoUserSelect_"):
                back_topup_id = cid.replace("SaldoUserSelect_", "")
                value = inter.values[0]
                if value == "none":
                    return await inter.response.send_message(f"{negativo} Nenhuma recarga encontrada.", ephemeral=True)  # noqa: F403
    
                topup = _load_topups().get(value)
                if not isinstance(topup, dict) or str(topup.get("user_id")) != str(inter.user.id):
                    return await inter.response.send_message(f"{negativo} Recarga não encontrada.", ephemeral=True)  # noqa: F403
    
                comps = _render_user_payment(inter, {"id": value, **topup})
    
                comps2: List[ui.UIComponent] = []
                for c in comps:
                    comps2.append(c)
                comps2.append(
                    ui.Container(
                        ui.ActionRow(
                            ui.Button(
                                label="Voltar ao histórico",
                                emoji=voltar,  # noqa: F403
                                custom_id=f"SaldoUserHistory_{back_topup_id}",
                                style=disnake.ButtonStyle.secondary,
                            )
                        )
                    )
                )
                await _v2_edit_response(inter, comps2)
                return
    
    
def setup(bot: commands.Bot):
    bot.add_cog(SaldoCommand(bot))
