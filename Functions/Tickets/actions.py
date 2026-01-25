from __future__ import annotations

import re
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

import disnake
from disnake import ui
from disnake.ext import commands

from Functions import CarregarEmojis as emoji_db
from Functions.Auditoria import log_audit_event
from Functions.VerificarPerms import verificar_acesso_sistema, verificar_permissao
from Functions.Tickets import helpers, meta, panels, transcripts
from Functions.Tickets.formatting import SafeFormatter, render_template, safe_emoji

# =============================================================================
# Emojis (db-backed)
# =============================================================================


def _emoji_map() -> Dict[str, str]:
    mapping = getattr(emoji_db, "emojis", {})
    return mapping if isinstance(mapping, dict) else {}

# =============================================================================
# Component IDs (custom_id) — curtos e estáveis (<= 100 chars)
# =============================================================================

CID_PREFIX = "tktv2"


def cid(action: str, *parts: Union[str, int, bool]) -> str:
    chunks: List[str] = [CID_PREFIX, action]
    for p in parts:
        if isinstance(p, bool):
            chunks.append("1" if p else "0")
        else:
            chunks.append(str(p))
    value = ":".join(chunks)
    return value[:100]


def parse_cid(custom_id: Optional[str]) -> Optional[Tuple[str, List[str]]]:
    if not custom_id:
        return None
    if not custom_id.startswith(f"{CID_PREFIX}:"):
        return None
    parts = custom_id.split(":")
    if len(parts) < 2:
        return None
    return parts[1], parts[2:]


def get_interaction_custom_id(inter: disnake.Interaction) -> Optional[str]:
    component = getattr(inter, "component", None)
    cid_value = getattr(component, "custom_id", None)
    if cid_value:
        return cid_value
    data = getattr(inter, "data", None)
    if isinstance(data, dict):
        return data.get("custom_id")
    return getattr(data, "custom_id", None)


# =============================================================================
# Emoji helpers (texto e emoji de botão)
# =============================================================================


def _get_guild_emoji(guild: Optional[disnake.Guild], name: str) -> Optional[disnake.Emoji]:
    if not guild:
        return None
    return disnake.utils.get(guild.emojis, name=name)


def emote(name: str, guild: Optional[disnake.Guild] = None) -> str:
    """
    Retorna uma string que renderiza emoji custom quando possivel e
    usa o mapeamento da DB como fallback.
    """
    emoji_obj = _get_guild_emoji(guild, name)
    if emoji_obj:
        return str(emoji_obj)
    mapping = _emoji_map()
    return mapping.get(name, "")


def emote_button(name: str, guild: Optional[disnake.Guild] = None) -> Optional[Union[disnake.Emoji, disnake.PartialEmoji, str]]:
    """
    Retorna um objeto/valor compatível com emoji=... para Botões/SelectOptions.
    Tenta:
    - Emoji real do servidor (melhor)
    - safe_emoji(...) (se suportar)
    - Unicode (se houver)
    """
    emoji_obj = _get_guild_emoji(guild, name)
    if emoji_obj:
        return emoji_obj

    raw = _emoji_map().get(name)
    if not raw:
        return None

    try:
        parsed = safe_emoji(raw)
        if parsed:
            return parsed
    except Exception:
        pass

    # Se por acaso for unicode (não é o caso aqui), retorna como string.
    if raw and not (raw.startswith(":") and raw.endswith(":")):
        return raw

    return None


def emoji_placeholders(guild: Optional[disnake.Guild]) -> Dict[str, str]:
    mapping = _emoji_map()
    return {k: emote(k, guild) for k in mapping.keys()}


# =============================================================================
# UI v2 helpers — tudo em Containers/Sections/TextDisplay
# =============================================================================

V2_FLAGS = disnake.MessageFlags(is_components_v2=True)

PANEL_META: Dict[str, Tuple[str, disnake.Colour]] = {
    "success": ("positivo", disnake.Colour.green()),
    "error": ("negativo", disnake.Colour.red()),
    "info": ("config2", disnake.Colour.blurple()),
    "warning": ("sino", disnake.Colour.orange()),
    "loading": ("carregarAnimado", disnake.Colour.blurple()),
}


def _mk_title(guild: Optional[disnake.Guild], icon_name: str, title: str) -> str:
    return f"# {emote(icon_name, guild)} {title}"


def build_panel(
    *,
    guild: Optional[disnake.Guild],
    kind: str,
    title: str,
    description: Optional[str] = None,
    lines: Optional[Iterable[str]] = None,
    sections: Optional[List[ui.Section]] = None,
    actions: Optional[List[ui.ActionRow]] = None,
    spoiler: bool = False,
) -> List[ui.UIComponent]:
    icon, accent = PANEL_META.get(kind, PANEL_META["info"])
    children: List[ui.UIComponent] = [ui.TextDisplay(_mk_title(guild, icon, title))]

    if description:
        children.append(ui.TextDisplay(description))

    if lines:
        children.append(ui.Separator())
        children.append(ui.TextDisplay("\n".join(lines)))

    if sections:
        children.append(ui.Separator())
        children.extend(sections)

    if actions:
        children.append(ui.Separator())
        children.extend(actions)

    return [ui.Container(*children, accent_colour=accent, spoiler=spoiler)]


async def send_v2(
    inter: disnake.Interaction,
    components: List[ui.UIComponent],
    *,
    ephemeral: bool = False,
    delete_after: Optional[float] = None,
) -> None:
    payload = {
        "components": components,
        "ephemeral": ephemeral,
        "flags": V2_FLAGS,
    }
    if delete_after is not None:
        payload["delete_after"] = delete_after
    if inter.response.is_done():
        await inter.followup.send(**payload)
    else:
        await inter.response.send_message(**payload)


async def edit_response_v2(
    inter: disnake.Interaction,
    components: List[ui.UIComponent],
    *,
    delete_after: Optional[float] = None,
) -> None:
    payload = {
        "components": components,
        "flags": V2_FLAGS,
    }
    if delete_after is not None:
        payload["delete_after"] = delete_after
    if not inter.response.is_done():
        await inter.response.send_message(**payload)
        return
    try:
        await inter.edit_original_response(**payload)
        return
    except Exception:
        pass
    try:
        await inter.edit_original_message(**payload)
    except Exception:
        pass


async def edit_source_message_v2(inter: disnake.MessageInteraction, components: List[ui.UIComponent]) -> None:
    """
    Edita a mensagem que disparou a interação (botões/selects).
    Observação importante: em mensagens v2, content/embeds devem ficar nulos.
    """
    payload = {"content": None, "embeds": None, "components": components}
    payload_v2 = dict(payload, flags=V2_FLAGS)
    if inter.response.is_done():
        try:
            await inter.edit_original_message(**payload_v2)
            return
        except Exception:
            try:
                await inter.edit_original_message(**payload)
                return
            except Exception:
                pass
            try:
                await inter.edit_original_response(**payload_v2)
                return
            except Exception:
                pass
    try:
        await inter.response.edit_message(**payload_v2)
    except Exception:
        try:
            await inter.response.edit_message(**payload)
            return
        except Exception:
            pass
        try:
            await inter.edit_original_message(**payload)
        except Exception:
            pass


async def defer_update(inter: disnake.MessageInteraction) -> None:
    """
    Defer apropriado para interações de componentes, evitando "interaction failed".
    """
    try:
        await inter.response.defer()
    except Exception:
        pass


def md_kv(icon: str, label: str, value: str) -> str:
    return f"{icon} **{label}:** {value}"


# =============================================================================
# Ticket helpers
# =============================================================================


async def _deny_no_panel(inter: disnake.Interaction, reason: str) -> None:
    """
    Envia erro sem container/painel para usuarios sem permissao.
    """
    message = reason.strip() if isinstance(reason, str) and reason.strip() else "Sem permissao."
    prefix = emote("negativo", getattr(inter, "guild", None))
    content = f"{prefix} {message}".strip()
    if inter.response.is_done():
        await inter.followup.send(content=content, ephemeral=True)
    else:
        await inter.response.send_message(content=content, ephemeral=True)


async def _require_ticket_access(inter: disnake.MessageInteraction) -> bool:
    ok, reason = verificar_acesso_sistema(inter.user.id, "ticket")
    if ok:
        return True
    await _deny_no_panel(inter, reason)
    return False


