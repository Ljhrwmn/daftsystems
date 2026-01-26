import io
import json
from typing import Any, Dict, List, Optional

import disnake
from disnake import ui
from disnake.ext import commands

from Functions.Auditoria import (
    audit_context,
    clear_audit_logs,
    list_audit_logs,
    load_audit_config,
    save_audit_config,
    log_audit_event,
)
from Functions.CarregarEmojis import *  # noqa: F403
from Functions.VerificarPerms import VerificarDM, avaliar_permissao


_CATEGORY_LABELS = {
    "sistema": "Sistema",
    "permissoes": "Permissoes",
    "auditoria": "Auditoria",
    "definicoes": "Definicoes",
    "ecloud": "OAuth2/ECloud",
    "boasvindas": "Boas-vindas",
    "protecao": "Protecao",
    "acoes_auto": "Acoes automaticas",
    "vendas": "Vendas",
    "pagamentos": "Pagamentos",
    "produtos": "Produtos",
    "saldo": "Saldo",
    "giveaways": "Giveaways",
    "tickets": "Tickets",
}

_LOG_LIMITS = (5, 10, 25)
_MAX_CHANGES = 4
_MAX_EXTRA_ITEMS = 4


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


def _section_with_thumb_url(text: str, url: Optional[str]) -> ui.UIComponent:
    if url:
        return ui.Section(ui.TextDisplay(text), accessory=ui.Thumbnail(url))
    return ui.TextDisplay(text)


def _loading_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{carregarAnimado} **{text}**", inter_or_guild),  # noqa: F403
        )
    ]


async def _v2_edit_response(inter: Any, components: List[ui.UIComponent]) -> None:
    await inter.response.edit_message(embeds=[], components=components)


async def _v2_edit_original(inter: Any, components: List[ui.UIComponent]) -> None:
    await inter.edit_original_message(embeds=[], components=components)


async def _toast(inter: Any, content: str) -> None:
    try:
        await inter.followup.send(content=content, ephemeral=True)
    except Exception:
        pass


def _resolve_default_channel(cfg: Dict[str, Any]) -> Optional[int]:
    channel_id = cfg.get("channel_id")
    try:
        if channel_id:
            return int(channel_id)
    except Exception:
        pass
    try:
        with open("Database/Server/canais.json", "r", encoding="utf-8") as handle:
            canais = json.load(handle)
        if isinstance(canais, dict):
            value = canais.get("registroauditoria")
            return int(value) if value else None
    except Exception:
        return None
    return None


def _channel_label(inter: disnake.MessageInteraction, channel_id: Optional[int]) -> str:
    if not channel_id:
        return f"{negativo} `Nao definido`"  # noqa: F403
    channel = inter.guild.get_channel(int(channel_id)) if inter.guild else None
    if channel:
        return channel.mention
    return f"<#{channel_id}>"


def _bool_label(value: bool, *, on: str, off: str) -> str:
    return f"{positivo} {on}" if value else f"{negativo} {off}"  # noqa: F403


def _format_category_status(categories: Dict[str, Any]) -> str:
    lines = []
    for key, label in _CATEGORY_LABELS.items():
        enabled = bool(categories.get(key, True)) if isinstance(categories, dict) else True
        lines.append(f"- {label}: {_bool_label(enabled, on='Ativo', off='Off')}")
    return "\n".join(lines) if lines else "`-`"