async def _ticket_context(
    inter: disnake.MessageInteraction,
) -> Tuple[Optional[str], Optional[Dict[str, Any]], Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    open_id, record = await helpers.find_open_record(inter.bot, inter.channel.id)
    if not record:
        return None, None, None, None
    ticket_data = helpers.get_ticket_data(record.get("ticketID"))
    category_data = helpers.get_category_data(record.get("ticketID"), record.get("categoriaID"))
    return open_id, record, ticket_data, category_data


def _format_ts(ts: Optional[float]) -> str:
    if not ts:
        return "`N/A`"
    return f"<t:{int(ts)}:f>"


def _is_owner(record: Dict[str, Any], user_id: int) -> bool:
    return str(record.get("user_id")) == str(user_id)


def _ticket_member_allow_overwrite() -> disnake.PermissionOverwrite:
    return disnake.PermissionOverwrite(
        view_channel=True,
        send_messages=True,
        read_message_history=True,
        attach_files=True,
        embed_links=True,
        send_messages_in_threads=True,
    )


def _ticket_member_deny_overwrite() -> disnake.PermissionOverwrite:
    return disnake.PermissionOverwrite(
        view_channel=False,
        send_messages=False,
        read_message_history=False,
        send_messages_in_threads=False,
    )


async def _ensure_thread_send_permission(thread: disnake.Thread, member: disnake.Member) -> None:
    parent = thread.parent
    if not parent:
        return
    overwrite = parent.overwrites_for(member)
    if overwrite.send_messages_in_threads is True:
        return
    overwrite.send_messages_in_threads = True
    try:
        await parent.set_permissions(member, overwrite=overwrite)
    except Exception:
        pass


ACTION_SCOPES: Dict[str, str] = {
    "panel_attendant": "ticket.action.panel_atendente",
    "panel_user": "ticket.action.panel_usuario",
    "info": "ticket.action.info",
    "claim": "ticket.action.claim",
    "remind": "ticket.action.remind",
    "close": "ticket.action.close",
    "add_user": "ticket.action.add_user",
    "remove_user": "ticket.action.remove_user",
    "transfer": "ticket.action.transfer",
    "notify": "ticket.action.notify",
    "rename": "ticket.action.rename",
    "priority": "ticket.action.priority",
    "resolved": "ticket.action.resolved",
    "archive": "ticket.action.archive",
    "history": "ticket.action.history",
    "transcript": "ticket.action.transcript",
    "notes": "ticket.action.notes",
    "payment": "ticket.action.payment",
    "call_manage": "ticket.action.call_manage",
    "call_approve": "ticket.action.call_approve",
}


def _staff_action_allowed(inter: disnake.MessageInteraction, ticket_data: Dict[str, Any], scope: str) -> Tuple[bool, str]:
    if not helpers.is_staff(inter.user, ticket_data):
        return False, "Você não faz parte da equipe deste ticket."
    if not verificar_permissao(inter.user.id, scope):
        return False, "Você não tem permissão para executar esta ação."
    return True, ""



async def _ensure_staff_action(
    inter: disnake.MessageInteraction,
    ticket_data: Dict[str, Any],
    scope: str,
) -> bool:
    ok, reason = _staff_action_allowed(inter, ticket_data, scope)
    if ok:
        return True
    await _deny_no_panel(inter, reason)
    return False

def _extra_messages(cfg: Dict[str, Any]) -> Dict[str, str]:
    defaults = {
        "add_user_message": "{positivo} {alvo_mention} foi adicionado ao ticket por {autor_mention}.",
        "add_user_dm": "{ticket} Você foi adicionado ao ticket **{channel_name}** em **{guild_name}**.",
        "remove_user_message": "{negativo} {alvo_mention} foi removido do ticket por {autor_mention}.",
        "remove_user_dm": "{ticket} Você foi removido do ticket **{channel_name}** em **{guild_name}**.",
        "transfer_message": "{arrow} {autor_mention} transferiu o ticket de {old_owner_mention} para {new_owner_mention}.",
        "notify_staff_to_user": "{sino} Olá {user_mention}, há uma atualização no ticket **{channel_name}**.",
        "notify_user_to_staff": "{sino} {user_mention} solicitou atenção no ticket **{channel_name}**.",
        "call_request_message": "{canal} {autor_mention} solicitou uma call neste ticket.",
        "call_created_message": "{canal} Uma call foi criada por {autor_mention}.",
        "call_created_dm": "{canal} Uma call foi criada para o seu ticket **{channel_name}**.\nConvite: {invite_url}",
        "transcript_dm": "{recibo} Aqui está o transcript do seu ticket **{channel_name}**.",
        "review_log": "{star} Nova avaliação do ticket **{channel_name}** por {user_mention}: {rating}/5",
        "note_added": "{mensagem} Uma nota interna foi adicionada por {autor_mention}.",
    }
    messages = cfg.get("mensagens_extras") if isinstance(cfg.get("mensagens_extras"), dict) else {}
    merged = dict(defaults)
    merged.update(messages)
    return merged


def _base_placeholders(
    *,
    inter: disnake.MessageInteraction,
    record: Dict[str, Any],
    ticket_data: Optional[Dict[str, Any]],
    category_data: Optional[Dict[str, Any]],
    owner_member: Optional[disnake.Member],
) -> SafeFormatter:
    data: Dict[str, Any] = {
        "autor_mention": inter.user.mention,
        "autor_name": inter.user.display_name,
        "user_mention": owner_member.mention if owner_member else f"<@{record.get('user_id')}>",
        "user_name": owner_member.display_name if owner_member else str(record.get("user_id") or ""),
        "channel_name": getattr(inter.channel, "name", "ticket"),
        "guild_name": inter.guild.name if inter.guild else "",
        "ticket_name": (ticket_data or {}).get("nome", "Ticket"),
        "categoria_name": (category_data or {}).get("nome", "Categoria"),
    }
    data.update(emoji_placeholders(inter.guild))
    return SafeFormatter(data)


async def send_setup_panel(channel: disnake.abc.Messageable) -> None:
    # Mantém compatibilidade com o painel existente (pode ser v1 ou v2 dependendo do projeto)
    try:
        await channel.send(components=panels.build_setup_panel_components())
    except Exception:
        pass


# =============================================================================
# UI helpers para DMs / mensagens de canal
# =============================================================================


async def send_channel_notice_v2(
    channel: disnake.abc.Messageable,
    *,
    guild: Optional[disnake.Guild],
    kind: str,
    title: str,
    text: str,
    actions: Optional[List[ui.ActionRow]] = None,
) -> None:
    try:
        await channel.send(
            components=build_panel(guild=guild, kind=kind, title=title, description=text, actions=actions),
            flags=V2_FLAGS,
        )
    except Exception:
        # fallback silencioso
        try:
            await channel.send(text)
        except Exception:
            pass


async def send_dm_notice_v2(
    member: disnake.abc.User,
    *,
    guild: Optional[disnake.Guild],
    kind: str,
    title: str,
    text: str,
    jump_url: Optional[str] = None,
) -> bool:
    actions: Optional[List[ui.ActionRow]] = None
    if jump_url:
        actions = [
            ui.ActionRow(
                ui.Button(
                    label="Abrir ticket",
                    style=disnake.ButtonStyle.link,
                    url=jump_url,
                    emoji=emote_button("canalText", guild) or emote_button("arrow", guild),
                )
            )
        ]

    try:
        await member.send(
            components=build_panel(guild=guild, kind=kind, title=title, description=text, actions=actions),
            flags=V2_FLAGS,
        )
        return True
    except disnake.Forbidden:
        return False
    except Exception:
        return False


# =============================================================================
# Ações (tudo em Components v2)
# =============================================================================

PRIORITY_PREFIX = {"normal": "p3", "medium": "p2", "high": "p1"}
PRIORITY_LABEL = {"normal": "Normal", "medium": "Média", "high": "Alta"}


async def ticket_info(inter: disnake.MessageInteraction) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, category_data = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(
            inter,
            build_panel(
                guild=inter.guild,
                kind="error",
                title="Ticket não encontrado",
                description="Este canal não parece ser um ticket válido.",
            ),
            ephemeral=True,
        )
        return

    if not _is_owner(record, inter.user.id):
        if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["info"]):
            return
    entry = meta.get_ticket_meta(inter.channel.id) or {}

    owner = inter.guild.get_member(int(record.get("user_id"))) if inter.guild else None
    assumed_by = entry.get("assumed_by") or record.get("claimed_by")
    staff_member = inter.guild.get_member(int(assumed_by)) if assumed_by and inter.guild else None

    prio_value = (entry.get("priority") or "normal").lower()
    prio_label = PRIORITY_LABEL.get(prio_value, "Não definida")

    resolved = bool(entry.get("resolved"))
    archived = bool(entry.get("archived"))

    call_id = entry.get("call_channel_id")
    call_channel = inter.guild.get_channel(int(call_id)) if call_id and inter.guild else None

    lines = [
        md_kv(emote("user", inter.guild), "Dono", owner.mention if owner else f"<@{record.get('user_id')}>"),
        md_kv(emote("clock", inter.guild), "Criado em", _format_ts(record.get("created_at"))),
        md_kv(emote("safety", inter.guild), "Atendente", staff_member.mention if staff_member else "`Ninguém`"),
        md_kv(emote("config2", inter.guild), "Prioridade", f"`{prio_label}`"),
        md_kv(emote("atualizado", inter.guild), "Resolvido", "`Sim`" if resolved else "`Não`"),
        md_kv(emote("db", inter.guild), "Arquivado", "`Sim`" if archived else "`Não`"),
        md_kv(emote("canal", inter.guild), "Call", call_channel.mention if call_channel else "`Não criada`"),
        md_kv(emote("ticket", inter.guild), "Ticket", f"`{ticket_data.get('nome', 'Ticket')}`"),
        md_kv(emote("diretorio", inter.guild), "Categoria", f"`{(category_data or {}).get('nome', 'Categoria')}`"),
    ]

    await send_v2(
        inter,
        build_panel(
            guild=inter.guild,
            kind="info",
            title="Informações do ticket",
            lines=lines,
        ),
        ephemeral=True,
    )


async def add_user(inter: disnake.MessageInteraction, *, allow_owner: bool) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(
            inter,
            build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar os dados deste ticket."),
            ephemeral=True,
        )
        return

    is_owner = _is_owner(record, inter.user.id)
    if not (allow_owner and is_owner):
        if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["add_user"]):
            return
    cancel_btn = ui.Button(
        label="Cancelar",
        style=disnake.ButtonStyle.secondary,
        emoji=emote_button("voltar", inter.guild) or emote_button("negativo", inter.guild),
        custom_id=cid("cancel"),
    )
    select = ui.UserSelect(
        placeholder="Selecione um usuário para adicionar…",
        min_values=1,
        max_values=1,
        custom_id=cid("add_user", 1 if allow_owner else 0),
    )

    sections = [
        ui.Section(
            "Escolha quem terá acesso a este ticket.",
            "O usuário selecionado poderá **ver** e **enviar mensagens** aqui.",
            accessory=cancel_btn,
        )
    ]

    await send_v2(
        inter,
        build_panel(
            guild=inter.guild,
            kind="info",
            title="Adicionar usuário",
            sections=sections,
            actions=[ui.ActionRow(select)],
        ),
        ephemeral=True,
    )


async def remove_user(inter: disnake.MessageInteraction, *, allow_owner: bool) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(
            inter,
            build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar os dados deste ticket."),
            ephemeral=True,
        )
        return

    is_owner = _is_owner(record, inter.user.id)
    if not (allow_owner and is_owner):
        if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["remove_user"]):
            return
    cancel_btn = ui.Button(
        label="Cancelar",
        style=disnake.ButtonStyle.secondary,
        emoji=emote_button("voltar", inter.guild) or emote_button("negativo", inter.guild),
        custom_id=cid("cancel"),
    )
    select = ui.UserSelect(
        placeholder="Selecione um usuário para remover…",
        min_values=1,
        max_values=1,
        custom_id=cid("remove_user", 1 if allow_owner else 0),
    )

    sections = [
        ui.Section(
            "Escolha quem será removido do ticket.",
            "O usuário selecionado perderá acesso a este canal.",
            accessory=cancel_btn,
        )
    ]

    await send_v2(
        inter,
        build_panel(
            guild=inter.guild,
            kind="warning",
            title="Remover usuário",
            sections=sections,
            actions=[ui.ActionRow(select)],
        ),
        ephemeral=True,
    )


async def transfer_ticket(inter: disnake.MessageInteraction, *, allow_owner: bool) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(
            inter,
            build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar os dados deste ticket."),
            ephemeral=True,
        )
        return

    is_owner = _is_owner(record, inter.user.id)
    if not (allow_owner and is_owner):
        if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["transfer"]):
            return
    cancel_btn = ui.Button(
        label="Cancelar",
        style=disnake.ButtonStyle.secondary,
        emoji=emote_button("voltar", inter.guild) or emote_button("negativo", inter.guild),
        custom_id=cid("cancel"),
    )
    select = ui.UserSelect(
        placeholder="Selecione o novo dono do ticket…",
        min_values=1,
        max_values=1,
        custom_id=cid("transfer_select", 1 if allow_owner else 0),
    )

    sections = [
        ui.Section(
            "Selecione o novo dono do ticket.",
            "Você poderá confirmar a transferência na próxima etapa.",
            accessory=cancel_btn,
        )
    ]

    await send_v2(
        inter,
        build_panel(
            guild=inter.guild,
            kind="info",
            title="Transferir ticket",
            sections=sections,
            actions=[ui.ActionRow(select)],
        ),
        ephemeral=True,
    )


class RenameTicketModal(ui.Modal):
    def __init__(self) -> None:
        components = [
            ui.TextInput(
                label="Novo nome do ticket",
                custom_id="new_name",
                style=disnake.TextInputStyle.short,
                max_length=100,
                required=True,
                placeholder="Ex.: suporte-pagamento",
            )
        ]
        super().__init__(title="Renomear ticket", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        new_name = (inter.text_values.get("new_name") or "").strip()
        if not new_name:
            await send_v2(
                inter,
                build_panel(guild=inter.guild, kind="error", title="Nome inválido", description="Informe um nome válido para o ticket."),
                ephemeral=True,
            )
            return

        for_thread = isinstance(inter.channel, disnake.Thread)
        old_name = getattr(inter.channel, "name", "ticket")
        safe_name = helpers.sanitize_channel_name(new_name, for_thread=for_thread)

        try:
            await inter.channel.edit(name=safe_name)
            meta.log_ticket_event(inter.channel.id, "rename", inter.user.id, {"new_name": safe_name})
            await log_audit_event(
                inter=inter,
                action="ticket.renomear",
                category="tickets",
                label="Renomear ticket",
                target={"type": "ticket", "id": inter.channel.id, "name": old_name},
                before={"nome": old_name},
                after={"nome": safe_name},
            )
            await send_v2(
                inter,
                build_panel(guild=inter.guild, kind="success", title="Ticket renomeado", description=f"{emote('editar', inter.guild)} Novo nome: `{safe_name}`"),
                ephemeral=True,
            )
        except Exception as exc:
            await send_v2(
                inter,
                build_panel(guild=inter.guild, kind="error", title="Falha ao renomear", description=f"Erro: `{exc}`"),
                ephemeral=True,
            )


async def rename_ticket(inter: disnake.MessageInteraction) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."), ephemeral=True)
        return

    if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["rename"]):
        return
    await inter.response.send_modal(RenameTicketModal())


async def set_priority(inter: disnake.MessageInteraction) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."), ephemeral=True)
        return

    if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["priority"]):
        return
    options = [
        disnake.SelectOption(
            label="Alta",
            value="high",
            description="Atendimento urgente (p1-...)",
            emoji=emote_button("mais2", inter.guild) or emote_button("sino", inter.guild),
        ),
        disnake.SelectOption(
            label="Média",
            value="medium",
            description="Atendimento padrão (p2-...)",
            emoji=emote_button("clock", inter.guild),
        ),
        disnake.SelectOption(
            label="Normal",
            value="normal",
            description="Fila normal (p3-...)",
            emoji=emote_button("menos2", inter.guild),
        ),
    ]

    select = ui.StringSelect(
        placeholder="Selecione a prioridade…",
        min_values=1,
        max_values=1,
        options=options,
        custom_id=cid("priority"),
    )

    cancel_btn = ui.Button(
        label="Cancelar",
        style=disnake.ButtonStyle.secondary,
        emoji=emote_button("voltar", inter.guild) or emote_button("negativo", inter.guild),
        custom_id=cid("cancel"),
    )

    await send_v2(
        inter,
        build_panel(
            guild=inter.guild,
            kind="info",
            title="Definir prioridade",
            sections=[
                ui.Section(
                    "Defina a prioridade do ticket.",
                    "Isso também ajusta o prefixo do canal (`p1-`, `p2-`, `p3-`).",
                    accessory=cancel_btn,
                )
            ],
            actions=[ui.ActionRow(select)],
        ),
        ephemeral=True,
    )


async def resolved_ticket(inter: disnake.MessageInteraction) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."), ephemeral=True)
        return

    if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["resolved"]):
        return
    base = re.sub(r"^(res-)", "", getattr(inter.channel, "name", ""), flags=re.IGNORECASE)
    for_thread = isinstance(inter.channel, disnake.Thread)
    new_name = helpers.sanitize_channel_name(f"res-{base}", for_thread=for_thread)

    try:
        await inter.channel.edit(name=new_name)
    except Exception:
        pass

    before_state = (meta.get_ticket_meta(inter.channel.id) or {}).get("resolved")
    meta.update_ticket_meta(inter.channel.id, {"resolved": True})
    meta.log_ticket_event(inter.channel.id, "resolved", inter.user.id, {"new_name": new_name})
    await log_audit_event(
        inter=inter,
        action="ticket.resolvido",
        category="tickets",
        label="Marcar resolvido",
        target={"type": "ticket", "id": inter.channel.id, "name": getattr(inter.channel, "name", "ticket")},
        before={"resolved": before_state},
        after={"resolved": True, "nome": new_name},
    )

    await send_v2(
        inter,
        build_panel(
            guild=inter.guild,
            kind="success",
            title="Ticket resolvido",
            description=f"{emote('atualizado', inter.guild)} Este ticket foi marcado como resolvido.",
        ),
        ephemeral=True,
    )


async def archive_ticket(inter: disnake.MessageInteraction) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."), ephemeral=True)
        return

    before_archived = (meta.get_ticket_meta(inter.channel.id) or {}).get("archived")

    if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["archive"]):
        return
    if isinstance(inter.channel, disnake.Thread):
        try:
            await inter.response.defer(ephemeral=True)
        except Exception:
            pass
        try:
            await inter.channel.edit(archived=True)
        except Exception as exc:
            await edit_response_v2(
                inter,
                build_panel(guild=inter.guild, kind="error", title="Falha ao arquivar", description=f"Erro: `{exc}`"),
            )
            return

        meta.update_ticket_meta(inter.channel.id, {"archived": True})
        meta.log_ticket_event(inter.channel.id, "archive", inter.user.id, {"status": "archived"})
        await log_audit_event(
            inter=inter,
            action="ticket.arquivar",
            category="tickets",
            label="Arquivar ticket",
            target={"type": "ticket", "id": inter.channel.id, "name": getattr(inter.channel, "name", "ticket")},
            before={"archived": before_archived},
            after={"archived": True},
        )
        await edit_response_v2(
            inter,
            build_panel(guild=inter.guild, kind="success", title="Arquivado", description=f"{emote('db', inter.guild)} Ticket arquivado com sucesso."),
        )
        return
    else:
        if not inter.guild:
            await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Erro", description="Este comando só funciona em servidor."), ephemeral=True)
            return

        owner = inter.guild.get_member(int(record.get("user_id"))) if inter.guild else None
        entry = meta.get_ticket_meta(inter.channel.id) or {}
        added_users = entry.get("added_users", []) if isinstance(entry.get("added_users", []), list) else []

        perm_cfg = (ticket_data.get("config") or {}).get("permissoes", {})
        staff_roles = perm_cfg.get("staff_roles", []) if isinstance(perm_cfg.get("staff_roles"), list) else []

        overwrites = dict(inter.channel.overwrites)

        def _set_send_messages(target: Union[disnake.Role, disnake.Member], value: bool) -> None:
            ow = overwrites.get(target, disnake.PermissionOverwrite())
            ow.send_messages = value
            overwrites[target] = ow

        _set_send_messages(inter.guild.default_role, False)

        if owner:
            _set_send_messages(owner, False)

        for uid in added_users:
            member = inter.guild.get_member(int(uid))
            if member:
                _set_send_messages(member, False)

        for rid in staff_roles:
            role = inter.guild.get_role(int(rid))
            if role:
                _set_send_messages(role, False)

        try:
            await inter.channel.edit(overwrites=overwrites)
        except Exception as exc:
            await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Falha ao arquivar", description=f"Erro: `{exc}`"), ephemeral=True)
            return

        # Aviso no canal com botão de reabrir (Components v2)
        reopen_btn = ui.Button(
            label="Reabrir ticket",
            style=disnake.ButtonStyle.secondary,
            emoji=emote_button("arrow", inter.guild) or emote_button("reload", inter.guild),
            custom_id=cid("unarchive"),
        )
        await send_channel_notice_v2(
            inter.channel,
            guild=inter.guild,
            kind="warning",
            title="Ticket arquivado",
            text=f"{emote('db', inter.guild)} Este ticket foi arquivado e está **bloqueado para mensagens**.\nClique em **Reabrir ticket** para desbloquear.",
            actions=[ui.ActionRow(reopen_btn)],
        )

    meta.update_ticket_meta(inter.channel.id, {"archived": True})
    meta.log_ticket_event(inter.channel.id, "archive", inter.user.id, {"status": "archived"})
    await log_audit_event(
        inter=inter,
        action="ticket.arquivar",
        category="tickets",
        label="Arquivar ticket",
        target={"type": "ticket", "id": inter.channel.id, "name": getattr(inter.channel, "name", "ticket")},
        before={"archived": before_archived},
        after={"archived": True},
    )

    await send_v2(
        inter,
        build_panel(guild=inter.guild, kind="success", title="Arquivado", description=f"{emote('db', inter.guild)} Ticket arquivado com sucesso."),
        ephemeral=True,
    )