def _count_by_category(logs: List[Dict[str, Any]]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for entry in logs:
        category = str(entry.get("category") or "sistema")
        counts[category] = counts.get(category, 0) + 1
    return counts


def _truncate(text: Any, limit: int) -> str:
    text = "" if text is None else str(text)
    if len(text) > limit:
        return text[: limit - 3] + "..."
    return text


def _format_target(target: Any) -> str:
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
    return _truncate(target, 80)


def _short_value(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return _truncate(value, 80)
    if isinstance(value, dict):
        return f"{{{len(value)} chaves}}"
    if isinstance(value, list):
        return f"[{len(value)} itens]"
    return _truncate(value, 80)


def _severity_label(value: Any) -> str:
    raw = str(value or "info").lower()
    if raw in {"warn", "warning", "aviso"}:
        return "Aviso"
    if raw in {"error", "erro", "critical", "critico"}:
        return "Critico"
    if raw in {"success", "sucesso"}:
        return "Sucesso"
    return "Info"


def _summarize_changes(changes: List[Dict[str, Any]]) -> str:
    if not changes:
        return ""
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
    if not parts:
        return ""
    return f"{len(changes)} ({', '.join(parts)})"


def _truncate_block(text: str, limit: int = 3500) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 20] + "\n...\n(truncado)"


def _format_changes_block(changes: List[Dict[str, Any]]) -> str:
    if not changes:
        return ""
    lines = []
    for item in changes[:_MAX_CHANGES]:
        kind = str(item.get("kind") or "update").lower()
        prefix = {"add": "+", "remove": "-", "update": "~"}.get(kind, "~")
        path = _truncate(item.get("path") or "campo", 32)
        before = _truncate(item.get("before", "<unset>"), 32)
        after = _truncate(item.get("after", "<unset>"), 32)
        lines.append(f"{prefix} {path}: {before} -> {after}")
    if len(changes) > _MAX_CHANGES:
        lines.append(f"... +{len(changes) - _MAX_CHANGES} mudancas")
    return "```\n" + "\n".join(lines) + "\n```"


def _format_extra_block(extra: Any) -> str:
    if not extra:
        return ""
    if not isinstance(extra, dict):
        return "```\n" + _truncate(extra, 200) + "\n```"
    lines = []
    for key in list(extra.keys())[:_MAX_EXTRA_ITEMS]:
        lines.append(f"{key}: {_short_value(extra.get(key))}")
    if len(extra) > _MAX_EXTRA_ITEMS:
        lines.append(f"... +{len(extra) - _MAX_EXTRA_ITEMS} itens")
    return "```\n" + "\n".join(lines) + "\n```"


def _entry_thumb_url(inter: disnake.MessageInteraction, entry: Dict[str, Any]) -> str:
    user_id = entry.get("user_id")
    if user_id and inter.guild:
        try:
            member = inter.guild.get_member(int(user_id))
        except Exception:
            member = None
        if member and getattr(member, "display_avatar", None):
            return member.display_avatar.url
    return _thumb_url(inter)


def _format_log_card(
    inter: disnake.MessageInteraction,
    entry: Dict[str, Any],
    *,
    include_changes: bool,
    include_extra: bool,
    compact: bool,
) -> List[ui.UIComponent]:
    ts = int(entry.get("timestamp") or 0)
    when = f"<t:{ts}:R>" if ts else "`-`"
    label = entry.get("label") or entry.get("action") or "Evento"
    category = entry.get("category") or "sistema"
    severity = _severity_label(entry.get("severity"))
    action = entry.get("action") or "-"
    user_id = entry.get("user_id")
    user_tag = entry.get("user_tag") or "Sistema"
    user_text = f"<@{user_id}>" if user_id else user_tag
    target_text = _format_target(entry.get("target"))
    channel_id = None
    source_text = ""
    context = entry.get("context") or {}
    if isinstance(context, dict):
        channel_id = context.get("channel_id")
        source_text = str(context.get("source") or "").strip()
    channel_text = f"<#{channel_id}>" if channel_id else ""

    header = f"{mensagem} **{_truncate(label, 72)}**"  # noqa: F403
    meta = f"-# {clock} {when} • {config2} {category} • {severity} • {user} {user_text}"  # noqa: F403
    lines = [meta, f"{config3} **Acao:** `{_truncate(action, 120)}`"]  # noqa: F403

    if target_text:
        lines.append(f"{procurar} **Alvo:** `{_truncate(target_text, 120)}`")  # noqa: F403
    if channel_text:
        lines.append(f"{canal} **Canal:** {channel_text}")  # noqa: F403
    if source_text:
        lines.append(f"{config2} **Origem:** `{_truncate(source_text, 80)}`")  # noqa: F403

    if not compact:
        changes = entry.get("changes") or []
        changes_summary = _summarize_changes(changes)
        if changes_summary:
            lines.append(f"{config3} **Mudancas:** {changes_summary}")  # noqa: F403
        if include_changes and changes:
            lines.append("**Mudancas**")
            lines.append(_format_changes_block(changes))

        extra = entry.get("extra") or {}
        if include_extra and extra:
            lines.append("**Detalhes**")
            lines.append(_format_extra_block(extra))

    entry_id = entry.get("id") or "-"
    lines.append(f"-# ID: {entry_id}")

    body = "\n".join(lines)
    return [
        _section_with_thumb_url(header, _entry_thumb_url(inter, entry)),
        ui.TextDisplay(body),
    ]


def _format_log_compact_block(entries: List[Dict[str, Any]]) -> str:
    blocks: List[str] = []
    for entry in entries:
        ts = int(entry.get("timestamp") or 0)
        when = f"<t:{ts}:R>" if ts else "`-`"
        label = entry.get("label") or entry.get("action") or "Evento"
        category = entry.get("category") or "sistema"
        severity = _severity_label(entry.get("severity"))
        action = entry.get("action") or "-"
        user_id = entry.get("user_id")
        user_tag = entry.get("user_tag") or "Sistema"
        user_text = f"<@{user_id}>" if user_id else user_tag
        target_text = _format_target(entry.get("target"))
        source_text = ""
        context = entry.get("context") or {}
        if isinstance(context, dict):
            source_text = str(context.get("source") or "").strip()
        changes = entry.get("changes") or []
        changes_summary = _summarize_changes(changes)

        lines = [
            f"{mensagem} **{_truncate(label, 72)}**",  # noqa: F403
            f"-# {clock} {when} • {config2} {category} • {severity} • {user} {user_text}",  # noqa: F403
            f"{config3} **Acao:** `{_truncate(action, 120)}`",  # noqa: F403
        ]
        if changes_summary:
            lines.append(f"{config3} **Mudancas:** {changes_summary}")  # noqa: F403
        if target_text:
            lines.append(f"{procurar} **Alvo:** `{_truncate(target_text, 120)}`")  # noqa: F403
        if source_text:
            lines.append(f"{config2} **Origem:** `{_truncate(source_text, 80)}`")  # noqa: F403
        blocks.append("\n".join(lines))
    if not blocks:
        return f"{negativo} `Nenhum evento encontrado.`"  # noqa: F403
    return _truncate_block("\n\n".join(blocks))


def _logs_summary(logs: List[Dict[str, Any]]) -> str:
    lines = [f"{db} **Eventos:** `{len(logs)}`"]  # noqa: F403
    if logs:
        last = logs[-1]
        label = _truncate(last.get("label") or last.get("action") or "Evento", 40)
        ts = int(last.get("timestamp") or 0)
        if ts:
            lines.append(f"{clock} **Ultimo:** `{label}` • <t:{ts}:R>")  # noqa: F403
    counts = _count_by_category(logs)
    if counts:
        lines.append("**Por categoria**")
        for key in sorted(counts.keys()):
            label = _CATEGORY_LABELS.get(key, key)
            lines.append(f"- {label}: `{counts[key]}`")
    return "\n".join(lines)


def _normalize_limit(value: Any) -> int:
    try:
        parsed = int(value)
    except Exception:
        return _LOG_LIMITS[1]
    return parsed if parsed in _LOG_LIMITS else _LOG_LIMITS[1]


def _auditoria_scope(cid: str) -> Optional[str]:
    if not cid:
        return None
    if cid in {
        "AuditoriaPainel",
        "AuditoriaViewLogs",
        "AuditoriaExportLogs",
        "AuditoriaLogsLimit",
        "AuditoriaRefresh",
        "AuditoriaLogsRefresh",
    }:
        return "auditoria.view"
    if cid in {
        "AuditoriaToggleEnabled",
        "AuditoriaToggleChannelLogs",
        "AuditoriaToggleFileLogs",
        "AuditoriaToggleChanges",
        "AuditoriaToggleExtra",
        "AuditoriaToggleCompact",
        "AuditoriaRetention",
        "AuditoriaChannelClear",
        "AuditoriaChannelSelect",
        "AuditoriaCategoriesSelect",
        "AuditoriaClearLogs",
        "AuditoriaTestLog",
    }:
        return "auditoria.manage"
    return None


class Panels:
    @staticmethod
    def ObterPainelInicial(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        cfg = load_audit_config()
        logs = list_audit_logs()
        channel_id = _resolve_default_channel(cfg)

        enabled = bool(cfg.get("enabled", True))
        log_channel = bool(cfg.get("log_to_channel", True))
        log_file = bool(cfg.get("log_to_file", True))
        retention_days = int(cfg.get("retention_days") or 0)
        max_entries = int(cfg.get("max_entries") or 0)
        include_changes = bool(cfg.get("include_changes", True))
        include_extra = bool(cfg.get("include_extra", True))
        compact_mode = bool(cfg.get("compact", True))

        manage_ok, _ = avaliar_permissao(inter.user.id, "auditoria.manage")

        header = "**Auditoria**\n-# Configuracoes e mudancas registradas do servidor."
        retention_label = f"{retention_days}d" if retention_days else "Sem limite"
        max_label = str(max_entries) if max_entries else "Sem limite"
        summary_lines = [
            f"{safety} **Sistema:** {_bool_label(enabled, on='Ativo', off='Desativado')}",  # noqa: F403
            f"{canal} **Canal:** {_channel_label(inter, channel_id)}",  # noqa: F403
            f"{db} **Destino:** {_bool_label(log_channel, on='Canal', off='Canal off')} / "  # noqa: F403
            f"{_bool_label(log_file, on='Arquivo', off='Arquivo off')}",
            f"{clock} **Retencao:** `{retention_label}` | max `{max_label}`",  # noqa: F403
            f"{config3} **Mudancas:** {_bool_label(include_changes, on='Diff', off='Diff off')} / "  # noqa: F403
            f"{_bool_label(include_extra, on='Extra', off='Extra off')}",
            f"{preview} **Modo:** `{'Compacto' if compact_mode else 'Detalhado'}`",  # noqa: F403
        ]
        channel_ok = False
        if channel_id and inter.guild:
            channel_ok = bool(inter.guild.get_channel(int(channel_id)))
        if log_channel and not channel_id:
            summary_lines.append(f"{negativo} Defina um canal para enviar os logs.")  # noqa: F403
        if log_channel and channel_id and inter.guild and not channel_ok:
            summary_lines.append(f"{negativo} Canal configurado nao encontrado.")  # noqa: F403
        summary = "\n".join(summary_lines)

        categories_text = "**Categorias**\n" + _format_category_status(cfg.get("categories", {}))
        logs_text = _logs_summary(logs)
        history_text = "**Ultimos eventos**\n" + _format_log_compact_block(logs[-3:] if logs else [])

        toggle_enabled = ui.Button(
            label="Sistema",
            style=disnake.ButtonStyle.success if enabled else disnake.ButtonStyle.secondary,
            emoji=safety,  # noqa: F403
            custom_id="AuditoriaToggleEnabled",
            disabled=not manage_ok,
        )
        toggle_changes = ui.Button(
            label="Mudancas",
            style=disnake.ButtonStyle.success if include_changes else disnake.ButtonStyle.secondary,
            emoji=config3,  # noqa: F403
            custom_id="AuditoriaToggleChanges",
            disabled=not manage_ok,
        )
        toggle_extra = ui.Button(
            label="Extras",
            style=disnake.ButtonStyle.success if include_extra else disnake.ButtonStyle.secondary,
            emoji=preview,  # noqa: F403
            custom_id="AuditoriaToggleExtra",
            disabled=not manage_ok,
        )
        toggle_compact = ui.Button(
            label="Compacto",
            style=disnake.ButtonStyle.success if compact_mode else disnake.ButtonStyle.secondary,
            emoji=preview,  # noqa: F403
            custom_id="AuditoriaToggleCompact",
            disabled=not manage_ok,
        )
        toggle_channel = ui.Button(
            label="Canal",
            style=disnake.ButtonStyle.success if log_channel else disnake.ButtonStyle.secondary,
            emoji=canal,  # noqa: F403
            custom_id="AuditoriaToggleChannelLogs",
            disabled=not manage_ok,
        )
        toggle_file = ui.Button(
            label="Arquivo",
            style=disnake.ButtonStyle.success if log_file else disnake.ButtonStyle.secondary,
            emoji=db,  # noqa: F403
            custom_id="AuditoriaToggleFileLogs",
            disabled=not manage_ok,
        )

        retention_btn = ui.Button(
            label="Retencao",
            style=disnake.ButtonStyle.secondary,
            emoji=clock,  # noqa: F403
            custom_id="AuditoriaRetention",
            disabled=not manage_ok,
        )
        clear_channel_btn = ui.Button(
            label="Remover canal",
            style=disnake.ButtonStyle.secondary,
            emoji=apagar,  # noqa: F403
            custom_id="AuditoriaChannelClear",
            disabled=not manage_ok or not channel_id,
        )
        test_log_btn = ui.Button(
            label="Teste",
            style=disnake.ButtonStyle.secondary,
            emoji=mensagem,  # noqa: F403
            custom_id="AuditoriaTestLog",
            disabled=not manage_ok,
        )
        refresh_btn = ui.Button(
            label="Atualizar",
            style=disnake.ButtonStyle.secondary,
            emoji=atualizado,  # noqa: F403
            custom_id="AuditoriaRefresh",
        )
        view_logs_btn = ui.Button(
            label="Ver logs",
            style=disnake.ButtonStyle.secondary,
            emoji=lupa,  # noqa: F403
            custom_id="AuditoriaViewLogs",
        )
        export_btn = ui.Button(
            label="Exportar",
            style=disnake.ButtonStyle.secondary,
            emoji=save,  # noqa: F403
            custom_id="AuditoriaExportLogs",
        )
        clear_logs_btn = ui.Button(
            label="Limpar logs",
            style=disnake.ButtonStyle.danger,
            emoji=apagar,  # noqa: F403
            custom_id="AuditoriaClearLogs",
            disabled=not manage_ok,
        )

        channel_select = ui.ChannelSelect(
            placeholder="Selecionar canal de auditoria",
            custom_id="AuditoriaChannelSelect",
            channel_types=[disnake.ChannelType.text],
            min_values=1,
            max_values=1,
            disabled=not manage_ok,
        )

        options = []
        categories = cfg.get("categories", {}) if isinstance(cfg.get("categories", {}), dict) else {}
        for key, label in _CATEGORY_LABELS.items():
            options.append(
                disnake.SelectOption(
                    label=label,
                    value=key,
                    default=bool(categories.get(key, True)),
                )
            )

        categories_select = ui.StringSelect(
            placeholder="Selecionar categorias ativas",
            custom_id="AuditoriaCategoriesSelect",
            options=options if options else [disnake.SelectOption(label="Sem categorias", value="none")],
            min_values=0,
            max_values=len(options) if options else 1,
            disabled=not manage_ok or not options,
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(summary),
                ui.Separator(),
                ui.TextDisplay(categories_text),
                ui.Separator(),
                ui.TextDisplay(logs_text),
                ui.Separator(),
                ui.TextDisplay(history_text),
                ui.Separator(),
                ui.ActionRow(toggle_enabled, toggle_channel, toggle_file, toggle_changes, toggle_extra),
                ui.ActionRow(toggle_compact, retention_btn, clear_channel_btn, test_log_btn, refresh_btn),
                ui.ActionRow(view_logs_btn, export_btn, clear_logs_btn),
                ui.ActionRow(channel_select),
                ui.ActionRow(categories_select),
            )
        ]

    @staticmethod
    def ObterPainelLogs(inter: disnake.MessageInteraction, limit: int = _LOG_LIMITS[1]) -> List[ui.UIComponent]:
        logs = list_audit_logs()
        cfg = load_audit_config()
        limit = _normalize_limit(limit)
        manage_ok, _ = avaliar_permissao(inter.user.id, "auditoria.manage")

        header = f"**Auditoria - Logs**\n-# Ultimos {limit} eventos registrados."
        summary = _logs_summary(logs)

        entries = logs[-limit:] if logs else []
        compact = limit > 10
        include_changes = bool(cfg.get("include_changes", True))
        include_extra = bool(cfg.get("include_extra", True))

        components: List[ui.UIComponent] = [
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(summary),
            ui.Separator(),
        ]

        if compact:
            components.append(ui.TextDisplay("-# Modo compacto ativo para listas longas."))

        if compact:
            components.append(ui.TextDisplay(_format_log_compact_block(entries)))
        else:
            if not entries:
                components.append(ui.TextDisplay(f"{negativo} `Nenhum evento encontrado.`"))  # noqa: F403
            else:
                for idx, entry in enumerate(entries):
                    components.extend(
                        _format_log_card(
                            inter,
                            entry,
                            include_changes=include_changes,
                            include_extra=include_extra,
                            compact=compact,
                        )
                    )
                    if idx != len(entries) - 1:
                        components.append(ui.Separator())

        options = [
            disnake.SelectOption(label="Ultimos 5", value="5", default=limit == 5),
            disnake.SelectOption(label="Ultimos 10", value="10", default=limit == 10),
            disnake.SelectOption(label="Ultimos 25", value="25", default=limit == 25),
        ]
        limit_select = ui.StringSelect(
            placeholder="Quantidade de eventos",
            custom_id="AuditoriaLogsLimit",
            options=options,
            min_values=1,
            max_values=1,
        )

        components.extend(
            [
                ui.Separator(),
                ui.ActionRow(limit_select),
                ui.ActionRow(
                    ui.Button(
                        label="Voltar",
                        style=disnake.ButtonStyle.secondary,
                        emoji=voltar,  # noqa: F403
                        custom_id="AuditoriaPainel",
                    ),
                    ui.Button(
                        label="Atualizar",
                        style=disnake.ButtonStyle.secondary,
                        emoji=atualizado,  # noqa: F403
                        custom_id="AuditoriaLogsRefresh",
                    ),
                    ui.Button(
                        label="Exportar",
                        style=disnake.ButtonStyle.secondary,
                        emoji=save,  # noqa: F403
                        custom_id="AuditoriaExportLogs",
                    ),
                    ui.Button(
                        label="Limpar logs",
                        style=disnake.ButtonStyle.danger,
                        emoji=apagar,  # noqa: F403
                        custom_id="AuditoriaClearLogs",
                        disabled=not manage_ok,
                    ),
                ),
            ]
        )

        return [ui.Container(*components)]


class Modals:
    class RetencaoModal(disnake.ui.Modal):
        def __init__(self):
            cfg = load_audit_config()
            components = [
                disnake.ui.TextInput(
                    label="Dias de retencao (0 desativa)",
                    custom_id="retention_days",
                    style=disnake.TextInputStyle.short,
                    required=False,
                    value=str(cfg.get("retention_days") or ""),
                ),
                disnake.ui.TextInput(
                    label="Maximo de eventos (0 sem limite)",
                    custom_id="max_entries",
                    style=disnake.TextInputStyle.short,
                    required=False,
                    value=str(cfg.get("max_entries") or ""),
                ),
            ]
            super().__init__(title="Configurar retencao", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            raw_days = (inter.text_values.get("retention_days") or "").strip()
            raw_max = (inter.text_values.get("max_entries") or "").strip()

            if raw_days:
                try:
                    days = max(0, int(raw_days))
                except Exception:
                    return await inter.response.send_message(
                        f"{negativo} Informe um numero valido para dias.",  # noqa: F403
                        ephemeral=True,
                    )
            else:
                days = None

            if raw_max:
                try:
                    max_entries = max(0, int(raw_max))
                except Exception:
                    return await inter.response.send_message(
                        f"{negativo} Informe um numero valido para maximo de eventos.",  # noqa: F403
                        ephemeral=True,
                    )
            else:
                max_entries = None

            await _v2_edit_response(inter, _loading_components(inter, "Salvando retencao..."))
            with audit_context(inter=inter, source="panel.auditoria", extra={"modal": "Retencao"}):
                cfg = load_audit_config()
                if days is not None:
                    cfg["retention_days"] = days
                if max_entries is not None:
                    cfg["max_entries"] = max_entries
                save_audit_config(cfg)
            await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))


class AuditoriaCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.slash_command(name="auditoria")
    async def auditoria(self, inter: disnake.ApplicationCommandInteraction):
        if not VerificarDM(inter):
            return await inter.response.send_message(
                f"{negativo} Use este comando apenas em servidores.", ephemeral=True  # noqa: F403
            )
        ok, reason = avaliar_permissao(inter.user.id, "auditoria.view")
        if not ok:
            return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403

        await inter.response.defer(ephemeral=True)
        await inter.followup.send(components=Panels.ObterPainelInicial(inter), ephemeral=True)

    @commands.Cog.listener("on_button_click")
    async def AuditoriaButtonListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        scope = _auditoria_scope(cid)
        if scope:
            ok, reason = avaliar_permissao(inter.user.id, scope)
            if not ok:
                return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403
        if not VerificarDM(inter):
            return await inter.response.send_message(
                f"{negativo} Use este comando apenas em servidores.", ephemeral=True  # noqa: F403
            )

        with audit_context(inter=inter, source="panel.auditoria", extra={"custom_id": cid}):
            if cid == "AuditoriaPainel":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando auditoria..."))
                await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))
                return

            if cid == "AuditoriaViewLogs":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando logs..."))
                await _v2_edit_original(inter, Panels.ObterPainelLogs(inter))
                return

            if cid == "AuditoriaRefresh":
                await _v2_edit_response(inter, _loading_components(inter, "Atualizando auditoria..."))
                await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))
                return

            if cid == "AuditoriaToggleEnabled":
                await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
                cfg = load_audit_config()
                cfg["enabled"] = not bool(cfg.get("enabled", True))
                save_audit_config(cfg)
                await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))
                return

            if cid == "AuditoriaToggleChannelLogs":
                await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
                cfg = load_audit_config()
                cfg["log_to_channel"] = not bool(cfg.get("log_to_channel", True))
                save_audit_config(cfg)
                await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))
                return

            if cid == "AuditoriaToggleFileLogs":
                await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
                cfg = load_audit_config()
                cfg["log_to_file"] = not bool(cfg.get("log_to_file", True))
                save_audit_config(cfg)
                await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))
                return

            if cid == "AuditoriaToggleChanges":
                await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
                cfg = load_audit_config()
                cfg["include_changes"] = not bool(cfg.get("include_changes", True))
                save_audit_config(cfg)
                await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))
                return

            if cid == "AuditoriaToggleExtra":
                await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
                cfg = load_audit_config()
                cfg["include_extra"] = not bool(cfg.get("include_extra", True))
                save_audit_config(cfg)
                await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))
                return

            if cid == "AuditoriaToggleCompact":
                await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
                cfg = load_audit_config()
                cfg["compact"] = not bool(cfg.get("compact", True))
                save_audit_config(cfg)
                await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))
                return

            if cid == "AuditoriaRetention":
                await inter.response.send_modal(Modals.RetencaoModal())
                return

            if cid == "AuditoriaChannelClear":
                await _v2_edit_response(inter, _loading_components(inter, "Removendo canal..."))
                cfg = load_audit_config()
                cfg["channel_id"] = None
                save_audit_config(cfg)
                await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))
                return

            if cid == "AuditoriaTestLog":
                await _v2_edit_response(inter, _loading_components(inter, "Enviando teste..."))
                cfg = load_audit_config()
                if not cfg.get("enabled", True):
                    await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))
                    await _toast(inter, f"{negativo} Sistema de auditoria desativado.")  # noqa: F403
                    return
                channel_id = _resolve_default_channel(cfg)
                entry = await log_audit_event(
                    inter=inter,
                    action="auditoria.test",
                    category="auditoria",
                    label="Teste de auditoria",
                    target={"type": "sistema", "id": "auditoria"},
                    extra={"mensagem": "Evento de teste enviado pelo painel."},
                    severity="success",
                    source="panel.auditoria",
                )
                await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))
                if cfg.get("log_to_channel", True) and not channel_id:
                    await _toast(inter, f"{negativo} Canal de auditoria nao definido.")  # noqa: F403
                if not entry:
                    await _toast(inter, f"{negativo} Log de teste ignorado. Verifique as categorias.")  # noqa: F403
                else:
                    await _toast(inter, f"{positivo} Log de teste enviado.")  # noqa: F403
                return

            if cid == "AuditoriaClearLogs":
                await _v2_edit_response(inter, _loading_components(inter, "Limpando logs..."))
                clear_audit_logs()
                await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))
                return

            if cid == "AuditoriaExportLogs":
                logs = list_audit_logs()
                data = io.BytesIO()
                data.write(json.dumps(logs, indent=2, ensure_ascii=True).encode("utf-8"))
                data.seek(0)
                file = disnake.File(fp=data, filename="auditoria_logs.json")
                await inter.response.send_message(content="Arquivo gerado.", file=file, ephemeral=True)
                return

            if cid == "AuditoriaLogsRefresh":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando logs..."))
                await _v2_edit_original(inter, Panels.ObterPainelLogs(inter))
                return

    @commands.Cog.listener("on_dropdown")
    async def AuditoriaDropdownListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        scope = _auditoria_scope(cid)
        if scope:
            ok, reason = avaliar_permissao(inter.user.id, scope)
            if not ok:
                return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403
        if not VerificarDM(inter):
            return await inter.response.send_message(
                f"{negativo} Use este comando apenas em servidores.", ephemeral=True  # noqa: F403
            )

        with audit_context(inter=inter, source="panel.auditoria", extra={"custom_id": cid}):
            if cid == "AuditoriaChannelSelect":
                if not inter.values:
                    return
                await _v2_edit_response(inter, _loading_components(inter, "Salvando canal..."))
                cfg = load_audit_config()
                cfg["channel_id"] = int(inter.values[0])
                save_audit_config(cfg)
                await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))
                return

            if cid == "AuditoriaCategoriesSelect":
                await _v2_edit_response(inter, _loading_components(inter, "Salvando categorias..."))
                selected = set(inter.values or [])
                cfg = load_audit_config()
                categories = cfg.get("categories", {}) if isinstance(cfg.get("categories", {}), dict) else {}
                for key in _CATEGORY_LABELS.keys():
                    categories[key] = key in selected
                cfg["categories"] = categories
                save_audit_config(cfg)
                await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))
                return

            if cid == "AuditoriaLogsLimit":
                if not inter.values:
                    return
                limit = _normalize_limit(inter.values[0])
                await _v2_edit_response(inter, _loading_components(inter, "Carregando logs..."))
                await _v2_edit_original(inter, Panels.ObterPainelLogs(inter, limit=limit))
                return


def setup(bot: commands.Bot):
    bot.add_cog(AuditoriaCommand(bot))