async def unarchive_ticket(inter: disnake.MessageInteraction) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."), ephemeral=True)
        return

    before_archived = (meta.get_ticket_meta(inter.channel.id) or {}).get("archived")

    if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["archive"]):
        return
    if isinstance(inter.channel, disnake.Thread):
        try:
            await inter.channel.edit(archived=False)
        except Exception as exc:
            await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Falha ao reabrir", description=f"Erro: `{exc}`"), ephemeral=True)
            return
        try:
            if inter.message:
                await inter.message.delete()
        except Exception:
            pass
    else:
        if not inter.guild:
            await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Erro", description="Este comando só funciona em servidor."), ephemeral=True)
            return

        owner = inter.guild.get_member(int(record.get("user_id"))) if inter.guild else None
        entry = meta.get_ticket_meta(inter.channel.id) or {}
        added_users = entry.get("added_users", []) if isinstance(entry.get("added_users", []), list) else []

        perm_cfg = (ticket_data.get("config") or {}).get("permissoes", {})
        staff_roles = perm_cfg.get("staff_roles", []) if isinstance(perm_cfg.get("staff_roles"), list) else []

        overwrites = dict(inter.channel.overwrites)

        def _set_send_messages(target: Union[disnake.Role, disnake.Member], value: bool) -> None:
            ow = overwrites.get(target, disnake.PermissionOverwrite())
            ow.send_messages = value
            overwrites[target] = ow

        # Não reabrimos o @everyone; ticket continua privado.
        if owner:
            _set_send_messages(owner, True)

        for uid in added_users:
            member = inter.guild.get_member(int(uid))
            if member:
                _set_send_messages(member, True)

        for rid in staff_roles:
            role = inter.guild.get_role(int(rid))
            if role:
                _set_send_messages(role, True)

        try:
            await inter.channel.edit(overwrites=overwrites)
        except Exception as exc:
            await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Falha ao reabrir", description=f"Erro: `{exc}`"), ephemeral=True)
            return

        try:
            if inter.message:
                await inter.message.delete()
        except Exception:
            pass

    meta.update_ticket_meta(inter.channel.id, {"archived": False})
    meta.log_ticket_event(inter.channel.id, "archive", inter.user.id, {"status": "unarchived"})
    await log_audit_event(
        inter=inter,
        action="ticket.desarquivar",
        category="tickets",
        label="Reabrir ticket",
        target={"type": "ticket", "id": inter.channel.id, "name": getattr(inter.channel, "name", "ticket")},
        before={"archived": before_archived},
        after={"archived": False},
    )

    await send_v2(
        inter,
        build_panel(guild=inter.guild, kind="success", title="Reaberto", description=f"{emote('arrow', inter.guild)} Ticket reaberto com sucesso."),
        ephemeral=True,
    )


async def notify(inter: disnake.MessageInteraction) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, category_data = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."), ephemeral=True)
        return

    owner = inter.guild.get_member(int(record.get("user_id"))) if inter.guild else None
    is_staff = helpers.is_staff(inter.user, ticket_data)
    is_owner = _is_owner(record, inter.user.id)

    messages = _extra_messages(ticket_data.get("config", {}))
    placeholders = _base_placeholders(inter=inter, record=record, ticket_data=ticket_data, category_data=category_data, owner_member=owner)

    if is_staff:
        if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["notify"]):
            return
        if not owner:
            await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Erro", description="Não foi possível encontrar o dono do ticket."), ephemeral=True)
            return

        dm_msg = render_template(messages.get("notify_staff_to_user", ""), placeholders) or "Há uma atualização no seu ticket."
        ok_dm = await send_dm_notice_v2(owner, guild=inter.guild, kind="info", title="Atualização no ticket", text=dm_msg, jump_url=inter.channel.jump_url)
        if ok_dm:
            meta.log_ticket_event(inter.channel.id, "notify", inter.user.id, {"direction": "staff_to_user", "notified_user_id": owner.id})
            await send_v2(inter, build_panel(guild=inter.guild, kind="success", title="Notificação enviada", description="O usuário foi notificado por DM."), ephemeral=True)
        else:
            await send_v2(inter, build_panel(guild=inter.guild, kind="warning", title="Não foi possível enviar DM", description="O usuário bloqueou DMs ou não aceita mensagens."), ephemeral=True)
        return

    if is_owner:
        claimed = record.get("claimed_by")
        if not claimed:
            await send_v2(inter, build_panel(guild=inter.guild, kind="warning", title="Sem atendente", description="Nenhum atendente assumiu este ticket ainda."), ephemeral=True)
            return

        staff_member = inter.guild.get_member(int(claimed)) if inter.guild else None
        if not staff_member:
            await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Erro", description="Não foi possível encontrar o atendente."), ephemeral=True)
            return

        dm_msg = render_template(messages.get("notify_user_to_staff", ""), placeholders) or "O usuário solicitou atenção no ticket."
        ok_dm = await send_dm_notice_v2(staff_member, guild=inter.guild, kind="info", title="Solicitação no ticket", text=dm_msg, jump_url=inter.channel.jump_url)
        if ok_dm:
            meta.log_ticket_event(inter.channel.id, "notify", inter.user.id, {"direction": "user_to_staff", "notified_user_id": staff_member.id})
            await send_v2(inter, build_panel(guild=inter.guild, kind="success", title="Notificação enviada", description="A equipe foi notificada por DM."), ephemeral=True)
        else:
            await send_v2(inter, build_panel(guild=inter.guild, kind="warning", title="Não foi possível enviar DM", description="O atendente bloqueou DMs ou não aceita mensagens."), ephemeral=True)
        return

    await _deny_no_panel(inter, "Voce nao tem permissao para notificar.")


async def transcript(inter: disnake.MessageInteraction, *, limit: Optional[int] = None) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."), ephemeral=True)
        return

    is_owner = _is_owner(record, inter.user.id)
    if not is_owner:
        if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["transcript"]):
            return
    await send_v2(
        inter,
        build_panel(
            guild=inter.guild,
            kind="loading",
            title="Gerando transcript",
            description=f"{emote('carregarAnimado', inter.guild)} Aguarde… estou gerando o transcript deste ticket.",
        ),
        ephemeral=True,
    )

    file = await transcripts.generate_transcript(inter.channel, inter.bot, limit=limit)
    if not file:
        await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Falha", description="Não foi possível gerar o transcript."), ephemeral=True)
        return

    messages = _extra_messages(ticket_data.get("config", {}))
    placeholders = SafeFormatter({"channel_name": getattr(inter.channel, "name", "ticket"), **emoji_placeholders(inter.guild)})

    dm_text = render_template(messages.get("transcript_dm", ""), placeholders) or "Transcript do ticket."

    # Tenta enviar por DM (com botão de link)
    try:
        file.fp.seek(0)
    except Exception:
        pass

    sent = False
    if isinstance(inter.user, disnake.User) or isinstance(inter.user, disnake.Member):
        sent = await send_dm_notice_v2(inter.user, guild=inter.guild, kind="success", title="Transcript do ticket", text=dm_text, jump_url=inter.channel.jump_url)
        if sent:
            # Envia arquivo em uma segunda msg v2 (pra garantir UI + anexo)
            try:
                file.fp.seek(0)
            except Exception:
                pass
            try:
                await inter.user.send(
                    components=build_panel(
                        guild=inter.guild,
                        kind="info",
                        title="Arquivo do transcript",
                        description=f"{emote('attach', inter.guild)} O arquivo está anexado nesta mensagem.",
                    ),
                    file=file,
                    flags=V2_FLAGS,
                )
            except Exception:
                sent = False

    if sent:
        meta.log_ticket_event(inter.channel.id, "transcript", inter.user.id, {})
        await send_v2(inter, build_panel(guild=inter.guild, kind="success", title="Enviado", description="Enviei o transcript no seu privado (DM)."), ephemeral=True)
        return

    # Fallback: envia no próprio ephemeral
    try:
        file.fp.seek(0)
    except Exception:
        pass

    if inter.response.is_done():
        await inter.followup.send(
            components=build_panel(
                guild=inter.guild,
                kind="warning",
                title="Não consegui enviar por DM",
                description=f"{emote('attach', inter.guild)} Aqui está o transcript anexado (fallback).",
            ),
            file=file,
            ephemeral=True,
            flags=V2_FLAGS,
        )
    else:
        await inter.response.send_message(
            components=build_panel(
                guild=inter.guild,
                kind="warning",
                title="Não consegui enviar por DM",
                description=f"{emote('attach', inter.guild)} Aqui está o transcript anexado (fallback).",
            ),
            file=file,
            ephemeral=True,
            flags=V2_FLAGS,
        )


class NotesModal(ui.Modal):
    def __init__(self) -> None:
        components = [
            ui.TextInput(
                label="Nota interna",
                custom_id="note",
                style=disnake.TextInputStyle.paragraph,
                max_length=1500,
                required=True,
                placeholder="Escreva uma nota visível apenas para a equipe…",
            )
        ]
        super().__init__(title="Adicionar nota interna", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        note = (inter.text_values.get("note") or "").strip()
        if not note:
            await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Nota vazia", description="Escreva uma nota antes de enviar."), ephemeral=True)
            return

        entry = meta.get_ticket_meta(inter.channel.id) or {}
        notes = entry.get("notes", [])
        notes.append({"author_id": inter.user.id, "timestamp": int(time.time()), "content": note})
        meta.update_ticket_meta(inter.channel.id, {"notes": notes})
        meta.log_ticket_event(inter.channel.id, "note", inter.user.id, {})

        await send_v2(
            inter,
            build_panel(guild=inter.guild, kind="success", title="Nota adicionada", description=f"{emote('mensagem', inter.guild)} Nota interna registrada com sucesso."),
            ephemeral=True,
        )


async def notes(inter: disnake.MessageInteraction) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."), ephemeral=True)
        return

    if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["notes"]):
        return
    await inter.response.send_modal(NotesModal())


class ReviewModal(ui.Modal):
    def __init__(self) -> None:
        components = [
            ui.TextInput(
                label="Nota (1 a 5)",
                custom_id="rating",
                style=disnake.TextInputStyle.short,
                max_length=1,
                required=True,
                placeholder="1-5",
            ),
            ui.TextInput(
                label="Comentário (opcional)",
                custom_id="comment",
                style=disnake.TextInputStyle.paragraph,
                required=False,
                max_length=1000,
                placeholder="Conte o que achou do atendimento (opcional)…",
            ),
        ]
        super().__init__(title="Avaliar atendimento", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        rating_raw = (inter.text_values.get("rating") or "").strip()
        try:
            rating = int(rating_raw)
        except Exception:
            rating = 0

        if rating < 1 or rating > 5:
            await send_v2(
                inter,
                build_panel(guild=inter.guild, kind="error", title="Nota inválida", description="Use um número de **1** a **5**."),
                ephemeral=True,
            )
            return

        comment = (inter.text_values.get("comment") or "").strip()
        entry = meta.get_ticket_meta(inter.channel.id) or {}
        reviews = entry.get("reviews", [])
        reviews.append({"author_id": inter.user.id, "timestamp": int(time.time()), "rating": rating, "comment": comment})
        meta.update_ticket_meta(inter.channel.id, {"reviews": reviews})
        meta.log_ticket_event(inter.channel.id, "review", inter.user.id, {"rating": rating})

        await send_v2(
            inter,
            build_panel(
                guild=inter.guild,
                kind="success",
                title="Obrigado!",
                description=f"{emote('positivo', inter.guild)} Sua avaliação foi registrada: **{rating}/5**.",
            ),
            ephemeral=True,
        )


async def review(inter: disnake.MessageInteraction) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."), ephemeral=True)
        return

    if not _is_owner(record, inter.user.id):
        await send_v2(
            inter,
            build_panel(guild=inter.guild, kind="error", title="Apenas o dono", description=f"{emote('negativo', inter.guild)} Apenas o dono do ticket pode avaliar."),
            ephemeral=True,
        )
        return

    await inter.response.send_modal(ReviewModal())


class PaymentModal(ui.Modal):
    def __init__(self) -> None:
        components = [
            ui.TextInput(
                label="Valor",
                custom_id="amount",
                style=disnake.TextInputStyle.short,
                max_length=20,
                required=True,
                placeholder="Ex.: 49,90",
            ),
            ui.TextInput(
                label="Descrição (opcional)",
                custom_id="desc",
                style=disnake.TextInputStyle.paragraph,
                max_length=400,
                required=False,
                placeholder="Ex.: Assinatura mensal / Setup / Suporte…",
            ),
            ui.TextInput(
                label="Link (opcional)",
                custom_id="link",
                style=disnake.TextInputStyle.short,
                max_length=200,
                required=False,
                placeholder="https://…",
            ),
        ]
        super().__init__(title="Gerar pagamento", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        amount = (inter.text_values.get("amount") or "").strip()
        desc = (inter.text_values.get("desc") or "").strip()
        link = (inter.text_values.get("link") or "").strip()

        parts = [
            f"{emote('dollar', inter.guild)} **Pagamento solicitado**",
            f"{emote('recibo', inter.guild)} **Valor:** `{amount}`",
        ]
        if desc:
            parts.append(f"{emote('mensagem', inter.guild)} **Descrição:** {desc}")

        actions: Optional[List[ui.ActionRow]] = None
        if link.startswith("http"):
            actions = [
                ui.ActionRow(
                    ui.Button(
                        label="Abrir link",
                        style=disnake.ButtonStyle.link,
                        url=link,
                        emoji=emote_button("arrow", inter.guild) or emote_button("visible", inter.guild),
                    )
                )
            ]

        await send_channel_notice_v2(
            inter.channel,
            guild=inter.guild,
            kind="info",
            title="Pagamento",
            text="\n".join(parts),
            actions=actions,
        )

        meta.log_ticket_event(inter.channel.id, "payment", inter.user.id, {"amount": amount})
        await send_v2(inter, build_panel(guild=inter.guild, kind="success", title="Enviado", description="O pagamento foi enviado no ticket."), ephemeral=True)


async def generate_pay(inter: disnake.MessageInteraction) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."), ephemeral=True)
        return

    if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["payment"]):
        return
    await inter.response.send_modal(PaymentModal())


async def create_call_manager(inter: disnake.MessageInteraction) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."), ephemeral=True)
        return

    if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["call_manage"]):
        return
    await send_v2(inter, _build_call_manager_components(inter, record, ticket_data), ephemeral=True)


def _build_call_manager_components(inter: disnake.MessageInteraction, record: Dict[str, Any], ticket_data: Dict[str, Any]) -> List[ui.UIComponent]:
    entry = meta.get_ticket_meta(inter.channel.id) or {}
    call_id = entry.get("call_channel_id")
    call_channel = inter.guild.get_channel(int(call_id)) if call_id and inter.guild else None
    status = call_channel.mention if call_channel else "`Não criada`"

    create_btn = ui.Button(
        label="Criar call",
        style=disnake.ButtonStyle.success,
        emoji=emote_button("mais2", inter.guild) or emote_button("canal", inter.guild),
        custom_id=cid("call_create"),
    )
    delete_btn = ui.Button(
        label="Apagar call",
        style=disnake.ButtonStyle.danger,
        emoji=emote_button("apagar", inter.guild),
        custom_id=cid("call_delete"),
    )
    refresh_btn = ui.Button(
        label="Atualizar",
        style=disnake.ButtonStyle.secondary,
        emoji=emote_button("reload", inter.guild),
        custom_id=cid("call_refresh"),
    )
    cancel_btn = ui.Button(
        label="Fechar",
        style=disnake.ButtonStyle.secondary,
        emoji=emote_button("voltar", inter.guild) or emote_button("negativo", inter.guild),
        custom_id=cid("cancel"),
    )

    sections = [
        ui.Section(
            f"{emote('canal', inter.guild)} **Gerenciador de call**",
            f"**Call atual:** {status}",
            "Use os botões abaixo para criar, remover ou atualizar.",
            accessory=refresh_btn,
        )
    ]

    return build_panel(
        guild=inter.guild,
        kind="info",
        title="Call do ticket",
        sections=sections,
        actions=[ui.ActionRow(create_btn, delete_btn, cancel_btn)],
    )


async def _create_call(inter: disnake.MessageInteraction, record: Dict[str, Any], ticket_data: Dict[str, Any]) -> Optional[disnake.VoiceChannel]:
    entry = meta.get_ticket_meta(inter.channel.id) or {}
    if entry.get("call_channel_id"):
        return None

    if not inter.guild:
        return None

    category = None
    if isinstance(inter.channel, disnake.Thread) and inter.channel.parent:
        category = inter.channel.parent.category
    elif isinstance(inter.channel, disnake.TextChannel):
        category = inter.channel.category

    bot_member = inter.guild.me or (inter.guild.get_member(inter.bot.user.id) if inter.bot.user else None)

    overwrites: Dict[Union[disnake.Role, disnake.Member], disnake.PermissionOverwrite] = {
        inter.guild.default_role: disnake.PermissionOverwrite(view_channel=False, connect=False),
    }
    if bot_member:
        overwrites[bot_member] = disnake.PermissionOverwrite(view_channel=True, connect=True, manage_channels=True, manage_permissions=True)

    owner = inter.guild.get_member(int(record.get("user_id")))
    if owner:
        overwrites[owner] = disnake.PermissionOverwrite(view_channel=True, connect=True, speak=True)

    for uid in entry.get("added_users", []) or []:
        member = inter.guild.get_member(int(uid))
        if member:
            overwrites[member] = disnake.PermissionOverwrite(view_channel=True, connect=True, speak=True)

    perm_cfg = (ticket_data.get("config") or {}).get("permissoes", {})
    staff_roles = perm_cfg.get("staff_roles", []) if isinstance(perm_cfg.get("staff_roles"), list) else []
    for rid in staff_roles:
        role = inter.guild.get_role(int(rid))
        if role:
            overwrites[role] = disnake.PermissionOverwrite(view_channel=True, connect=True, speak=True)

    base_name = f"call-{owner.display_name if owner else 'ticket'}"
    name = helpers.sanitize_channel_name(base_name, for_thread=False)

    new_channel = await inter.guild.create_voice_channel(name=name, category=category, overwrites=overwrites)

    invite_url = new_channel.jump_url
    try:
        invite = await new_channel.create_invite(max_age=0, max_uses=0, unique=True)
        invite_url = invite.url
    except Exception:
        pass

    meta.update_ticket_meta(inter.channel.id, {"call_channel_id": new_channel.id})
    meta.log_ticket_event(inter.channel.id, "call_create", inter.user.id, {"call_channel_id": new_channel.id})

    messages = _extra_messages(ticket_data.get("config", {}))
    placeholders = SafeFormatter(
        {
            "autor_mention": inter.user.mention,
            "autor_name": inter.user.display_name,
            "user_mention": owner.mention if owner else "",
            "user_name": owner.display_name if owner else "",
            "channel_name": getattr(inter.channel, "name", "ticket"),
            "guild_name": inter.guild.name,
            "invite_url": invite_url,
            **emoji_placeholders(inter.guild),
        }
    )

    channel_msg = render_template(messages.get("call_created_message", ""), placeholders)
    if channel_msg:
        await send_channel_notice_v2(inter.channel, guild=inter.guild, kind="info", title="Call criada", text=channel_msg)

    if owner:
        dm_msg = render_template(messages.get("call_created_dm", ""), placeholders)
        if dm_msg:
            await send_dm_notice_v2(owner, guild=inter.guild, kind="info", title="Call do seu ticket", text=dm_msg, jump_url=invite_url)

    return new_channel


async def _delete_call(inter: disnake.MessageInteraction) -> None:
    entry = meta.get_ticket_meta(inter.channel.id) or {}
    call_id = entry.get("call_channel_id")
    if not call_id:
        return

    if not inter.guild:
        return

    channel = inter.guild.get_channel(int(call_id))
    if channel:
        try:
            await channel.delete(reason="Call do ticket encerrada")
        except Exception:
            pass

    meta.update_ticket_meta(inter.channel.id, {"call_channel_id": None})
    meta.log_ticket_event(inter.channel.id, "call_delete", inter.user.id, {"call_channel_id": call_id})


async def request_call(inter: disnake.MessageInteraction) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, category_data = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."), ephemeral=True)
        return

    if not _is_owner(record, inter.user.id):
        await _deny_no_panel(inter, "Apenas o dono do ticket pode solicitar call.")
        return

    entry = meta.get_ticket_meta(inter.channel.id) or {}
    if entry.get("call_requested"):
        await send_v2(inter, build_panel(guild=inter.guild, kind="warning", title="Já solicitado", description="Uma call já foi solicitada para este ticket."), ephemeral=True)
        return

    meta.update_ticket_meta(inter.channel.id, {"call_requested": True})
    meta.log_ticket_event(inter.channel.id, "call_request", inter.user.id, {})

    messages = _extra_messages(ticket_data.get("config", {}))
    placeholders = _base_placeholders(
        inter=inter,
        record=record,
        ticket_data=ticket_data,
        category_data=category_data,
        owner_member=inter.user if isinstance(inter.user, disnake.Member) else None,
    )

    msg = render_template(messages.get("call_request_message", ""), placeholders) or "Call solicitada."

    approve_btn = ui.Button(
        label="Criar call",
        style=disnake.ButtonStyle.success,
        emoji=emote_button("mais2", inter.guild) or emote_button("canal", inter.guild),
        custom_id=cid("call_approve"),
    )

    await send_channel_notice_v2(
        inter.channel,
        guild=inter.guild,
        kind="warning",
        title="Solicitação de call",
        text=msg,
        actions=[ui.ActionRow(approve_btn)],
    )

    await send_v2(inter, build_panel(guild=inter.guild, kind="success", title="Solicitação enviada", description="Sua solicitação de call foi enviada para a equipe."), ephemeral=True)


async def approve_call_request(inter: disnake.MessageInteraction) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."), ephemeral=True)
        return

    if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["call_approve"]):
        return
    await send_v2(inter, build_panel(guild=inter.guild, kind="loading", title="Criando call", description=f"{emote('carregarAnimado', inter.guild)} Aguarde…"), ephemeral=True)

    try:
        await _create_call(inter, record, ticket_data)
    except Exception as exc:
        await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Falha ao criar call", description=f"Erro: `{exc}`"), ephemeral=True)
        return

    # Marca como atendida
    meta.update_ticket_meta(inter.channel.id, {"call_requested": False})

    # Remove a mensagem de solicitação (se possível)
    try:
        if inter.message:
            await inter.message.delete()
    except Exception:
        pass

    await send_v2(inter, build_panel(guild=inter.guild, kind="success", title="Call criada", description="A call foi criada com sucesso."), ephemeral=True)


# =============================================================================
# Handlers (components sem View) — roteamento por custom_id
# =============================================================================


async def _resolve_selected_member(inter: disnake.MessageInteraction) -> Optional[disnake.Member]:
    if not inter.guild:
        return None
    if not getattr(inter, "values", None):
        return None
    try:
        user_id = int(inter.values[0])
    except Exception:
        return None
    member = inter.guild.get_member(user_id)
    if member:
        return member
    try:
        return await inter.guild.fetch_member(user_id)
    except Exception:
        return None


async def _handle_add_user_select(inter: disnake.MessageInteraction, allow_owner: bool) -> None:
    if not await _require_ticket_access(inter):
        return
    await defer_update(inter)

    _, record, ticket_data, category_data = await _ticket_context(inter)
    if not record or not ticket_data:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."))
        return

    member = await _resolve_selected_member(inter)
    if not member:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Usuário inválido", description="Não foi possível identificar o usuário selecionado."))
        return

    is_owner = _is_owner(record, inter.user.id)
    if not (allow_owner and is_owner):
        if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["add_user"]):
            return
    # Adiciona ao ticket (thread ou canal)
    if isinstance(inter.channel, disnake.Thread):
        try:
            await inter.channel.add_user(member)
            await _ensure_thread_send_permission(inter.channel, member)
        except Exception:
            await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Falha", description="Não consegui adicionar o usuário ao tópico."))
            return
    else:
        perms = inter.channel.permissions_for(member)
        if perms.view_channel and perms.send_messages:
            await edit_source_message_v2(
                inter,
                build_panel(guild=inter.guild, kind="warning", title="Nada a fazer", description="Este usuário já tem acesso a este ticket."),
            )
            return
        try:
            await inter.channel.set_permissions(member, overwrite=_ticket_member_allow_overwrite())
        except Exception:
            await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Falha", description="Não consegui adicionar o usuário ao canal."))
            return

    entry = meta.get_ticket_meta(inter.channel.id) or {}
    added = set(entry.get("added_users", []) or [])
    before_users = list(added)
    added.add(member.id)
    meta.update_ticket_meta(inter.channel.id, {"added_users": list(added)})

    messages = _extra_messages(ticket_data.get("config", {}))
    placeholders = SafeFormatter(
        {
            "alvo_mention": member.mention,
            "alvo_name": member.display_name,
            "autor_mention": inter.user.mention,
            "autor_name": inter.user.display_name,
            "channel_name": getattr(inter.channel, "name", "ticket"),
            "guild_name": inter.guild.name if inter.guild else "",
            **emoji_placeholders(inter.guild),
        }
    )

    channel_msg = render_template(messages.get("add_user_message", ""), placeholders)
    if channel_msg:
        await send_channel_notice_v2(inter.channel, guild=inter.guild, kind="success", title="Acesso atualizado", text=channel_msg)

    dm_msg = render_template(messages.get("add_user_dm", ""), placeholders)
    if dm_msg:
        await send_dm_notice_v2(member, guild=inter.guild, kind="info", title="Você foi adicionado", text=dm_msg, jump_url=inter.channel.jump_url)

    meta.log_ticket_event(inter.channel.id, "add_user", inter.user.id, {"added_user_id": member.id})
    await log_audit_event(
        inter=inter,
        action="ticket.adicionar_usuario",
        category="tickets",
        label="Adicionar usuario",
        target={"type": "ticket", "id": inter.channel.id, "name": getattr(inter.channel, "name", "ticket")},
        before={"added_users": before_users},
        after={"added_users": list(added)},
        extra={"added_user_id": member.id},
    )

    await edit_source_message_v2(
        inter,
        build_panel(
            guild=inter.guild,
            kind="success",
            title="Usuário adicionado",
            description=f"{emote('positivo', inter.guild)} {member.mention} agora tem acesso ao ticket.",
        ),
    )


async def _handle_remove_user_select(inter: disnake.MessageInteraction, allow_owner: bool) -> None:
    if not await _require_ticket_access(inter):
        return
    await defer_update(inter)

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."))
        return

    member = await _resolve_selected_member(inter)
    if not member:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Usuário inválido", description="Não foi possível identificar o usuário selecionado."))
        return

    if member.id == inter.user.id:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="warning", title="Ação inválida", description="Você não pode remover a si mesmo."))
        return

    # Nunca remove o dono do ticket
    owner_id = int(record.get("user_id"))
    if member.id == owner_id:
        await edit_source_message_v2(
            inter,
            build_panel(guild=inter.guild, kind="error", title="Ação bloqueada", description="Não é possível remover o dono do ticket."),
        )
        return

    is_owner = _is_owner(record, inter.user.id)
    is_staff = helpers.is_staff(inter.user, ticket_data)

    if not (allow_owner and is_owner):
        if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["remove_user"]):
            return
    # Dono (sem staff) não remove equipe
    if (not is_staff) and is_owner:
        staff_roles = (ticket_data.get("config") or {}).get("permissoes", {}).get("staff_roles", [])
        if staff_roles and any(role.id in staff_roles for role in getattr(member, "roles", [])):
            await edit_source_message_v2(
                inter,
                build_panel(guild=inter.guild, kind="error", title="Ação bloqueada", description="Você não pode remover membros da equipe."),
            )
            return

    # Remove no ticket (thread ou canal)
    if isinstance(inter.channel, disnake.Thread):
        try:
            await inter.channel.remove_user(member)
        except Exception:
            await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Falha", description="Não consegui remover o usuário do tópico."))
            return
    else:
        try:
            await inter.channel.set_permissions(member, overwrite=_ticket_member_deny_overwrite())
        except Exception:
            await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Falha", description="Não consegui remover o usuário do canal."))
            return

    entry = meta.get_ticket_meta(inter.channel.id) or {}
    added = set(entry.get("added_users", []) or [])
    before_users = list(added)
    added.discard(member.id)
    meta.update_ticket_meta(inter.channel.id, {"added_users": list(added)})

    messages = _extra_messages(ticket_data.get("config", {}))
    placeholders = SafeFormatter(
        {
            "alvo_mention": member.mention,
            "alvo_name": member.display_name,
            "autor_mention": inter.user.mention,
            "autor_name": inter.user.display_name,
            "channel_name": getattr(inter.channel, "name", "ticket"),
            "guild_name": inter.guild.name if inter.guild else "",
            **emoji_placeholders(inter.guild),
        }
    )

    channel_msg = render_template(messages.get("remove_user_message", ""), placeholders)
    if channel_msg:
        await send_channel_notice_v2(inter.channel, guild=inter.guild, kind="warning", title="Acesso atualizado", text=channel_msg)

    dm_msg = render_template(messages.get("remove_user_dm", ""), placeholders)
    if dm_msg:
        await send_dm_notice_v2(member, guild=inter.guild, kind="warning", title="Você foi removido", text=dm_msg, jump_url=inter.channel.jump_url)

    meta.log_ticket_event(inter.channel.id, "remove_user", inter.user.id, {"removed_user_id": member.id})
    await log_audit_event(
        inter=inter,
        action="ticket.remover_usuario",
        category="tickets",
        label="Remover usuario",
        target={"type": "ticket", "id": inter.channel.id, "name": getattr(inter.channel, "name", "ticket")},
        before={"added_users": before_users},
        after={"added_users": list(added)},
        extra={"removed_user_id": member.id},
    )

    await edit_source_message_v2(
        inter,
        build_panel(
            guild=inter.guild,
            kind="success",
            title="Usuário removido",
            description=f"{emote('apagar', inter.guild)} {member.mention} foi removido do ticket.",
        ),
    )


async def _handle_transfer_select(inter: disnake.MessageInteraction, allow_owner: bool) -> None:
    if not await _require_ticket_access(inter):
        return
    await defer_update(inter)

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."))
        return

    new_owner = await _resolve_selected_member(inter)
    if not new_owner:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Usuário inválido", description="Não foi possível identificar o usuário selecionado."))
        return

    if new_owner.bot:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ação inválida", description="Não é possível transferir um ticket para um bot."))
        return

    old_owner_id = int(record.get("user_id"))
    if new_owner.id == old_owner_id:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="warning", title="Nada a fazer", description="O ticket já pertence a este usuário."))
        return

    is_owner = _is_owner(record, inter.user.id)
    if not (allow_owner and is_owner):
        if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["transfer"]):
            return
    # Garante acesso do novo dono antes de confirmar
    try:
        if isinstance(inter.channel, disnake.Thread):
            if new_owner not in getattr(inter.channel, "members", []):
                await inter.channel.add_user(new_owner)
            await _ensure_thread_send_permission(inter.channel, new_owner)
        else:
            perms = inter.channel.permissions_for(new_owner)
            if not (perms.view_channel and perms.send_messages):
                await inter.channel.set_permissions(new_owner, overwrite=_ticket_member_allow_overwrite())
    except Exception:
        await edit_source_message_v2(
            inter,
            build_panel(guild=inter.guild, kind="error", title="Falha", description="Não consegui garantir acesso do novo dono ao ticket."),
        )
        return

    btn_remove = ui.Button(
        label="Transferir e remover antigo",
        style=disnake.ButtonStyle.danger,
        emoji=emote_button("apagar", inter.guild),
        custom_id=cid("transfer_confirm", 1, new_owner.id, 1 if allow_owner else 0),
    )
    btn_only = ui.Button(
        label="Apenas transferir",
        style=disnake.ButtonStyle.success,
        emoji=emote_button("arrow", inter.guild),
        custom_id=cid("transfer_confirm", 0, new_owner.id, 1 if allow_owner else 0),
    )
    btn_cancel = ui.Button(
        label="Cancelar",
        style=disnake.ButtonStyle.secondary,
        emoji=emote_button("negativo", inter.guild) or emote_button("voltar", inter.guild),
        custom_id=cid("cancel"),
    )

    sections = [
        ui.Section(
            f"{emote('arrow', inter.guild)} **Confirmar transferência**",
            f"Novo dono: {new_owner.mention}",
            "Escolha uma das opções abaixo.",
            accessory=btn_cancel,
        )
    ]

    await edit_source_message_v2(
        inter,
        build_panel(
            guild=inter.guild,
            kind="warning",
            title="Transferência do ticket",
            sections=sections,
            actions=[ui.ActionRow(btn_only, btn_remove)],
        ),
    )


async def _execute_transfer(
    inter: disnake.MessageInteraction,
    *,
    new_owner_id: int,
    remove_old: bool,
    allow_owner: bool,
) -> None:
    if not await _require_ticket_access(inter):
        return

    await defer_update(inter)

    open_id, record, ticket_data, category_data = await _ticket_context(inter)
    if not record or not ticket_data:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."))
        return

    if not inter.guild:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Erro", description="Este comando só funciona em servidor."))
        return

    new_owner = inter.guild.get_member(int(new_owner_id))
    if not new_owner:
        try:
            new_owner = await inter.guild.fetch_member(int(new_owner_id))
        except Exception:
            new_owner = None

    if not new_owner:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Usuário não encontrado", description="Não consegui encontrar o novo dono no servidor."))
        return

    is_owner = _is_owner(record, inter.user.id)
    if not (allow_owner and is_owner):
        if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["transfer"]):
            return
    old_owner_id = int(record.get("user_id"))
    old_owner = inter.guild.get_member(old_owner_id)

    # Atualiza registro do ticket (DB)
    await helpers.update_open_record(inter.bot, inter.channel.id, {"user_id": new_owner.id})

    # Remove antigo dono se solicitado
    if remove_old and old_owner:
        try:
            if isinstance(inter.channel, disnake.Thread):
                await inter.channel.remove_user(old_owner)
            else:
                await inter.channel.set_permissions(old_owner, overwrite=_ticket_member_deny_overwrite())
        except Exception:
            pass

    # Notifica antigo dono por DM (se possível)
    if old_owner and inter.user.id != old_owner.id:
        text = f"{emote('arrow', inter.guild)} O atendente **{inter.user.display_name}** transferiu seu ticket para **{new_owner.display_name}**."
        if remove_old:
            text += f"\n{emote('apagar', inter.guild)} Você foi removido do ticket."
        await send_dm_notice_v2(old_owner, guild=inter.guild, kind="info", title="Ticket transferido", text=text, jump_url=inter.channel.jump_url)

    # Notifica novo dono por DM
    await send_dm_notice_v2(
        new_owner,
        guild=inter.guild,
        kind="success",
        title="Você recebeu um ticket",
        text=f"{emote('ticket', inter.guild)} Você agora é o dono do ticket **{getattr(inter.channel, 'name', 'ticket')}**.",
        jump_url=inter.channel.jump_url,
    )

    # Mensagem no canal (template)
    messages = _extra_messages(ticket_data.get("config", {}))
    placeholders = SafeFormatter(
        {
            "autor_mention": inter.user.mention,
            "autor_name": inter.user.display_name,
            "old_owner_mention": old_owner.mention if old_owner else f"<@{old_owner_id}>",
            "old_owner_name": old_owner.display_name if old_owner else str(old_owner_id),
            "new_owner_mention": new_owner.mention,
            "new_owner_name": new_owner.display_name,
            "channel_name": getattr(inter.channel, "name", "ticket"),
            "guild_name": inter.guild.name,
            **emoji_placeholders(inter.guild),
        }
    )
    channel_msg = render_template(messages.get("transfer_message", ""), placeholders)
    if channel_msg:
        await send_channel_notice_v2(inter.channel, guild=inter.guild, kind="info", title="Transferência", text=channel_msg)

    # Atualiza meta e histórico
    meta.update_ticket_meta(inter.channel.id, {"user_id": new_owner.id})
    meta.log_ticket_event(
        inter.channel.id,
        "transfer",
        inter.user.id,
        {"old_owner_id": old_owner_id, "new_owner_id": new_owner.id, "removed_old_owner": remove_old},
    )
    await log_audit_event(
        inter=inter,
        action="ticket.transferir",
        category="tickets",
        label="Transferir ticket",
        target={"type": "ticket", "id": inter.channel.id, "name": getattr(inter.channel, "name", "ticket")},
        before={"owner_id": old_owner_id},
        after={"owner_id": new_owner.id},
        extra={"removed_old_owner": remove_old},
    )

    # Atualiza painel do sistema (se existir)
    system = helpers.get_ticket_system(inter.bot)
    if system:
        try:
            open_id_to_refresh = open_id or system._channel_to_open.get(inter.channel.id)
            if open_id_to_refresh:
                await system._refresh_ticket_panel_message(open_id=open_id_to_refresh)
        except Exception:
            pass

    await edit_source_message_v2(
        inter,
        build_panel(
            guild=inter.guild,
            kind="success",
            title="Transferido",
            description=f"{emote('positivo', inter.guild)} Ticket transferido para {new_owner.mention}.",
        ),
    )


async def _handle_priority_select(inter: disnake.MessageInteraction) -> None:
    if not await _require_ticket_access(inter):
        return
    await defer_update(inter)

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."))
        return

    if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["priority"]):
        return
    value = (inter.values[0] if getattr(inter, "values", None) else "").lower()
    if value not in PRIORITY_PREFIX:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Valor inválido", description="Prioridade inválida selecionada."))
        return

    entry = meta.get_ticket_meta(inter.channel.id) or {}
    before_priority = entry.get("priority")
    prefix = PRIORITY_PREFIX[value]
    base = re.sub(r"^(p[1-3]-|res-)", "", getattr(inter.channel, "name", ""), flags=re.IGNORECASE)
    for_thread = isinstance(inter.channel, disnake.Thread)
    new_name = helpers.sanitize_channel_name(f"{prefix}-{base}", for_thread=for_thread)

    try:
        await inter.channel.edit(name=new_name)
    except Exception:
        pass

    meta.update_ticket_meta(inter.channel.id, {"priority": value})
    meta.log_ticket_event(inter.channel.id, "set_priority", inter.user.id, {"priority": value})
    await log_audit_event(
        inter=inter,
        action="ticket.prioridade",
        category="tickets",
        label="Definir prioridade",
        target={"type": "ticket", "id": inter.channel.id, "name": getattr(inter.channel, "name", "ticket")},
        before={"priority": before_priority},
        after={"priority": value},
    )

    await edit_source_message_v2(
        inter,
        build_panel(
            guild=inter.guild,
            kind="success",
            title="Prioridade atualizada",
            description=f"{emote('config2', inter.guild)} Prioridade definida como **{PRIORITY_LABEL.get(value, value)}**.",
        ),
    )


async def _handle_history_select(inter: disnake.MessageInteraction) -> None:
    if not await _require_ticket_access(inter):
        return
    await defer_update(inter)

    if not inter.guild:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Erro", description="Este comando só funciona em servidor."))
        return

    member = await _resolve_selected_member(inter)
    if not member:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Usuário não encontrado", description="Não consegui encontrar o usuário selecionado."))
        return

    # Permissão: apenas equipe
    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."))
        return

    if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["history"]):
        return
    entries = meta.list_user_tickets(member.id) or []
    total = len(entries)
    closed = len([e for e in entries if e.get("status") == "closed"])
    resolved = len([e for e in entries if e.get("resolved")])
    calls = len([e for e in entries if e.get("call_requested")])

    priorities = {"high": 0, "medium": 0, "normal": 0}
    for entry in entries:
        pr = entry.get("priority")
        if pr in priorities:
            priorities[pr] += 1

    last_ticket = max(entries, key=lambda e: e.get("created_at", 0), default=None)
    last_label = "`N/A`"
    if last_ticket:
        chan = inter.bot.get_channel(int(last_ticket.get("channel_id") or 0))
        last_label = f"`{chan.name}`" if chan else f"`{last_ticket.get('channel_id')}`"

    # Últimos eventos (top 5)
    all_events: List[Dict[str, Any]] = []
    for e in entries:
        all_events.extend(e.get("history", []) or [])
    all_events.sort(key=lambda x: x.get("timestamp", 0), reverse=True)

    history_lines: List[str] = []
    for event in all_events[:5]:
        etype = event.get("type")
        author = event.get("author_id")
        ts = event.get("timestamp")
        details = event.get("details", {}) or {}

        base = f"<@{author}> <t:{int(ts)}:R> "
        if etype == "create":
            base += "criou o ticket."
        elif etype == "close":
            base += "fechou o ticket."
            reason = details.get("reason")
            if reason:
                base += f" Motivo: {reason}"
        elif etype == "add_user":
            base += f"adicionou <@{details.get('added_user_id')}>."
        elif etype == "remove_user":
            base += f"removeu <@{details.get('removed_user_id')}>."
        elif etype == "assume":
            base += "assumiu o ticket."
        elif etype == "rename":
            base += f"renomeou para `{details.get('new_name')}`."
        elif etype == "set_priority":
            base += f"definiu prioridade `{details.get('priority')}`."
        elif etype == "notify":
            base += "enviou notificação."
        elif etype == "transfer":
            base += f"transferiu para <@{details.get('new_owner_id')}>."
        elif etype == "resolved":
            base += "marcou como resolvido."
        else:
            base += f"executou `{etype}`."

        history_lines.append(f"{emote('arrow', inter.guild)} {base}")

    info_lines = [
        md_kv(emote("user", inter.guild), "Usuário", member.mention),
        md_kv(emote("ticket", inter.guild), "Total de tickets", f"`{total}`"),
        md_kv(emote("apagar", inter.guild), "Fechados", f"`{closed}`"),
        md_kv(emote("atualizado", inter.guild), "Resolvidos", f"`{resolved}`"),
        md_kv(emote("canal", inter.guild), "Calls solicitadas", f"`{calls}`"),
        md_kv(emote("config2", inter.guild), "Prioridades (A/M/N)", f"`{priorities['high']}/{priorities['medium']}/{priorities['normal']}`"),
        md_kv(emote("clock", inter.guild), "Último ticket", last_label),
    ]

    await edit_source_message_v2(
        inter,
        build_panel(
            guild=inter.guild,
            kind="info",
            title="Histórico de tickets",
            lines=info_lines,
            description="Resumo e últimos eventos registrados:",
            sections=[ui.Section("\n".join(history_lines))] if history_lines else None,
        ),
    )


async def show_history(inter: disnake.MessageInteraction) -> None:
    if not await _require_ticket_access(inter):
        return

    _, record, ticket_data, _ = await _ticket_context(inter)
    if not record or not ticket_data:
        await send_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket não encontrado", description="Não foi possível localizar este ticket."), ephemeral=True)
        return

    if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["history"]):
        return
    cancel_btn = ui.Button(
        label="Cancelar",
        style=disnake.ButtonStyle.secondary,
        emoji=emote_button("voltar", inter.guild) or emote_button("negativo", inter.guild),
        custom_id=cid("cancel"),
    )
    select = ui.UserSelect(placeholder="Selecione um usuário…", min_values=1, max_values=1, custom_id=cid("history"))

    await send_v2(
        inter,
        build_panel(
            guild=inter.guild,
            kind="info",
            title="Consultar histórico",
            sections=[ui.Section("Selecione um usuário para ver o histórico de tickets.", accessory=cancel_btn)],
            actions=[ui.ActionRow(select)],
        ),
        ephemeral=True,
    )


# =============================================================================
# Cog — necessário para capturar botões/selects enviados via components (sem View)
# =============================================================================


class TicketComponentsV2(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def _handle_action(self, inter: disnake.MessageInteraction, action: str, args: List[str]) -> None:
        if getattr(inter, "_tktv2_handled", False):
            return
        if action not in {
            "cancel",
            "unarchive",
            "call_create",
            "call_delete",
            "call_refresh",
            "call_approve",
            "transfer_confirm",
            "add_user",
            "remove_user",
            "transfer_select",
            "priority",
            "history",
        }:
            return

        setattr(inter, "_tktv2_handled", True)

        if action == "cancel":
            await edit_source_message_v2(
                inter,
                build_panel(
                    guild=inter.guild,
                    kind="info",
                    title="Operacao cancelada",
                    description=f"{emote('voltar', inter.guild)} Tudo bem - voce pode fechar esta mensagem.",
                ),
            )
            return

        if action == "unarchive":
            await unarchive_ticket(inter)
            return

        if action == "call_create":
            if not await _require_ticket_access(inter):
                return
            await defer_update(inter)
            _, record, ticket_data, _ = await _ticket_context(inter)
            if not record or not ticket_data:
                await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket nAœo encontrado", description="NAœo foi possA-vel localizar este ticket."))
                return
            if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["call_manage"]):
                return
            try:
                await _create_call(inter, record, ticket_data)
            except Exception as exc:
                await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Falha ao criar call", description=f"Erro: `{exc}`"))
                return
            await edit_source_message_v2(inter, _build_call_manager_components(inter, record, ticket_data))
            return

        if action == "call_delete":
            if not await _require_ticket_access(inter):
                return
            await defer_update(inter)
            _, record, ticket_data, _ = await _ticket_context(inter)
            if not record or not ticket_data:
                await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket nAœo encontrado", description="NAœo foi possA-vel localizar este ticket."))
                return
            if not await _ensure_staff_action(inter, ticket_data, ACTION_SCOPES["call_manage"]):
                return
            await _delete_call(inter)
            await edit_source_message_v2(inter, _build_call_manager_components(inter, record, ticket_data))
            return

        if action == "call_refresh":
            if not await _require_ticket_access(inter):
                return
            await defer_update(inter)
            _, record, ticket_data, _ = await _ticket_context(inter)
            if not record or not ticket_data:
                await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Ticket nAœo encontrado", description="NAœo foi possA-vel localizar este ticket."))
                return
            await edit_source_message_v2(inter, _build_call_manager_components(inter, record, ticket_data))
            return

        if action == "call_approve":
            await approve_call_request(inter)
            return

        if action == "transfer_confirm":
            # args: remove_old, new_owner_id, allow_owner
            try:
                remove_old = bool(int(args[0]))
                new_owner_id = int(args[1])
                allow_owner = bool(int(args[2])) if len(args) >= 3 else False
            except Exception:
                await edit_source_message_v2(inter, build_panel(guild=inter.guild, kind="error", title="Erro", description="ParA›metros invA­lidos na confirmaAAœo."))
                return

            await _execute_transfer(inter, new_owner_id=new_owner_id, remove_old=remove_old, allow_owner=allow_owner)
            return

        if action == "add_user":
            allow_owner = bool(int(args[0])) if args else False
            await _handle_add_user_select(inter, allow_owner=allow_owner)
            return

        if action == "remove_user":
            allow_owner = bool(int(args[0])) if args else False
            await _handle_remove_user_select(inter, allow_owner=allow_owner)
            return

        if action == "transfer_select":
            allow_owner = bool(int(args[0])) if args else False
            await _handle_transfer_select(inter, allow_owner=allow_owner)
            return

        if action == "priority":
            await _handle_priority_select(inter)
            return

        if action == "history":
            await _handle_history_select(inter)
            return

    @commands.Cog.listener()
    async def on_message_interaction(self, inter: disnake.MessageInteraction) -> None:
        parsed = parse_cid(get_interaction_custom_id(inter))
        if not parsed:
            return
        action, args = parsed
        setattr(inter, "_tktv2_skip", True)
        await self._handle_action(inter, action, args)

    @commands.Cog.listener()
    async def on_button_click(self, inter: disnake.MessageInteraction) -> None:
        if getattr(inter, "_tktv2_skip", False):
            return
        parsed = parse_cid(get_interaction_custom_id(inter))
        if not parsed:
            return
        action, args = parsed
        await self._handle_action(inter, action, args)

    @commands.Cog.listener()
    async def on_dropdown(self, inter: disnake.MessageInteraction) -> None:
        if getattr(inter, "_tktv2_skip", False):
            return
        parsed = parse_cid(get_interaction_custom_id(inter))
        if not parsed:
            return
        action, args = parsed
        await self._handle_action(inter, action, args)


# =============================================================================
# setup (extensão) — carregue este arquivo como extensão para ativar handlers
# =============================================================================


def setup(bot: commands.Bot) -> None:
    bot.add_cog(TicketComponentsV2(bot))
