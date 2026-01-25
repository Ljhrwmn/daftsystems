import asyncio
import json
import os
import random
import re
import string
import time as time_mod
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple, Union

import disnake
from disnake import ui
from disnake.ext import commands, tasks

from Functions.CarregarEmojis import *  # noqa: F403

from Functions.VerificarPerms import tem_qualquer_permissao, verificar_acesso_sistema, verificar_permissao
from Functions.Auditoria import log_audit_event, audit_write_json, audit_context


_CUSTOM_EMOJI_RE = re.compile(r"^<a?:\w+:\d+>$")

_TICKET_CUSTOM_ID_PREFIXES = (
    "AbrirCategoriaDropdown_",
    "AbrirTicketCategoria_",
    "ApagarCategoria_",
    "ApagarTicketAberto_",
    "ApagarTicket_",
    "CatAllowedRoles_",
    "CatBlockedRoles_",
    "CatMentionRoles_",
    "CategoriaTicket_",
    "CategoriasTicket_",
    "ClearCatAllowed_",
    "ClearCatMentions_",
    "ClearStaffRoles_",
    "ConfigTicket_",
    "ConfigTicketAvancado_",
    "ConfirmarApagarTicket_",
    "CriarCategoria_",
    "ClearCatBlocked_",
    "EditarAutoClose_",
    "EditarCategoria_",
    "EditarConfigGeral_",
    "EditarHorarioTicket_",
    "EditarIAApiTicket_",
    "EditarIATicket_",
    "EditarMensagensExtras_",
    "EditarMensagensExtrasCalls_",
    "EditarMensagensExtrasNotify_",
    "EditarMensagensExtrasUsers_",
    "EditarMsgAbertura_",
    "EditarMsgAutoClose_",
    "EditarMsgFechamentoLogs_",
    "EditarMsgFechamento_",
    "EditarMsgLembrete_",
    "EditarMsgLogs_",
    "EditarMsgPublica_",
    "EditarTicket_",
    "EnviarTicket_",
    "GerenciarCategoriasTicket_",
    "GerenciarTicket_",
    "LembrarUsuario_",
    "LimparCategoriaTicket_",
    "MensagensTicket_",
    "PainelTicketAvancado_",
    "PainelTicketPaineis_",
    "PermStaffRoles_",
    "PermissoesCategoria_",
    "PermissoesTicket_",
    "PreviewTicket_",
    "SalvarFormularioCategoria_",
    "SalvarPaineisTicket_",
    "SelecionarCanalTicket_",
    "SelecionarCategoriaTicket_",
    "SincronizarTicket_",
    "TicketAssumir_",
    "TicketBloqueiosCategoria_",
    "TicketFechar_",
    "TicketFechamento_",
    "TicketFormularioCategoria_",
    "TicketHorario_",
    "TicketIAApi_",
    "TicketIA_",
    "TicketMensagensExtras_",
    "TicketPaineis_",
    "TicketTranscripts_",
    "TicketVerificacao_",
    "TicketLembrar_",
    "ToggleUserClose_",
)
_TICKET_CUSTOM_ID_EXACT = {
    "CriarTicket",
    "GerenciarPainelTicket",
    "GerenciarTicket",
    "RecarregarPainelTickets",
}

def _is_ticket_custom_id(cid: str) -> bool:
    if not cid:
        return False
    if cid in _TICKET_CUSTOM_ID_EXACT:
        return True
    for prefix in _TICKET_CUSTOM_ID_PREFIXES:
        if cid.startswith(prefix):
            return True
    return False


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

def _ticket_scope_for_custom_id(cid: str) -> Optional[str]:
    if not cid:
        return None
    if cid.startswith(("AbrirTicketCategoria_", "AbrirCategoriaDropdown_")):
        return None
    if cid.startswith("TicketAssumir_"):
        return "ticket.action.claim"
    if cid.startswith(("TicketLembrar_", "LembrarUsuario_")):
        return "ticket.action.remind"
    if cid.startswith(("TicketFechar_", "ApagarTicketAberto_")):
        return "ticket.action.close"
    if cid in {"GerenciarPainelTicket", "RecarregarPainelTickets", "GerenciarTicket"}:
        return "ticket.panel"
    if cid == "CriarTicket" or cid.startswith(("GerenciarTicket_", "EditarTicket_", "ApagarTicket_", "ConfirmarApagarTicket_")):
        return "ticket.tickets"
    if cid.startswith(("ConfigTicket_", "EditarConfigGeral_")):
        return "ticket.config"
    if cid.startswith(("ConfigTicketAvancado_", "PainelTicketAvancado_")):
        return "ticket.avancado"
    if cid.startswith(("TicketHorario_", "EditarHorarioTicket_")):
        return "ticket.horario"
    if cid.startswith("TicketVerificacao_"):
        return "ticket.verificacao"
    if cid.startswith("TicketTranscripts_"):
        return "ticket.transcripts"
    if cid.startswith(("TicketIA_", "EditarIATicket_")):
        return "ticket.ai"
    if cid.startswith(("TicketIAApi_", "EditarIAApiTicket_")):
        return "ticket.ai_api"
    if cid.startswith(("TicketPaineis_", "SalvarPaineisTicket_", "PainelTicketPaineis_")):
        return "ticket.paineis"
    if cid.startswith("TicketFechamento_"):
        return "ticket.fechamento"
    if cid.startswith("EditarAutoClose_"):
        return "ticket.auto_close"
    if cid.startswith(("CategoriaTicket_", "SelecionarCategoriaTicket_", "SelecionarCanalTicket_", "LimparCategoriaTicket_")):
        return "ticket.canal"
    if cid.startswith(("MensagensTicket_", "EditarMsgPublica_", "EditarMsgAbertura_", "EditarMsgLogs_", "EditarMsgLembrete_", "EditarMsgFechamento_", "EditarMsgFechamentoLogs_", "EditarMsgAutoClose_")):
        return "ticket.mensagens"
    if cid.startswith(("TicketMensagensExtras_", "EditarMensagensExtras_", "EditarMensagensExtrasUsers_", "EditarMensagensExtrasNotify_", "EditarMensagensExtrasCalls_")):
        return "ticket.mensagens_extras"
    if cid.startswith(("PermissoesTicket_", "PermStaffRoles_", "ToggleUserClose_")):
        return "ticket.permissoes"
    if cid.startswith(("GerenciarCategoriasTicket_", "CategoriasTicket_", "CriarCategoria_", "EditarCategoria_", "ApagarCategoria_")):
        return "ticket.categorias"
    if cid.startswith(("TicketFormularioCategoria_", "SalvarFormularioCategoria_")):
        return "ticket.formulario"
    if cid.startswith(("PermissoesCategoria_", "CatAllowedRoles_", "CatMentionRoles_", "ClearCatAllowed_", "ClearCatMentions_")):
        return "ticket.permissoes"
    if cid.startswith(("TicketBloqueiosCategoria_", "CatBlockedRoles_", "ClearCatBlocked_")):
        return "ticket.bloqueios"
    if cid.startswith(("PreviewTicket_", "EnviarTicket_", "SincronizarTicket_")):
        return "ticket.sync"
    return None


def _is_ticket_public_action(cid: str) -> bool:
    if not cid:
        return False
    return cid.startswith(("AbrirTicketCategoria_", "AbrirCategoriaDropdown_"))


def _avaliar_ticket_scope(user_id: Any, scope: Optional[str]) -> Tuple[bool, str]:
    if not scope:
        return True, ""
    ok, reason = verificar_acesso_sistema(user_id, "ticket")
    if not ok:
        return False, reason
    if verificar_permissao(user_id, scope):
        return True, ""
    return False, "Faltam permissoes."

_TICKET_DB_PATH = "Database/Tickets/ticket.json"
_OPEN_DB_PATH = "Database/Tickets/ticketsAbertos.json"

_OPEN_TICKET_LOCKS: Dict[int, float] = {}
_OPEN_TICKET_LOCK_TTL = 12.0

_COLOR_DEFAULT = disnake.Colour(0x00FFFF)
_COLOR_SUCCESS = disnake.Colour(0x57F287)
_COLOR_ERROR = disnake.Colour(0xED4245)
_COLOR_WARN = disnake.Colour(0xFEE75C)

_DEFAULT_PUBLIC_MESSAGE = {
    "titulo": "Central de Atendimento",
    "subtitulo": "Selecione uma categoria abaixo para abrir seu ticket.",
    "rodape": "",
}
_DEFAULT_OPEN_MESSAGE = {
    "titulo": "Ticket aberto",
    "descricao": "Olá {usuario}, descreva sua necessidade para que nossa equipe possa ajudar.",
    "rodape": "",
}
_DEFAULT_LOG_OPEN_MESSAGE = {
    "titulo": "Ticket Aberto",
    "descricao": "Um usuário abriu um ticket. Veja os detalhes abaixo.",
}
_DEFAULT_REMINDER_MESSAGE = {
    "titulo": "Lembrete de ticket",
    "descricao": "{usuario}, você ainda possui um ticket pendente. Caso precise de mais ajuda, responda no ticket.",
    "rodape": "",
}
_DEFAULT_CLOSE_MESSAGE = {
    "titulo": "Ticket Fechado",
    "descricao": "Seu ticket ({ticket} • {categoria}) foi fechado.",
    "rodape": "Motivo: {motivo}",
}
_DEFAULT_CLOSE_LOG_MESSAGE = {
    "titulo": "Ticket Fechado",
    "descricao": "Um ticket foi encerrado.",
}
_DEFAULT_AUTOCLOSE_WARNING_MESSAGE = {
    "titulo": "Auto-close por inatividade",
    "descricao": "{usuario}, seu ticket será fechado em breve por inatividade. Envie uma mensagem no ticket para mantê-lo aberto.",
    "rodape": "",
}

_DEFAULT_AUTOCLOSE_CONFIG = {
    "ativado": False,
    "inatividade_minutos": 1440,
    "aviso_minutos": 60,
    "acao": "arquivar",
}

_DEFAULT_PERMISSIONS = {
    "staff_roles": [],
    "permitir_usuario_fechar": True,
}


_DEFAULT_PANEL_SETUP = {"botoes_desativados": []}
_DEFAULT_OFFICE_HOURS = {
    "ativado": False,
    "inicio": "09:00",
    "fim": "18:00",
    "dias_folga": [],
    "mensagem": "Horario de atendimento: {inicio} as {fim}.",
}
_DEFAULT_AI_CONFIG = {
    "enabled": False,
    "prompt": "",
    "use_context": False,
    "silence_on_staff": True,
}
_DEFAULT_TRANSCRIPTS = {
    "send_on_close": False,
    "send_to_user": False,
    "send_to_logs": False,
    "limit": None,
}
_DEFAULT_CLOSE_PREFS = {"motivo_obrigatorio": False}
_DEFAULT_VERIFICACAO = {
    "ativado": False,
    "role_id": None,
    "mensagem": "Voce precisa estar verificado para abrir tickets.",
}
_DEFAULT_EXTRA_MESSAGES = {
    "add_user_message": "{alvo_mention} foi adicionado ao ticket por {autor_mention}.",
    "add_user_dm": "Voce foi adicionado ao ticket {channel_name} em {guild_name}.",
    "remove_user_message": "{alvo_mention} foi removido do ticket por {autor_mention}.",
    "remove_user_dm": "Voce foi removido do ticket {channel_name} em {guild_name}.",
    "transfer_message": "{autor_mention} transferiu o ticket de {old_owner_mention} para {new_owner_mention}.",
    "notify_staff_to_user": "Ola {user_mention}, ha uma atualizacao no ticket {channel_name}.",
    "notify_user_to_staff": "{user_mention} solicitou atencao no ticket {channel_name}.",
    "call_request_message": "{autor_mention} solicitou uma call neste ticket.",
    "call_created_message": "Uma call foi criada por {autor_mention}.",
    "call_created_dm": "Uma call foi criada para o seu ticket {channel_name}. Convite: {invite_url}",
    "transcript_dm": "Aqui esta o transcript do seu ticket {channel_name}.",
    "review_log": "Nova avaliacao do ticket {channel_name} por {user_mention}: {rating}/5",
    "note_added": "Uma nota interna foi adicionada por {autor_mention}.",
}


def _ensure_dirs() -> None:
    for path in (_TICKET_DB_PATH, _OPEN_DB_PATH):
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)


def _acquire_open_lock(user_id: int) -> bool:
    now = time_mod.time()
    last = _OPEN_TICKET_LOCKS.get(user_id)
    if last and now - last < _OPEN_TICKET_LOCK_TTL:
        return False
    _OPEN_TICKET_LOCKS[user_id] = now
    return True


def _release_open_lock(user_id: int) -> None:
    _OPEN_TICKET_LOCKS.pop(user_id, None)


def _panel_accent(hex_color: Optional[str] = None) -> disnake.Colour:
    if isinstance(hex_color, str):
        hx = hex_color.strip().lstrip("#")
        if re.fullmatch(r"[0-9a-fA-F]{6}", hx):
            return disnake.Colour(int(hx, 16))
    return _COLOR_DEFAULT


def _thumb_url(inter_or_guild: Any) -> str:
    if isinstance(inter_or_guild, disnake.Guild):
        guild = inter_or_guild
        if guild.icon:
            return guild.icon.url
        return ""
    guild = getattr(inter_or_guild, "guild", None)
    if guild and getattr(guild, "icon", None):
        return guild.icon.url
    bot = getattr(inter_or_guild, "bot", None) or getattr(inter_or_guild, "client", None)
    if bot and getattr(bot, "user", None):
        return bot.user.display_avatar.url
    user = getattr(inter_or_guild, "user", None)
    if user and getattr(user, "display_avatar", None):
        return user.display_avatar.url
    return "https://cdn.discordapp.com/embed/avatars/0.png"


def _section_with_thumb(text: str, inter_or_guild: Any, *, thumb_url: str = "") -> ui.UIComponent:
    url = str(thumb_url or "").strip()
    if not url:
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


def _success_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{positivo} **{text}**", inter_or_guild),  # noqa: F403
        )
    ]


def _warn_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    emoji_warn = globals().get("alerta", "⚠️")
    return [
        ui.Container(
            _section_with_thumb(f"{emoji_warn} **{text}**", inter_or_guild),
        )
    ]


def _error_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{negativo} **{text}**", inter_or_guild),  # noqa: F403
        )
    ]


def _success_link_components(inter_or_guild: Any, text: str, *, url: str, label: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{positivo} **{text}**", inter_or_guild),  # noqa: F403
            ui.Separator(),
            ui.ActionRow(ui.Button(label=label, url=url, emoji=arrow)),  # noqa: F403
        )
    ]


async def _v2_edit_response(inter: Any, components: Optional[List[ui.UIComponent]]) -> None:
    await inter.response.edit_message(embeds=[], components=components)


async def _v2_edit_original(inter: Any, components: Optional[List[ui.UIComponent]]) -> None:
    if hasattr(inter, "response") and not inter.response.is_done():
        try:
            await inter.response.send_message(components=components, ephemeral=True)
            return
        except Exception:
            pass
    try:
        await inter.edit_original_message(embeds=[], components=components)
    except (disnake.NotFound, disnake.InteractionNotResponded):
        # Original message may be gone or no response yet; fall back to ephemeral response.
        try:
            if hasattr(inter, "response") and not inter.response.is_done():
                await inter.response.send_message(components=components, ephemeral=True)
            else:
                await inter.followup.send(components=components, ephemeral=True)
        except Exception:
            pass


async def _v2_msg_edit(message: Any, components: Optional[List[ui.UIComponent]]) -> None:
    await message.edit(embeds=[], components=components)


def _read_json(path: str, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(path: str, data: Any) -> None:
    def _writer(dest: str, payload: Any) -> None:
        with open(dest, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=4, ensure_ascii=False)

    try:
        audit_write_json(path, data, writer=_writer)
    except Exception:
        pass


def _as_int(value: Any) -> Optional[int]:
    try:
        iv = int(str(value))
        return iv
    except Exception:
        return None


def _gen_id() -> str:
    return "".join(random.choices(string.ascii_letters + string.digits, k=13))


def _safe_url(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    s = str(url).strip()
    if not s:
        return None
    if not re.match(r"^https?://", s, re.IGNORECASE):
        return None
    if len(s) > 400:
        return None
    return s


def _pick_custom_emoji(raw: Optional[str], fallback: str) -> str:
    if raw:
        s = str(raw).strip()
        if _CUSTOM_EMOJI_RE.fullmatch(s):
            return s
        if 0 < len(s) <= 32 and not s.startswith("<") and not s.endswith(">"):
            return s
    return fallback


def _format_optional_text(value: Optional[str], empty_label: str) -> str:
    if not value or not str(value).strip():
        return f"{negativo} `{empty_label}`"  # noqa: F403
    return str(value).strip()


def _render_template(text: Optional[str], **values: Any) -> str:
    if not text:
        return ""
    rendered = str(text)
    for key, value in values.items():
        rendered = rendered.replace(f"{{{key}}}", str(value))
    return rendered.strip()


_BOOL_TRUE = {"sim", "s", "true", "1", "yes", "y", "on"}
_BOOL_FALSE = {"nao", "n", "false", "0", "no", "off"}


def _parse_bool(value: Optional[str]) -> Optional[bool]:
    raw = (value or "").strip().lower()
    if raw in _BOOL_TRUE:
        return True
    if raw in _BOOL_FALSE:
        return False
    return None


def _parse_days(value: Optional[str]) -> List[str]:
    if not value:
        return []
    tokens = [t for t in re.split(r"[,\s]+", value.lower().strip()) if t]
    mapping = {
        "seg": "seg",
        "segunda": "seg",
        "ter": "ter",
        "terca": "ter",
        "qua": "qua",
        "quarta": "qua",
        "qui": "qui",
        "quinta": "qui",
        "sex": "sex",
        "sexta": "sex",
        "sab": "sab",
        "sabado": "sab",
        "dom": "dom",
        "domingo": "dom",
    }
    days: List[str] = []
    for token in tokens:
        mapped = mapping.get(token) or mapping.get(token[:3])
        if mapped and mapped not in days:
            days.append(mapped)
    return days


def _normalize_form_questions(payload: Any) -> List[Dict[str, Any]]:
    if not isinstance(payload, list):
        return []
    questions: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for item in payload:
        if not isinstance(item, dict):
            continue
        raw_id = str(item.get("id") or "").strip()
        if not raw_id:
            continue
        qid = re.sub(r"[^a-zA-Z0-9_-]", "", raw_id)[:30]
        if not qid or qid in seen:
            continue
        label = str(item.get("label") or "Pergunta").strip()[:45]
        if not label:
            label = "Pergunta"
        placeholder = str(item.get("placeholder") or "").strip()[:100]
        required = bool(item.get("required", True))
        style_raw = str(item.get("style") or "").strip().lower()
        style = "paragraph" if style_raw == "paragraph" else "short"
        questions.append(
            {
                "id": qid,
                "label": label,
                "placeholder": placeholder,
                "required": required,
                "style": style,
            }
        )
        seen.add(qid)
    return questions


def _normalize_ticket(ticket: Dict[str, Any]) -> Dict[str, Any]:
    cfg = ticket.get("config")
    if not isinstance(cfg, dict):
        cfg = {}
    cfg.setdefault("max_abertos_por_usuario", 1)
    cfg.setdefault("mention_suporte", True)
    cfg.setdefault("modo_selecao", "dropdown")
    cfg.setdefault("modo_criacao", "thread_privada")
    cfg.setdefault("categoria_canais_id", None)
    cfg.setdefault("thread_template", "{categoria}・{usuario}・{id}")
    cfg.setdefault("permissoes", dict(_DEFAULT_PERMISSIONS))
    cfg.setdefault("autoclose", dict(_DEFAULT_AUTOCLOSE_CONFIG))
    cfg.setdefault("painel_atendente", dict(_DEFAULT_PANEL_SETUP))
    cfg.setdefault("painel_usuario", dict(_DEFAULT_PANEL_SETUP))
    cfg.setdefault("horario_atendimento", dict(_DEFAULT_OFFICE_HOURS))
    cfg.setdefault("ai", dict(_DEFAULT_AI_CONFIG))
    cfg.setdefault("transcripts", dict(_DEFAULT_TRANSCRIPTS))
    cfg.setdefault("verificacao", dict(_DEFAULT_VERIFICACAO))
    cfg.setdefault("fechamento", dict(_DEFAULT_CLOSE_PREFS))
    cfg.setdefault("mensagens_extras", dict(_DEFAULT_EXTRA_MESSAGES))

    msg_publica = cfg.get("mensagem_publica")
    if not isinstance(msg_publica, dict):
        msg_publica = {}
    for k, v in _DEFAULT_PUBLIC_MESSAGE.items():
        msg_publica.setdefault(k, v)
    cfg["mensagem_publica"] = msg_publica

    msg_abertura = cfg.get("mensagem_abertura")
    if not isinstance(msg_abertura, dict):
        msg_abertura = {}
    for k, v in _DEFAULT_OPEN_MESSAGE.items():
        msg_abertura.setdefault(k, v)
    cfg["mensagem_abertura"] = msg_abertura

    msg_logs = cfg.get("mensagem_logs")
    if not isinstance(msg_logs, dict):
        msg_logs = {}
    for k, v in _DEFAULT_LOG_OPEN_MESSAGE.items():
        msg_logs.setdefault(k, v)
    cfg["mensagem_logs"] = msg_logs

    msg_reminder = cfg.get("mensagem_lembrete")
    if not isinstance(msg_reminder, dict):
        msg_reminder = {}
    for k, v in _DEFAULT_REMINDER_MESSAGE.items():
        msg_reminder.setdefault(k, v)
    cfg["mensagem_lembrete"] = msg_reminder

    msg_close = cfg.get("mensagem_fechamento")
    if not isinstance(msg_close, dict):
        msg_close = {}
    for k, v in _DEFAULT_CLOSE_MESSAGE.items():
        msg_close.setdefault(k, v)
    cfg["mensagem_fechamento"] = msg_close

    msg_close_logs = cfg.get("mensagem_fechamento_logs")
    if not isinstance(msg_close_logs, dict):
        msg_close_logs = {}
    for k, v in _DEFAULT_CLOSE_LOG_MESSAGE.items():
        msg_close_logs.setdefault(k, v)
    cfg["mensagem_fechamento_logs"] = msg_close_logs

    msg_autoclose_warn = cfg.get("mensagem_autoclose_aviso")
    if not isinstance(msg_autoclose_warn, dict):
        msg_autoclose_warn = {}
    for k, v in _DEFAULT_AUTOCLOSE_WARNING_MESSAGE.items():
        msg_autoclose_warn.setdefault(k, v)
    cfg["mensagem_autoclose_aviso"] = msg_autoclose_warn

    perm = cfg.get("permissoes")
    if not isinstance(perm, dict):
        perm = {}
    base_perm = dict(_DEFAULT_PERMISSIONS)
    base_perm.update(perm)
    if not isinstance(base_perm.get("staff_roles"), list):
        base_perm["staff_roles"] = []
    base_perm["permitir_usuario_fechar"] = bool(base_perm.get("permitir_usuario_fechar", True))
    cfg["permissoes"] = base_perm

    painel_atendente = cfg.get("painel_atendente")
    if not isinstance(painel_atendente, dict):
        painel_atendente = {}
    base_att = dict(_DEFAULT_PANEL_SETUP)
    base_att.update(painel_atendente)
    if not isinstance(base_att.get("botoes_desativados"), list):
        base_att["botoes_desativados"] = []
    cfg["painel_atendente"] = base_att

    painel_usuario = cfg.get("painel_usuario")
    if not isinstance(painel_usuario, dict):
        painel_usuario = {}
    base_user = dict(_DEFAULT_PANEL_SETUP)
    base_user.update(painel_usuario)
    if not isinstance(base_user.get("botoes_desativados"), list):
        base_user["botoes_desativados"] = []
    cfg["painel_usuario"] = base_user

    horario = cfg.get("horario_atendimento")
    if not isinstance(horario, dict):
        horario = {}
    base_horario = dict(_DEFAULT_OFFICE_HOURS)
    base_horario.update(horario)
    base_horario["ativado"] = bool(base_horario.get("ativado", False))
    if not isinstance(base_horario.get("dias_folga"), list):
        base_horario["dias_folga"] = []
    cfg["horario_atendimento"] = base_horario

    ai_cfg = cfg.get("ai")
    if not isinstance(ai_cfg, dict):
        ai_cfg = {}
    base_ai = dict(_DEFAULT_AI_CONFIG)
    base_ai.update(ai_cfg)
    base_ai["enabled"] = bool(base_ai.get("enabled", False))
    base_ai["use_context"] = bool(base_ai.get("use_context", False))
    base_ai["silence_on_staff"] = bool(base_ai.get("silence_on_staff", True))
    cfg["ai"] = base_ai

    trans_cfg = cfg.get("transcripts")
    if not isinstance(trans_cfg, dict):
        trans_cfg = {}
    base_trans = dict(_DEFAULT_TRANSCRIPTS)
    base_trans.update(trans_cfg)
    base_trans["send_on_close"] = bool(base_trans.get("send_on_close", False))
    base_trans["send_to_user"] = bool(base_trans.get("send_to_user", False))
    base_trans["send_to_logs"] = bool(base_trans.get("send_to_logs", False))
    cfg["transcripts"] = base_trans

    close_cfg = cfg.get("fechamento")
    if not isinstance(close_cfg, dict):
        close_cfg = {}
    base_close = dict(_DEFAULT_CLOSE_PREFS)
    base_close.update(close_cfg)
    base_close["motivo_obrigatorio"] = bool(base_close.get("motivo_obrigatorio", False))
    cfg["fechamento"] = base_close

    extra_msgs = cfg.get("mensagens_extras")
    if not isinstance(extra_msgs, dict):
        extra_msgs = {}
    base_extra = dict(_DEFAULT_EXTRA_MESSAGES)
    base_extra.update(extra_msgs)
    cfg["mensagens_extras"] = base_extra

    ver_cfg = cfg.get("verificacao")
    if not isinstance(ver_cfg, dict):
        ver_cfg = {}
    base_ver = dict(_DEFAULT_VERIFICACAO)
    base_ver.update(ver_cfg)
    base_ver["ativado"] = bool(base_ver.get("ativado", False))
    try:
        base_ver["role_id"] = int(base_ver["role_id"]) if base_ver.get("role_id") else None
    except Exception:
        base_ver["role_id"] = None
    cfg["verificacao"] = base_ver

    ac = cfg.get("autoclose")
    if not isinstance(ac, dict):
        ac = {}
    base_ac = dict(_DEFAULT_AUTOCLOSE_CONFIG)
    base_ac.update(ac)
    base_ac["ativado"] = bool(base_ac.get("ativado", False))
    try:
        base_ac["inatividade_minutos"] = max(1, int(base_ac.get("inatividade_minutos", 1440)))
    except Exception:
        base_ac["inatividade_minutos"] = 1440
    try:
        base_ac["aviso_minutos"] = max(0, int(base_ac.get("aviso_minutos", 60)))
    except Exception:
        base_ac["aviso_minutos"] = 60
    if str(base_ac.get("acao", "arquivar")) not in ("arquivar", "deletar"):
        base_ac["acao"] = "arquivar"
    cfg["autoclose"] = base_ac

    try:
        cfg["max_abertos_por_usuario"] = max(1, int(cfg.get("max_abertos_por_usuario", 1)))
    except Exception:
        cfg["max_abertos_por_usuario"] = 1

    if cfg.get("modo_selecao") not in ("dropdown", "botoes"):
        cfg["modo_selecao"] = "dropdown"
    if cfg.get("modo_criacao") not in ("thread_privada", "canal_privado"):
        cfg["modo_criacao"] = "thread_privada"

    ticket["config"] = cfg
    cats = ticket.get("categorias")
    if not isinstance(cats, dict):
        ticket["categorias"] = {}
    for cid, cdata in ticket["categorias"].items():
        if isinstance(cdata, dict):
            cdata.setdefault("roles_permitidos", [])
            cdata.setdefault("roles_mencionar", [])
            cdata.setdefault("roles_bloqueados", [])
            cdata.setdefault("formulario", [])
            if not isinstance(cdata.get("roles_permitidos"), list):
                cdata["roles_permitidos"] = []
            if not isinstance(cdata.get("roles_mencionar"), list):
                cdata["roles_mencionar"] = []
            if not isinstance(cdata.get("roles_bloqueados"), list):
                cdata["roles_bloqueados"] = []
            if not isinstance(cdata.get("formulario"), list):
                cdata["formulario"] = []
    return ticket


class CreateTicketModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem"):
        self.system = system
        components = [
            ui.TextInput(label="Título", custom_id="name", style=disnake.TextInputStyle.short, max_length=80),
            ui.TextInput(
                label="Descrição",
                custom_id="description",
                style=disnake.TextInputStyle.paragraph,
                required=False,
                max_length=500,
            ),
            ui.TextInput(
                label="Banner (URL)",
                custom_id="banner",
                style=disnake.TextInputStyle.short,
                required=False,
                max_length=400,
            ),
            ui.TextInput(
                label="Ícone (URL)",
                custom_id="icon",
                style=disnake.TextInputStyle.short,
                required=False,
                max_length=400,
            ),
            ui.TextInput(
                label="Cor Hex (#RRGGBB)",
                custom_id="hex",
                style=disnake.TextInputStyle.short,
                required=False,
                max_length=7,
            ),
        ]
        super().__init__(title="Criar Ticket", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "CreateTicketModal"}):
            name = (inter.text_values.get("name") or "").strip()
            if not name:
                return await inter.response.send_message(components=_error_components(inter, "Título inválido."), ephemeral=True)
    
            description = (inter.text_values.get("description") or "").strip() or None
            banner = _safe_url(inter.text_values.get("banner"))
            icon = _safe_url(inter.text_values.get("icon"))
            hex_raw = (inter.text_values.get("hex") or "").strip() or None
            hex_color: Optional[str] = None
    
            if hex_raw:
                if not re.fullmatch(r"^#(?:[0-9a-fA-F]{6})$", hex_raw):
                    return await inter.response.send_message(
                        components=_error_components(inter, "Hex inválido. Use `#RRGGBB`."),
                        ephemeral=True,
                    )
                hex_color = hex_raw.upper()
    
            await _v2_edit_response(inter, _loading_components(inter, "Criando ticket..."))
    
            created = await self.system.create_ticket(
                name=name,
                description=description,
                banner=banner,
                icon=icon,
                hex_color=hex_color,
            )
            if not created:
                return await _v2_edit_original(inter, _error_components(inter, "Não foi possível criar o ticket."))
    
            panel = await self.system.build_ticket_overview(inter, created)
            await _v2_edit_original(inter, panel)
    
    
class EditTicketModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, ticket_data: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        embed = ticket_data.get("embed", {}) if isinstance(ticket_data.get("embed"), dict) else {}

        components = [
            ui.TextInput(
                label="Título",
                custom_id="name",
                style=disnake.TextInputStyle.short,
                max_length=80,
                value=str(ticket_data.get("nome", ""))[:80],
            ),
            ui.TextInput(
                label="Descrição",
                custom_id="description",
                style=disnake.TextInputStyle.paragraph,
                required=False,
                max_length=500,
                value=str(ticket_data.get("description") or "")[:500],
            ),
            ui.TextInput(
                label="Banner (URL)",
                custom_id="banner",
                style=disnake.TextInputStyle.short,
                required=False,
                max_length=400,
                value=str(embed.get("banner") or "")[:400],
            ),
            ui.TextInput(
                label="Ícone (URL)",
                custom_id="icon",
                style=disnake.TextInputStyle.short,
                required=False,
                max_length=400,
                value=str(embed.get("icon") or "")[:400],
            ),
            ui.TextInput(
                label="Cor Hex (#RRGGBB)",
                custom_id="hex",
                style=disnake.TextInputStyle.short,
                required=False,
                max_length=7,
                value=str(embed.get("hex") or ""),
            ),
        ]
        super().__init__(title="Editar Ticket", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "EditTicketModal"}):
            name = (inter.text_values.get("name") or "").strip()
            if not name:
                return await inter.response.send_message(components=_error_components(inter, "Título inválido."), ephemeral=True)
    
            description = (inter.text_values.get("description") or "").strip() or None
            banner = _safe_url(inter.text_values.get("banner"))
            icon = _safe_url(inter.text_values.get("icon"))
            hex_raw = (inter.text_values.get("hex") or "").strip() or None
    
            hex_color: Optional[str] = None
            if hex_raw:
                if not re.fullmatch(r"^#(?:[0-9a-fA-F]{6})$", hex_raw):
                    return await inter.response.send_message(
                        components=_error_components(inter, "Hex inválido. Use `#RRGGBB`."),
                        ephemeral=True,
                    )
                hex_color = hex_raw.upper()
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
    
            ok = await self.system.update_ticket_meta(
                ticket_id=self.ticket_id,
                name=name,
                description=description,
                banner=banner,
                icon=icon,
                hex_color=hex_color,
            )
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Não foi possível salvar as alterações."))
    
            panel = await self.system.build_ticket_overview(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class GeneralConfigModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id

        components = [
            ui.TextInput(
                label="Limite por usuário",
                custom_id="limit",
                style=disnake.TextInputStyle.short,
                max_length=4,
                value=str(cfg.get("max_abertos_por_usuario", 1)),
            ),
            ui.TextInput(
                label="Mencionar suporte (sim/nao)",
                custom_id="mention",
                style=disnake.TextInputStyle.short,
                max_length=5,
                value="sim" if cfg.get("mention_suporte", True) else "nao",
            ),
            ui.TextInput(
                label="Seleção (dropdown/botoes)",
                custom_id="modo",
                style=disnake.TextInputStyle.short,
                max_length=10,
                value=str(cfg.get("modo_selecao", "dropdown")),
            ),
            ui.TextInput(
                label="Criação (thread_privada/canal_privado)",
                custom_id="criar",
                style=disnake.TextInputStyle.short,
                max_length=20,
                value=str(cfg.get("modo_criacao", "thread_privada")),
            ),
            ui.TextInput(
                label="Template do canal/thread",
                custom_id="template",
                style=disnake.TextInputStyle.short,
                max_length=80,
                value=str(cfg.get("thread_template", "{categoria}・{usuario}・{id}"))[:80],
            ),
        ]
        super().__init__(title="Configurações Gerais", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "GeneralConfigModal"}):
            limit_raw = (inter.text_values.get("limit") or "").strip()
            mention_raw = (inter.text_values.get("mention") or "").strip().lower()
            modo_raw = (inter.text_values.get("modo") or "").strip().lower()
            criar_raw = (inter.text_values.get("criar") or "").strip().lower()
            template_raw = (inter.text_values.get("template") or "").strip()
    
            try:
                limit_val = max(1, int(limit_raw))
            except Exception:
                return await inter.response.send_message(
                    components=_error_components(inter, "Limite inválido."),
                    ephemeral=True,
                )
    
            if mention_raw not in ("sim", "nao", "true", "false", "1", "0"):
                return await inter.response.send_message(
                    components=_error_components(inter, "Use sim/nao em mencionar suporte."),
                    ephemeral=True,
                )
    
            if modo_raw not in ("dropdown", "botoes"):
                return await inter.response.send_message(
                    components=_error_components(inter, "Seleção inválida."),
                    ephemeral=True,
                )
    
            if criar_raw not in ("thread_privada", "canal_privado"):
                return await inter.response.send_message(
                    components=_error_components(inter, "Criação inválida."),
                    ephemeral=True,
                )
    
            if not template_raw:
                template_raw = "{categoria}・{usuario}・{id}"
            cat_id: Optional[int] = None
            ticket_data = await self.system._get_ticket(self.ticket_id)
            if ticket_data and isinstance(ticket_data.get("config"), dict):
                cat_id = _as_int(ticket_data["config"].get("categoria_canais_id"))
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
    
            ok = await self.system.update_ticket_general_config(
                ticket_id=self.ticket_id,
                max_abertos=limit_val,
                mention_suporte=(mention_raw in ("sim", "true", "1")),
                modo_selecao=modo_raw,
                modo_criacao=criar_raw,
                categoria_canais_id=cat_id,
                thread_template=template_raw,
            )
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Não foi possível salvar."))
            panel = await self.system.build_ticket_config_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class AutoCloseConfigModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        ac = cfg.get("autoclose", {}) if isinstance(cfg.get("autoclose"), dict) else dict(_DEFAULT_AUTOCLOSE_CONFIG)

        components = [
            ui.TextInput(
                label="Ativar auto-close (sim/nao)",
                custom_id="on",
                style=disnake.TextInputStyle.short,
                max_length=5,
                value="sim" if ac.get("ativado", False) else "nao",
            ),
            ui.TextInput(
                label="Inatividade (minutos)",
                custom_id="mins",
                style=disnake.TextInputStyle.short,
                max_length=6,
                value=str(ac.get("inatividade_minutos", 1440)),
            ),
            ui.TextInput(
                label="Aviso antes (minutos)",
                custom_id="warn",
                style=disnake.TextInputStyle.short,
                max_length=6,
                value=str(ac.get("aviso_minutos", 60)),
            ),
            ui.TextInput(
                label="Ação (arquivar/deletar)",
                custom_id="action",
                style=disnake.TextInputStyle.short,
                max_length=10,
                value=str(ac.get("acao", "arquivar")),
            ),
        ]
        super().__init__(title="Auto-close por Inatividade", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "AutoCloseConfigModal"}):
            on_raw = (inter.text_values.get("on") or "").strip().lower()
            mins_raw = (inter.text_values.get("mins") or "").strip()
            warn_raw = (inter.text_values.get("warn") or "").strip()
            action_raw = (inter.text_values.get("action") or "").strip().lower()
    
            if on_raw not in ("sim", "nao", "true", "false", "1", "0"):
                return await inter.response.send_message(components=_error_components(inter, "Use sim/nao."), ephemeral=True)
    
            try:
                mins_val = max(1, int(mins_raw))
            except Exception:
                return await inter.response.send_message(components=_error_components(inter, "Minutos inválidos."), ephemeral=True)
    
            try:
                warn_val = max(0, int(warn_raw))
            except Exception:
                return await inter.response.send_message(components=_error_components(inter, "Aviso inválido."), ephemeral=True)
    
            if action_raw not in ("arquivar", "deletar"):
                return await inter.response.send_message(components=_error_components(inter, "Ação inválida."), ephemeral=True)
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ticket_autoclose_config(
                ticket_id=self.ticket_id,
                enabled=(on_raw in ("sim", "true", "1")),
                inactivity_minutes=mins_val,
                warn_minutes=warn_val,
                action=action_raw,
            )
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Não foi possível salvar."))
            panel = await self.system.build_ticket_config_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class PublicMessageModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        msg = cfg.get("mensagem_publica", {}) if isinstance(cfg.get("mensagem_publica"), dict) else dict(_DEFAULT_PUBLIC_MESSAGE)

        components = [
            ui.TextInput(
                label="Título",
                custom_id="title",
                style=disnake.TextInputStyle.short,
                max_length=120,
                value=str(msg.get("titulo", ""))[:120],
            ),
            ui.TextInput(
                label="Subtítulo",
                custom_id="subtitle",
                style=disnake.TextInputStyle.paragraph,
                max_length=500,
                value=str(msg.get("subtitulo", ""))[:500],
            ),
            ui.TextInput(
                label="Rodapé (opcional)",
                custom_id="footer",
                style=disnake.TextInputStyle.short,
                max_length=120,
                required=False,
                value=str(msg.get("rodape", ""))[:120],
            ),
        ]
        super().__init__(title="Mensagem Pública", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "PublicMessageModal"}):
            title = (inter.text_values.get("title") or "").strip() or _DEFAULT_PUBLIC_MESSAGE["titulo"]
            subtitle = (inter.text_values.get("subtitle") or "").strip() or _DEFAULT_PUBLIC_MESSAGE["subtitulo"]
            footer = (inter.text_values.get("footer") or "").strip()
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ticket_message(
                ticket_id=self.ticket_id,
                key="mensagem_publica",
                value={"titulo": title, "subtitulo": subtitle, "rodape": footer},
            )
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Não foi possível salvar."))
            panel = await self.system.build_ticket_messages_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class OpenMessageModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        msg = cfg.get("mensagem_abertura", {}) if isinstance(cfg.get("mensagem_abertura"), dict) else dict(_DEFAULT_OPEN_MESSAGE)

        components = [
            ui.TextInput(
                label="Título",
                custom_id="title",
                style=disnake.TextInputStyle.short,
                max_length=120,
                value=str(msg.get("titulo", ""))[:120],
            ),
            ui.TextInput(
                label="Descrição",
                custom_id="desc",
                style=disnake.TextInputStyle.paragraph,
                max_length=1000,
                value=str(msg.get("descricao", ""))[:1000],
            ),
            ui.TextInput(
                label="Rodapé (opcional)",
                custom_id="footer",
                style=disnake.TextInputStyle.short,
                max_length=120,
                required=False,
                value=str(msg.get("rodape", ""))[:120],
            ),
        ]
        super().__init__(title="Mensagem de Abertura", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "OpenMessageModal"}):
            title = (inter.text_values.get("title") or "").strip() or _DEFAULT_OPEN_MESSAGE["titulo"]
            desc = (inter.text_values.get("desc") or "").strip() or _DEFAULT_OPEN_MESSAGE["descricao"]
            footer = (inter.text_values.get("footer") or "").strip()
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ticket_message(
                ticket_id=self.ticket_id,
                key="mensagem_abertura",
                value={"titulo": title, "descricao": desc, "rodape": footer},
            )
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Não foi possível salvar."))
            panel = await self.system.build_ticket_messages_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class OpenLogMessageModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        msg = cfg.get("mensagem_logs", {}) if isinstance(cfg.get("mensagem_logs"), dict) else dict(_DEFAULT_LOG_OPEN_MESSAGE)

        components = [
            ui.TextInput(
                label="Título",
                custom_id="title",
                style=disnake.TextInputStyle.short,
                max_length=120,
                value=str(msg.get("titulo", ""))[:120],
            ),
            ui.TextInput(
                label="Descrição",
                custom_id="desc",
                style=disnake.TextInputStyle.paragraph,
                max_length=600,
                value=str(msg.get("descricao", ""))[:600],
            ),
        ]
        super().__init__(title="Mensagem de Logs (Abertura)", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "OpenLogMessageModal"}):
            title = (inter.text_values.get("title") or "").strip() or _DEFAULT_LOG_OPEN_MESSAGE["titulo"]
            desc = (inter.text_values.get("desc") or "").strip() or _DEFAULT_LOG_OPEN_MESSAGE["descricao"]
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ticket_message(
                ticket_id=self.ticket_id,
                key="mensagem_logs",
                value={"titulo": title, "descricao": desc},
            )
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Não foi possível salvar."))
            panel = await self.system.build_ticket_messages_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class ReminderMessageModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        msg = cfg.get("mensagem_lembrete", {}) if isinstance(cfg.get("mensagem_lembrete"), dict) else dict(_DEFAULT_REMINDER_MESSAGE)

        components = [
            ui.TextInput(
                label="Título",
                custom_id="title",
                style=disnake.TextInputStyle.short,
                max_length=120,
                value=str(msg.get("titulo", ""))[:120],
            ),
            ui.TextInput(
                label="Descrição",
                custom_id="desc",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                value=str(msg.get("descricao", ""))[:800],
            ),
            ui.TextInput(
                label="Rodapé (opcional)",
                custom_id="footer",
                style=disnake.TextInputStyle.short,
                max_length=120,
                required=False,
                value=str(msg.get("rodape", ""))[:120],
            ),
        ]
        super().__init__(title="Mensagem de Lembrete (DM)", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "ReminderMessageModal"}):
            title = (inter.text_values.get("title") or "").strip() or _DEFAULT_REMINDER_MESSAGE["titulo"]
            desc = (inter.text_values.get("desc") or "").strip() or _DEFAULT_REMINDER_MESSAGE["descricao"]
            footer = (inter.text_values.get("footer") or "").strip()
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ticket_message(
                ticket_id=self.ticket_id,
                key="mensagem_lembrete",
                value={"titulo": title, "descricao": desc, "rodape": footer},
            )
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Não foi possível salvar."))
            panel = await self.system.build_ticket_messages_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class CloseMessageModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        msg = cfg.get("mensagem_fechamento", {}) if isinstance(cfg.get("mensagem_fechamento"), dict) else dict(_DEFAULT_CLOSE_MESSAGE)

        components = [
            ui.TextInput(
                label="Título",
                custom_id="title",
                style=disnake.TextInputStyle.short,
                max_length=120,
                value=str(msg.get("titulo", ""))[:120],
            ),
            ui.TextInput(
                label="Descrição",
                custom_id="desc",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                value=str(msg.get("descricao", ""))[:800],
            ),
            ui.TextInput(
                label="Rodapé",
                custom_id="footer",
                style=disnake.TextInputStyle.paragraph,
                max_length=400,
                value=str(msg.get("rodape", ""))[:400],
            ),
        ]
        super().__init__(title="Mensagem de Fechamento (DM)", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "CloseMessageModal"}):
            title = (inter.text_values.get("title") or "").strip() or _DEFAULT_CLOSE_MESSAGE["titulo"]
            desc = (inter.text_values.get("desc") or "").strip() or _DEFAULT_CLOSE_MESSAGE["descricao"]
            footer = (inter.text_values.get("footer") or "").strip() or _DEFAULT_CLOSE_MESSAGE["rodape"]
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ticket_message(
                ticket_id=self.ticket_id,
                key="mensagem_fechamento",
                value={"titulo": title, "descricao": desc, "rodape": footer},
            )
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Não foi possível salvar."))
            panel = await self.system.build_ticket_messages_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class CloseLogMessageModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        msg = cfg.get("mensagem_fechamento_logs", {}) if isinstance(cfg.get("mensagem_fechamento_logs"), dict) else dict(
            _DEFAULT_CLOSE_LOG_MESSAGE
        )

        components = [
            ui.TextInput(
                label="Título",
                custom_id="title",
                style=disnake.TextInputStyle.short,
                max_length=120,
                value=str(msg.get("titulo", ""))[:120],
            ),
            ui.TextInput(
                label="Descrição",
                custom_id="desc",
                style=disnake.TextInputStyle.paragraph,
                max_length=600,
                value=str(msg.get("descricao", ""))[:600],
            ),
        ]
        super().__init__(title="Mensagem de Logs (Fechamento)", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "CloseLogMessageModal"}):
            title = (inter.text_values.get("title") or "").strip() or _DEFAULT_CLOSE_LOG_MESSAGE["titulo"]
            desc = (inter.text_values.get("desc") or "").strip() or _DEFAULT_CLOSE_LOG_MESSAGE["descricao"]
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ticket_message(
                ticket_id=self.ticket_id,
                key="mensagem_fechamento_logs",
                value={"titulo": title, "descricao": desc},
            )
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Não foi possível salvar."))
            panel = await self.system.build_ticket_messages_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class AutoCloseWarningMessageModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        msg = cfg.get("mensagem_autoclose_aviso", {}) if isinstance(cfg.get("mensagem_autoclose_aviso"), dict) else dict(
            _DEFAULT_AUTOCLOSE_WARNING_MESSAGE
        )

        components = [
            ui.TextInput(
                label="Título",
                custom_id="title",
                style=disnake.TextInputStyle.short,
                max_length=120,
                value=str(msg.get("titulo", ""))[:120],
            ),
            ui.TextInput(
                label="Descrição",
                custom_id="desc",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                value=str(msg.get("descricao", ""))[:800],
            ),
            ui.TextInput(
                label="Rodapé (opcional)",
                custom_id="footer",
                style=disnake.TextInputStyle.short,
                max_length=120,
                required=False,
                value=str(msg.get("rodape", ""))[:120],
            ),
        ]
        super().__init__(title="Mensagem de Auto-close (Aviso)", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "AutoCloseWarningMessageModal"}):
            title = (inter.text_values.get("title") or "").strip() or _DEFAULT_AUTOCLOSE_WARNING_MESSAGE["titulo"]
            desc = (inter.text_values.get("desc") or "").strip() or _DEFAULT_AUTOCLOSE_WARNING_MESSAGE["descricao"]
            footer = (inter.text_values.get("footer") or "").strip()
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ticket_message(
                ticket_id=self.ticket_id,
                key="mensagem_autoclose_aviso",
                value={"titulo": title, "descricao": desc, "rodape": footer},
            )
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Não foi possível salvar."))
            panel = await self.system.build_ticket_messages_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class OfficeHoursModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        horario = cfg.get("horario_atendimento", {}) if isinstance(cfg.get("horario_atendimento"), dict) else {}
        dias_texto = ", ".join(horario.get("dias_folga", []) if isinstance(horario.get("dias_folga"), list) else [])

        components = [
            ui.TextInput(
                label="Ativar (sim/nao)",
                custom_id="enabled",
                style=disnake.TextInputStyle.short,
                max_length=5,
                value="sim" if horario.get("ativado", False) else "nao",
            ),
            ui.TextInput(
                label="Inicio (HH:MM)",
                custom_id="start",
                style=disnake.TextInputStyle.short,
                max_length=5,
                value=str(horario.get("inicio") or ""),
                required=False,
            ),
            ui.TextInput(
                label="Fim (HH:MM)",
                custom_id="end",
                style=disnake.TextInputStyle.short,
                max_length=5,
                value=str(horario.get("fim") or ""),
                required=False,
            ),
            ui.TextInput(
                label="Dias de folga (seg,ter,qua)",
                custom_id="days",
                style=disnake.TextInputStyle.short,
                max_length=80,
                required=False,
                value=dias_texto[:80],
            ),
            ui.TextInput(
                label="Mensagem (opcional)",
                custom_id="msg",
                style=disnake.TextInputStyle.paragraph,
                max_length=400,
                required=False,
                value=str(horario.get("mensagem") or "")[:400],
            ),
        ]
        super().__init__(title="Horario de Atendimento", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "OfficeHoursModal"}):
            enabled_raw = (inter.text_values.get("enabled") or "").strip()
            start_raw = (inter.text_values.get("start") or "").strip()
            end_raw = (inter.text_values.get("end") or "").strip()
            days_raw = (inter.text_values.get("days") or "").strip()
            msg_raw = (inter.text_values.get("msg") or "").strip()
    
            enabled = _parse_bool(enabled_raw)
            if enabled is None:
                return await inter.response.send_message(
                    components=_error_components(inter, "Use sim/nao em ativar."),
                    ephemeral=True,
                )
    
            def _valid_time(value: str) -> bool:
                if not value:
                    return False
                if not re.fullmatch(r"\\d{2}:\\d{2}", value):
                    return False
                hour, minute = value.split(":")
                try:
                    h = int(hour)
                    m = int(minute)
                except Exception:
                    return False
                return 0 <= h <= 23 and 0 <= m <= 59
    
            if enabled and (not _valid_time(start_raw) or not _valid_time(end_raw)):
                return await inter.response.send_message(
                    components=_error_components(inter, "Horario invalido. Use HH:MM."),
                    ephemeral=True,
                )
    
            days_list = _parse_days(days_raw)
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ticket_office_hours(
                ticket_id=self.ticket_id,
                enabled=enabled,
                start_time=start_raw,
                end_time=end_raw,
                days_off=days_list,
                message=msg_raw,
            )
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Nao foi possivel salvar."))
            panel = await self.system.build_ticket_advanced_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class VerificationModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        ver_cfg = cfg.get("verificacao", {}) if isinstance(cfg.get("verificacao"), dict) else {}

        components = [
            ui.TextInput(
                label="Ativar (sim/nao)",
                custom_id="enabled",
                style=disnake.TextInputStyle.short,
                max_length=5,
                value="sim" if ver_cfg.get("ativado", False) else "nao",
            ),
            ui.TextInput(
                label="ID do cargo (vazio = auto)",
                custom_id="role",
                style=disnake.TextInputStyle.short,
                max_length=20,
                required=False,
                value=str(ver_cfg.get("role_id") or ""),
            ),
            ui.TextInput(
                label="Mensagem (opcional)",
                custom_id="msg",
                style=disnake.TextInputStyle.paragraph,
                max_length=400,
                required=False,
                value=str(ver_cfg.get("mensagem") or "")[:400],
            ),
        ]
        super().__init__(title="Verificacao", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "VerificationModal"}):
            enabled_raw = (inter.text_values.get("enabled") or "").strip()
            role_raw = (inter.text_values.get("role") or "").strip()
            msg_raw = (inter.text_values.get("msg") or "").strip()
    
            enabled = _parse_bool(enabled_raw)
            if enabled is None:
                return await inter.response.send_message(
                    components=_error_components(inter, "Use sim/nao em ativar."),
                    ephemeral=True,
                )
    
            role_id: Optional[int] = None
            if role_raw:
                if role_raw.lower() not in {"auto", "padrao", "default"}:
                    try:
                        role_id = int(role_raw)
                    except Exception:
                        return await inter.response.send_message(
                            components=_error_components(inter, "ID de cargo invalido."),
                            ephemeral=True,
                        )
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ticket_verification(
                ticket_id=self.ticket_id,
                enabled=enabled,
                role_id=role_id,
                message=msg_raw,
            )
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Nao foi possivel salvar."))
            panel = await self.system.build_ticket_advanced_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class TranscriptsModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        trans_cfg = cfg.get("transcripts", {}) if isinstance(cfg.get("transcripts"), dict) else {}

        components = [
            ui.TextInput(
                label="Enviar no fechamento (sim/nao)",
                custom_id="send_on_close",
                style=disnake.TextInputStyle.short,
                max_length=5,
                value="sim" if trans_cfg.get("send_on_close", False) else "nao",
            ),
            ui.TextInput(
                label="Enviar para usuario (sim/nao)",
                custom_id="send_to_user",
                style=disnake.TextInputStyle.short,
                max_length=5,
                value="sim" if trans_cfg.get("send_to_user", False) else "nao",
            ),
            ui.TextInput(
                label="Enviar para logs (sim/nao)",
                custom_id="send_to_logs",
                style=disnake.TextInputStyle.short,
                max_length=5,
                value="sim" if trans_cfg.get("send_to_logs", False) else "nao",
            ),
            ui.TextInput(
                label="Limite de mensagens (vazio = sem limite)",
                custom_id="limit",
                style=disnake.TextInputStyle.short,
                max_length=6,
                required=False,
                value=str(trans_cfg.get("limit") or ""),
            ),
        ]
        super().__init__(title="Transcripts", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "TranscriptsModal"}):
            send_on_close = _parse_bool(inter.text_values.get("send_on_close"))
            send_to_user = _parse_bool(inter.text_values.get("send_to_user"))
            send_to_logs = _parse_bool(inter.text_values.get("send_to_logs"))
            limit_raw = (inter.text_values.get("limit") or "").strip()
    
            if send_on_close is None or send_to_user is None or send_to_logs is None:
                return await inter.response.send_message(
                    components=_error_components(inter, "Use sim/nao nos campos."),
                    ephemeral=True,
                )
    
            limit_val: Optional[int] = None
            if limit_raw:
                try:
                    limit_val = max(1, int(limit_raw))
                except Exception:
                    return await inter.response.send_message(
                        components=_error_components(inter, "Limite invalido."),
                        ephemeral=True,
                    )
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ticket_transcripts(
                ticket_id=self.ticket_id,
                send_on_close=bool(send_on_close),
                send_to_user=bool(send_to_user),
                send_to_logs=bool(send_to_logs),
                limit=limit_val,
            )
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Nao foi possivel salvar."))
            panel = await self.system.build_ticket_advanced_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class AIConfigModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        ai_cfg = cfg.get("ai", {}) if isinstance(cfg.get("ai"), dict) else {}

        components = [
            ui.TextInput(
                label="Ativar (sim/nao)",
                custom_id="enabled",
                style=disnake.TextInputStyle.short,
                max_length=5,
                value="sim" if ai_cfg.get("enabled", False) else "nao",
            ),
            ui.TextInput(
                label="Usar contexto (sim/nao)",
                custom_id="use_context",
                style=disnake.TextInputStyle.short,
                max_length=5,
                value="sim" if ai_cfg.get("use_context", False) else "nao",
            ),
            ui.TextInput(
                label="Silenciar ao staff (sim/nao)",
                custom_id="silence",
                style=disnake.TextInputStyle.short,
                max_length=5,
                value="sim" if ai_cfg.get("silence_on_staff", True) else "nao",
            ),
            ui.TextInput(
                label="Prompt (opcional)",
                custom_id="prompt",
                style=disnake.TextInputStyle.paragraph,
                max_length=1500,
                required=False,
                value=str(ai_cfg.get("prompt") or "")[:1500],
            ),
        ]
        super().__init__(title="Configurar IA", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "AIConfigModal"}):
            enabled = _parse_bool(inter.text_values.get("enabled"))
            use_context = _parse_bool(inter.text_values.get("use_context"))
            silence = _parse_bool(inter.text_values.get("silence"))
            prompt = (inter.text_values.get("prompt") or "").strip()
    
            if enabled is None or use_context is None or silence is None:
                return await inter.response.send_message(
                    components=_error_components(inter, "Use sim/nao nos campos."),
                    ephemeral=True,
                )
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ticket_ai_config(
                ticket_id=self.ticket_id,
                enabled=bool(enabled),
                prompt=prompt,
                use_context=bool(use_context),
                silence_on_staff=bool(silence),
            )
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Nao foi possivel salvar."))
            panel = await self.system.build_ticket_advanced_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class AIAPIConfigModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str):
        self.system = system
        self.ticket_id = ticket_id
        try:
            from Functions.Tickets import ai as ticket_ai
            cfg = ticket_ai.load_ai_config()
        except Exception:
            cfg = {}

        extras = {
            "timeout": cfg.get("timeout", 15),
            "max_tokens": cfg.get("max_tokens", 512),
            "headers": cfg.get("headers", {}),
        }
        extras_raw = json.dumps(extras, ensure_ascii=True, indent=2)
        if len(extras_raw) > 800:
            extras_raw = "{}"

        components = [
            ui.TextInput(
                label="Ativar (sim/nao)",
                custom_id="enabled",
                style=disnake.TextInputStyle.short,
                max_length=5,
                value="sim" if cfg.get("enabled", False) else "nao",
            ),
            ui.TextInput(
                label="Endpoint",
                custom_id="endpoint",
                style=disnake.TextInputStyle.short,
                max_length=300,
                required=False,
                value=str(cfg.get("endpoint") or "")[:300],
            ),
            ui.TextInput(
                label="API Key",
                custom_id="api_key",
                style=disnake.TextInputStyle.short,
                max_length=200,
                required=False,
                value=str(cfg.get("api_key") or "")[:200],
            ),
            ui.TextInput(
                label="Model",
                custom_id="model",
                style=disnake.TextInputStyle.short,
                max_length=120,
                required=False,
                value=str(cfg.get("model") or "")[:120],
            ),
            ui.TextInput(
                label="Extras JSON (timeout/max_tokens/headers)",
                custom_id="extras",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                required=False,
                value=extras_raw,
            ),
        ]
        super().__init__(title="Configurar API IA", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "AIAPIConfigModal"}):
            enabled = _parse_bool(inter.text_values.get("enabled"))
            endpoint = (inter.text_values.get("endpoint") or "").strip()
            api_key = (inter.text_values.get("api_key") or "").strip()
            model = (inter.text_values.get("model") or "").strip()
            extras_raw = (inter.text_values.get("extras") or "").strip()
    
            if enabled is None:
                return await inter.response.send_message(
                    components=_error_components(inter, "Use sim/nao em ativar."),
                    ephemeral=True,
                )
    
            extras = {"timeout": 15, "max_tokens": 512, "headers": {}}
            if extras_raw:
                try:
                    parsed = json.loads(extras_raw)
                    if not isinstance(parsed, dict):
                        raise ValueError("extras deve ser objeto")
                    extras.update(parsed)
                except Exception:
                    return await inter.response.send_message(
                        components=_error_components(inter, "Extras JSON invalido."),
                        ephemeral=True,
                    )
    
            timeout_val = extras.get("timeout", 15)
            max_tokens_val = extras.get("max_tokens", 512)
            headers_val = extras.get("headers", {})
            try:
                timeout_val = float(timeout_val)
            except Exception:
                return await inter.response.send_message(
                    components=_error_components(inter, "Timeout invalido."),
                    ephemeral=True,
                )
            try:
                max_tokens_val = int(max_tokens_val)
            except Exception:
                return await inter.response.send_message(
                    components=_error_components(inter, "Max tokens invalido."),
                    ephemeral=True,
                )
            if not isinstance(headers_val, dict):
                return await inter.response.send_message(
                    components=_error_components(inter, "Headers deve ser objeto JSON."),
                    ephemeral=True,
                )
    
            payload = {
                "enabled": bool(enabled),
                "endpoint": endpoint,
                "api_key": api_key,
                "model": model,
                "timeout": timeout_val,
                "max_tokens": max_tokens_val,
                "headers": headers_val,
            }
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ai_api_config(payload)
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Nao foi possivel salvar."))
            panel = await self.system.build_ticket_advanced_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class ExtraMessagesUsersModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        extra = cfg.get("mensagens_extras", {}) if isinstance(cfg.get("mensagens_extras"), dict) else {}

        components = [
            ui.TextInput(
                label="Add usuario (canal)",
                custom_id="add_msg",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                value=str(extra.get("add_user_message") or _DEFAULT_EXTRA_MESSAGES["add_user_message"])[:800],
            ),
            ui.TextInput(
                label="Add usuario (DM)",
                custom_id="add_dm",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                value=str(extra.get("add_user_dm") or _DEFAULT_EXTRA_MESSAGES["add_user_dm"])[:800],
            ),
            ui.TextInput(
                label="Remove usuario (canal)",
                custom_id="remove_msg",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                value=str(extra.get("remove_user_message") or _DEFAULT_EXTRA_MESSAGES["remove_user_message"])[:800],
            ),
            ui.TextInput(
                label="Remove usuario (DM)",
                custom_id="remove_dm",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                value=str(extra.get("remove_user_dm") or _DEFAULT_EXTRA_MESSAGES["remove_user_dm"])[:800],
            ),
            ui.TextInput(
                label="Transferencia",
                custom_id="transfer",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                value=str(extra.get("transfer_message") or _DEFAULT_EXTRA_MESSAGES["transfer_message"])[:800],
            ),
        ]
        super().__init__(title="Mensagens extras (usuarios)", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "ExtraMessagesUsersModal"}):
            updates = {
                "add_user_message": (inter.text_values.get("add_msg") or "").strip(),
                "add_user_dm": (inter.text_values.get("add_dm") or "").strip(),
                "remove_user_message": (inter.text_values.get("remove_msg") or "").strip(),
                "remove_user_dm": (inter.text_values.get("remove_dm") or "").strip(),
                "transfer_message": (inter.text_values.get("transfer") or "").strip(),
            }
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ticket_extra_messages(ticket_id=self.ticket_id, updates=updates)
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Nao foi possivel salvar."))
            panel = await self.system.build_ticket_extra_messages_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class ExtraMessagesNotifyModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        extra = cfg.get("mensagens_extras", {}) if isinstance(cfg.get("mensagens_extras"), dict) else {}

        components = [
            ui.TextInput(
                label="Notificar usuario",
                custom_id="to_user",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                value=str(extra.get("notify_staff_to_user") or _DEFAULT_EXTRA_MESSAGES["notify_staff_to_user"])[:800],
            ),
            ui.TextInput(
                label="Notificar staff",
                custom_id="to_staff",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                value=str(extra.get("notify_user_to_staff") or _DEFAULT_EXTRA_MESSAGES["notify_user_to_staff"])[:800],
            ),
        ]
        super().__init__(title="Mensagens extras (notificacoes)", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "ExtraMessagesNotifyModal"}):
            updates = {
                "notify_staff_to_user": (inter.text_values.get("to_user") or "").strip(),
                "notify_user_to_staff": (inter.text_values.get("to_staff") or "").strip(),
            }
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ticket_extra_messages(ticket_id=self.ticket_id, updates=updates)
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Nao foi possivel salvar."))
            panel = await self.system.build_ticket_extra_messages_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class ExtraMessagesCallsModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        extra = cfg.get("mensagens_extras", {}) if isinstance(cfg.get("mensagens_extras"), dict) else {}

        components = [
            ui.TextInput(
                label="Solicitar call",
                custom_id="call_request",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                value=str(extra.get("call_request_message") or _DEFAULT_EXTRA_MESSAGES["call_request_message"])[:800],
            ),
            ui.TextInput(
                label="Call criada (canal)",
                custom_id="call_created_msg",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                value=str(extra.get("call_created_message") or _DEFAULT_EXTRA_MESSAGES["call_created_message"])[:800],
            ),
            ui.TextInput(
                label="Call criada (DM)",
                custom_id="call_created_dm",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                value=str(extra.get("call_created_dm") or _DEFAULT_EXTRA_MESSAGES["call_created_dm"])[:800],
            ),
        ]
        super().__init__(title="Mensagens extras (calls)", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "ExtraMessagesCallsModal"}):
            updates = {
                "call_request_message": (inter.text_values.get("call_request") or "").strip(),
                "call_created_message": (inter.text_values.get("call_created_msg") or "").strip(),
                "call_created_dm": (inter.text_values.get("call_created_dm") or "").strip(),
            }
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ticket_extra_messages(ticket_id=self.ticket_id, updates=updates)
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Nao foi possivel salvar."))
            panel = await self.system.build_ticket_extra_messages_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class ExtraMessagesGeneralModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, cfg: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        extra = cfg.get("mensagens_extras", {}) if isinstance(cfg.get("mensagens_extras"), dict) else {}

        components = [
            ui.TextInput(
                label="Transcript (DM)",
                custom_id="transcript_dm",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                value=str(extra.get("transcript_dm") or _DEFAULT_EXTRA_MESSAGES["transcript_dm"])[:800],
            ),
            ui.TextInput(
                label="Avaliacao (log)",
                custom_id="review_log",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                value=str(extra.get("review_log") or _DEFAULT_EXTRA_MESSAGES["review_log"])[:800],
            ),
            ui.TextInput(
                label="Nota interna",
                custom_id="note_added",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                value=str(extra.get("note_added") or _DEFAULT_EXTRA_MESSAGES["note_added"])[:800],
            ),
        ]
        super().__init__(title="Mensagens extras (outros)", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "ExtraMessagesGeneralModal"}):
            updates = {
                "transcript_dm": (inter.text_values.get("transcript_dm") or "").strip(),
                "review_log": (inter.text_values.get("review_log") or "").strip(),
                "note_added": (inter.text_values.get("note_added") or "").strip(),
            }
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_ticket_extra_messages(ticket_id=self.ticket_id, updates=updates)
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Nao foi possivel salvar."))
            panel = await self.system.build_ticket_extra_messages_panel(inter, self.ticket_id)
            await _v2_edit_original(inter, panel)
    
    
class CategoryFormModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, category_id: str, form_list: List[Dict[str, Any]]):
        self.system = system
        self.ticket_id = ticket_id
        self.category_id = category_id

        raw = json.dumps(form_list or [], ensure_ascii=True, indent=2)
        if len(raw) > 1900:
            raw = "[]"

        components = [
            ui.TextInput(
                label="Formulario (JSON)",
                custom_id="form",
                style=disnake.TextInputStyle.paragraph,
                max_length=1900,
                required=False,
                value=raw,
            )
        ]
        super().__init__(title="Formulario da Categoria", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "CategoryFormModal"}):
            raw = (inter.text_values.get("form") or "").strip()
            form_list: List[Dict[str, Any]] = []
            if raw:
                try:
                    payload = json.loads(raw)
                except Exception:
                    return await inter.response.send_message(
                        components=_error_components(inter, "JSON invalido."),
                        ephemeral=True,
                    )
                form_list = _normalize_form_questions(payload)
                if payload and not form_list:
                    return await inter.response.send_message(
                        components=_error_components(inter, "Nenhuma pergunta valida."),
                        ephemeral=True,
                    )
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_category_form(self.ticket_id, self.category_id, form_list)
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Nao foi possivel salvar."))
            panel = await self.system.build_category_overview(inter, self.ticket_id, self.category_id)
            await _v2_edit_original(inter, panel)
    
    
class CreateCategoryModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str):
        self.system = system
        self.ticket_id = ticket_id
        components = [
            ui.TextInput(label="Nome", custom_id="name", style=disnake.TextInputStyle.short, max_length=50),
            ui.TextInput(
                label="Pré-descrição (menu)",
                custom_id="pre",
                style=disnake.TextInputStyle.short,
                max_length=100,
                required=False,
            ),
            ui.TextInput(
                label="Descrição (no ticket)",
                custom_id="desc",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                required=False,
            ),
            ui.TextInput(
                label="Emoji (opcional)",
                custom_id="emoji",
                style=disnake.TextInputStyle.short,
                max_length=32,
                required=False,
            ),
        ]
        super().__init__(title="Criar Categoria", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "CreateCategoryModal"}):
            name = (inter.text_values.get("name") or "").strip()
            if not name:
                return await inter.response.send_message(components=_error_components(inter, "Nome inválido."), ephemeral=True)
    
            pre = (inter.text_values.get("pre") or "").strip() or None
            desc = (inter.text_values.get("desc") or "").strip() or None
            emoji = (inter.text_values.get("emoji") or "").strip()
            if emoji and not _CUSTOM_EMOJI_RE.fullmatch(emoji) and len(emoji) > 32:
                emoji = ""
    
            await _v2_edit_response(inter, _loading_components(inter, "Criando..."))
            cat_id = await self.system.create_category(ticket_id=self.ticket_id, name=name, pre_desc=pre, desc=desc, emoji=emoji or None)
            if not cat_id:
                return await _v2_edit_original(inter, _error_components(inter, "Não foi possível criar a categoria."))
    
            panel = await self.system.build_category_overview(inter, self.ticket_id, cat_id)
            await _v2_edit_original(inter, panel)
    
    
class EditCategoryModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", ticket_id: str, category_id: str, category_data: Dict[str, Any]):
        self.system = system
        self.ticket_id = ticket_id
        self.category_id = category_id

        components = [
            ui.TextInput(
                label="Nome",
                custom_id="name",
                style=disnake.TextInputStyle.short,
                max_length=50,
                value=str(category_data.get("nome", ""))[:50],
            ),
            ui.TextInput(
                label="Pré-descrição (menu)",
                custom_id="pre",
                style=disnake.TextInputStyle.short,
                max_length=100,
                required=False,
                value=str(category_data.get("pre_descricao") or "")[:100],
            ),
            ui.TextInput(
                label="Descrição (no ticket)",
                custom_id="desc",
                style=disnake.TextInputStyle.paragraph,
                max_length=800,
                required=False,
                value=str(category_data.get("descricao") or "")[:800],
            ),
            ui.TextInput(
                label="Emoji (opcional)",
                custom_id="emoji",
                style=disnake.TextInputStyle.short,
                max_length=32,
                required=False,
                value=str(category_data.get("emoji") or "")[:32],
            ),
        ]
        super().__init__(title="Editar Categoria", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "EditCategoryModal"}):
            name = (inter.text_values.get("name") or "").strip()
            if not name:
                return await inter.response.send_message(components=_error_components(inter, "Nome inválido."), ephemeral=True)
    
            pre = (inter.text_values.get("pre") or "").strip() or None
            desc = (inter.text_values.get("desc") or "").strip() or None
            emoji = (inter.text_values.get("emoji") or "").strip()
            if emoji and not _CUSTOM_EMOJI_RE.fullmatch(emoji) and len(emoji) > 32:
                emoji = ""
    
            await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
            ok = await self.system.update_category(
                ticket_id=self.ticket_id,
                category_id=self.category_id,
                name=name,
                pre_desc=pre,
                desc=desc,
                emoji=emoji or None,
            )
            if not ok:
                return await _v2_edit_original(inter, _error_components(inter, "Não foi possível salvar."))
    
            panel = await self.system.build_category_overview(inter, self.ticket_id, self.category_id)
            await _v2_edit_original(inter, panel)
    
    
class CloseTicketModal(disnake.ui.Modal):
    def __init__(self, system: "TicketSystem", open_id: str):
        self.system = system
        self.open_id = open_id
        components = [
            ui.TextInput(
                label="Motivo do fechamento",
                custom_id="reason",
                style=disnake.TextInputStyle.paragraph,
                required=False,
                max_length=400,
            )
        ]
        super().__init__(title="Fechar Ticket", components=components)

    async def callback(self, inter: disnake.ModalInteraction) -> None:
        with audit_context(inter=inter, source="panel.ticket", extra={"modal": "CloseTicketModal"}):
            reason = (inter.text_values.get("reason") or "").strip()
            await self.system.close_ticket_modal(inter, self.open_id, reason)
    
    
class TicketSystem(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        _ensure_dirs()
        self._db_lock = asyncio.Lock()
        self._open_lock = asyncio.Lock()
        self._open_tickets: Dict[str, Dict[str, Any]] = {}
        self._channel_to_open: Dict[int, str] = {}
        self._open_dirty = False

        self.bot.loop.create_task(self._load_open_tickets_file())
        self.flush_open_loop.start()
        self.autoclose_loop.start()

    def cog_unload(self) -> None:
        try:
            self.flush_open_loop.cancel()
        except Exception:
            pass
        try:
            self.autoclose_loop.cancel()
        except Exception:
            pass
        asyncio.create_task(self._save_open_tickets_file())

    def _support_role_id(self) -> Optional[int]:
        cargos = _read_json("Database/Server/cargos.json", {})
        role_id = cargos.get("suporte") if isinstance(cargos, dict) else None
        return _as_int(role_id)

    def _logs_channel_id(self) -> Optional[int]:
        canais = _read_json("Database/Server/canais.json", {})
        chan_id = canais.get("tickets") if isinstance(canais, dict) else None
        return _as_int(chan_id)

    def _is_admin(self, member: disnake.Member) -> bool:
        if tem_qualquer_permissao(member.id, _TICKET_ADMIN_SCOPES):
            return True
        try:
            return bool(member.guild_permissions.administrator)
        except Exception:
            return False

    def _has_any_role(self, member: disnake.Member, role_ids: List[str]) -> bool:
        ids = set(str(rid) for rid in role_ids if rid)
        for role in getattr(member, "roles", []):
            if str(role.id) in ids:
                return True
        return False

    def _is_staff(self, member: disnake.Member, cfg: Dict[str, Any]) -> bool:
        if self._is_admin(member):
            return True
        perm = cfg.get("permissoes", {}) if isinstance(cfg.get("permissoes"), dict) else {}
        staff_roles = perm.get("staff_roles", []) if isinstance(perm.get("staff_roles"), list) else []
        if staff_roles and self._has_any_role(member, [str(r) for r in staff_roles]):
            return True
        support_id = self._support_role_id()
        if support_id and self._has_any_role(member, [str(support_id)]):
            return True
        return False

    async def _load_ticket_db(self) -> Dict[str, Any]:
        async with self._db_lock:
            data = _read_json(_TICKET_DB_PATH, {})
            if not isinstance(data, dict):
                data = {}
            normalized: Dict[str, Any] = {}
            for tid, tdata in data.items():
                if isinstance(tdata, dict):
                    normalized[tid] = _normalize_ticket(tdata)
            if normalized != data:
                _write_json(_TICKET_DB_PATH, normalized)
            return normalized

    async def _save_ticket_db(self, data: Dict[str, Any]) -> None:
        async with self._db_lock:
            _write_json(_TICKET_DB_PATH, data)

    async def _load_open_tickets_file(self) -> None:
        async with self._open_lock:
            data = _read_json(_OPEN_DB_PATH, {})
            if not isinstance(data, dict):
                data = {}
            self._open_tickets = {}
            self._channel_to_open = {}

            now = time_mod.time()
            for open_id, record in data.items():
                if not isinstance(record, dict):
                    continue
                if "server" in record and isinstance(record.get("server"), dict):
                    server = record.get("server", {})
                    legacy = {
                        "ticketID": record.get("ticketID"),
                        "categoriaID": record.get("categoriaID"),
                        "guild_id": None,
                        "channel_id": _as_int(server.get("topicID")),
                        "message_id": None,
                        "user_id": _as_int(server.get("userID")),
                        "created_at": now,
                        "last_activity": now,
                        "warn_sent": False,
                        "claimed_by": None,
                        "closed_at": None,
                        "modo_criacao": "thread_privada",
                    }
                    record = legacy

                if not isinstance(record.get("ticketID"), str) or not isinstance(record.get("categoriaID"), str):
                    record["ticketID"] = str(record.get("ticketID") or "")
                    record["categoriaID"] = str(record.get("categoriaID") or "")
                cid = _as_int(record.get("channel_id"))
                uid = _as_int(record.get("user_id"))
                if not cid or not uid:
                    continue
                record.setdefault("guild_id", None)
                record.setdefault("message_id", None)
                record.setdefault("created_at", now)
                record.setdefault("last_activity", now)
                record.setdefault("warn_sent", False)
                record.setdefault("claimed_by", None)
                record.setdefault("closed_at", None)
                record.setdefault("modo_criacao", "thread_privada")

                self._open_tickets[str(open_id)] = record
                self._channel_to_open[int(cid)] = str(open_id)

            self._open_dirty = False

    async def _save_open_tickets_file(self) -> None:
        async with self._open_lock:
            data = dict(self._open_tickets)
            self._open_dirty = False
        _write_json(_OPEN_DB_PATH, data)

    def _mark_open_dirty(self) -> None:
        self._open_dirty = True

    async def _reload_open_cache(self) -> None:
        await self._load_open_tickets_file()

    @tasks.loop(seconds=5)
    async def flush_open_loop(self) -> None:
        async with self._open_lock:
            if not self._open_dirty:
                return
            self._open_dirty = False
        await self._save_open_tickets_file()

    async def _get_ticket(self, ticket_id: str) -> Optional[Dict[str, Any]]:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return None
        return ticket_data

    async def _get_category(self, ticket_id: str, category_id: str) -> Optional[Dict[str, Any]]:
        ticket_data = await self._get_ticket(ticket_id)
        if not ticket_data:
            return None
        cats = ticket_data.get("categorias", {})
        if not isinstance(cats, dict):
            return None
        cat = cats.get(category_id)
        if not isinstance(cat, dict):
            return None
        cat.setdefault("roles_permitidos", [])
        cat.setdefault("roles_mencionar", [])
        if not isinstance(cat.get("roles_permitidos"), list):
            cat["roles_permitidos"] = []
        if not isinstance(cat.get("roles_mencionar"), list):
            cat["roles_mencionar"] = []
        return cat

    async def create_ticket(
        self,
        *,
        name: str,
        description: Optional[str],
        banner: Optional[str],
        icon: Optional[str],
        hex_color: Optional[str],
    ) -> Optional[str]:
        db = await self._load_ticket_db()
        if len(db) >= 25:
            return None

        ticket_id = _gen_id()
        db[ticket_id] = _normalize_ticket(
            {
                "nome": name,
                "description": description,
                "categorias": {},
                "embed": {"hex": hex_color, "banner": banner, "icon": icon},
                "ids": [],
                "config": {},
            }
        )
        await self._save_ticket_db(db)
        return ticket_id

    async def update_ticket_meta(
        self,
        *,
        ticket_id: str,
        name: str,
        description: Optional[str],
        banner: Optional[str],
        icon: Optional[str],
        hex_color: Optional[str],
    ) -> bool:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return False

        ticket_data["nome"] = name
        ticket_data["description"] = description
        embed = ticket_data.get("embed")
        if not isinstance(embed, dict):
            embed = {}
        embed["banner"] = banner
        embed["icon"] = icon
        embed["hex"] = hex_color
        ticket_data["embed"] = embed
        db[ticket_id] = _normalize_ticket(ticket_data)
        await self._save_ticket_db(db)
        return True

    async def update_ticket_general_config(
        self,
        *,
        ticket_id: str,
        max_abertos: int,
        mention_suporte: bool,
        modo_selecao: str,
        modo_criacao: str,
        categoria_canais_id: Optional[int],
        thread_template: str,
    ) -> bool:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return False
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        cfg["max_abertos_por_usuario"] = max_abertos
        cfg["mention_suporte"] = bool(mention_suporte)
        cfg["modo_selecao"] = modo_selecao
        cfg["modo_criacao"] = modo_criacao
        cfg["categoria_canais_id"] = categoria_canais_id
        cfg["thread_template"] = thread_template
        ticket_data["config"] = cfg
        db[ticket_id] = ticket_data
        await self._save_ticket_db(db)
        return True

    async def update_ticket_category_parent(self, ticket_id: str, categoria_canais_id: Optional[int]) -> bool:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return False
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        cfg["categoria_canais_id"] = categoria_canais_id
        ticket_data["config"] = cfg
        db[ticket_id] = ticket_data
        await self._save_ticket_db(db)
        return True

    async def update_ticket_autoclose_config(
        self,
        *,
        ticket_id: str,
        enabled: bool,
        inactivity_minutes: int,
        warn_minutes: int,
        action: str,
    ) -> bool:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return False
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        ac = cfg.get("autoclose", {}) if isinstance(cfg.get("autoclose"), dict) else {}
        ac["ativado"] = bool(enabled)
        ac["inatividade_minutos"] = int(inactivity_minutes)
        ac["aviso_minutos"] = int(warn_minutes)
        ac["acao"] = action
        cfg["autoclose"] = ac
        ticket_data["config"] = cfg
        db[ticket_id] = _normalize_ticket(ticket_data)
        await self._save_ticket_db(db)
        return True

    async def update_ticket_message(self, *, ticket_id: str, key: str, value: Dict[str, Any]) -> bool:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return False
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        cfg[key] = value
        ticket_data["config"] = cfg
        db[ticket_id] = ticket_data
        await self._save_ticket_db(db)
        return True

    async def update_ticket_office_hours(
        self,
        *,
        ticket_id: str,
        enabled: bool,
        start_time: str,
        end_time: str,
        days_off: List[str],
        message: str,
    ) -> bool:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return False
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        horario = cfg.get("horario_atendimento", {}) if isinstance(cfg.get("horario_atendimento"), dict) else {}
        horario["ativado"] = bool(enabled)
        horario["inicio"] = start_time
        horario["fim"] = end_time
        horario["dias_folga"] = list(days_off)
        horario["mensagem"] = message
        cfg["horario_atendimento"] = horario
        ticket_data["config"] = cfg
        db[ticket_id] = ticket_data
        await self._save_ticket_db(db)
        return True

    async def update_ticket_verification(
        self,
        *,
        ticket_id: str,
        enabled: bool,
        role_id: Optional[int],
        message: str,
    ) -> bool:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return False
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        ver_cfg = cfg.get("verificacao", {}) if isinstance(cfg.get("verificacao"), dict) else {}
        ver_cfg["ativado"] = bool(enabled)
        ver_cfg["role_id"] = int(role_id) if role_id else None
        ver_cfg["mensagem"] = message
        cfg["verificacao"] = ver_cfg
        ticket_data["config"] = cfg
        db[ticket_id] = ticket_data
        await self._save_ticket_db(db)
        return True

    async def update_ticket_transcripts(
        self,
        *,
        ticket_id: str,
        send_on_close: bool,
        send_to_user: bool,
        send_to_logs: bool,
        limit: Optional[int],
    ) -> bool:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return False
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        trans_cfg = cfg.get("transcripts", {}) if isinstance(cfg.get("transcripts"), dict) else {}
        trans_cfg["send_on_close"] = bool(send_on_close)
        trans_cfg["send_to_user"] = bool(send_to_user)
        trans_cfg["send_to_logs"] = bool(send_to_logs)
        trans_cfg["limit"] = int(limit) if isinstance(limit, int) else None
        cfg["transcripts"] = trans_cfg
        ticket_data["config"] = cfg
        db[ticket_id] = ticket_data
        await self._save_ticket_db(db)
        return True

    async def update_ticket_ai_config(
        self,
        *,
        ticket_id: str,
        enabled: bool,
        prompt: str,
        use_context: bool,
        silence_on_staff: bool,
    ) -> bool:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return False
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        ai_cfg = cfg.get("ai", {}) if isinstance(cfg.get("ai"), dict) else {}
        ai_cfg["enabled"] = bool(enabled)
        ai_cfg["prompt"] = prompt
        ai_cfg["use_context"] = bool(use_context)
        ai_cfg["silence_on_staff"] = bool(silence_on_staff)
        cfg["ai"] = ai_cfg
        ticket_data["config"] = cfg
        db[ticket_id] = ticket_data
        await self._save_ticket_db(db)
        return True

    async def update_ticket_close_prefs(self, *, ticket_id: str, require_reason: bool) -> bool:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return False
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        close_cfg = cfg.get("fechamento", {}) if isinstance(cfg.get("fechamento"), dict) else {}
        close_cfg["motivo_obrigatorio"] = bool(require_reason)
        cfg["fechamento"] = close_cfg
        ticket_data["config"] = cfg
        db[ticket_id] = ticket_data
        await self._save_ticket_db(db)
        return True

    async def update_ticket_panels(
        self,
        *,
        ticket_id: str,
        disabled_staff: List[str],
        disabled_user: List[str],
    ) -> bool:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return False
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        att_cfg = cfg.get("painel_atendente", {}) if isinstance(cfg.get("painel_atendente"), dict) else {}
        user_cfg = cfg.get("painel_usuario", {}) if isinstance(cfg.get("painel_usuario"), dict) else {}
        att_cfg["botoes_desativados"] = list(disabled_staff)
        user_cfg["botoes_desativados"] = list(disabled_user)
        cfg["painel_atendente"] = att_cfg
        cfg["painel_usuario"] = user_cfg
        ticket_data["config"] = cfg
        db[ticket_id] = ticket_data
        await self._save_ticket_db(db)
        return True

    async def update_ticket_extra_messages(self, *, ticket_id: str, updates: Dict[str, str]) -> bool:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return False
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        extra = cfg.get("mensagens_extras", {}) if isinstance(cfg.get("mensagens_extras"), dict) else {}
        extra.update(updates)
        cfg["mensagens_extras"] = extra
        ticket_data["config"] = cfg
        db[ticket_id] = ticket_data
        await self._save_ticket_db(db)
        return True

    async def update_ai_api_config(self, payload: Dict[str, Any]) -> bool:
        try:
            _write_json("Database/Server/ai.json", payload)
            return True
        except Exception:
            return False

    async def create_category(self, *, ticket_id: str, name: str, pre_desc: Optional[str], desc: Optional[str], emoji: Optional[str]) -> Optional[str]:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return None
        ticket_data = _normalize_ticket(ticket_data)
        cats = ticket_data.get("categorias", {})
        if not isinstance(cats, dict):
            cats = {}
        if len(cats) >= 25:
            return None
        category_id = _gen_id()
        cats[category_id] = {
            "nome": name,
            "pre_descricao": pre_desc,
            "descricao": desc,
            "emoji": emoji,
            "roles_permitidos": [],
            "roles_mencionar": [],
            "roles_bloqueados": [],
            "formulario": [],
        }
        ticket_data["categorias"] = cats
        db[ticket_id] = ticket_data
        await self._save_ticket_db(db)
        return category_id

    async def update_category(
        self,
        *,
        ticket_id: str,
        category_id: str,
        name: str,
        pre_desc: Optional[str],
        desc: Optional[str],
        emoji: Optional[str],
    ) -> bool:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return False
        ticket_data = _normalize_ticket(ticket_data)
        cats = ticket_data.get("categorias", {})
        if not isinstance(cats, dict) or category_id not in cats:
            return False
        old = cats.get(category_id)
        if not isinstance(old, dict):
            old = {}
        cats[category_id] = {
            "nome": name,
            "pre_descricao": pre_desc,
            "descricao": desc,
            "emoji": emoji,
            "roles_permitidos": old.get("roles_permitidos", []) if isinstance(old.get("roles_permitidos"), list) else [],
            "roles_mencionar": old.get("roles_mencionar", []) if isinstance(old.get("roles_mencionar"), list) else [],
            "roles_bloqueados": old.get("roles_bloqueados", []) if isinstance(old.get("roles_bloqueados"), list) else [],
            "formulario": old.get("formulario", []) if isinstance(old.get("formulario"), list) else [],
        }
        ticket_data["categorias"] = cats
        db[ticket_id] = ticket_data
        await self._save_ticket_db(db)
        return True

    async def delete_category(self, inter: disnake.MessageInteraction, ticket_id: str, category_id: str) -> None:
        if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)

        await _v2_edit_response(inter, _loading_components(inter, "Apagando..."))
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return await _v2_edit_original(inter, _error_components(inter, "Ticket não encontrado."))
        ticket_data = _normalize_ticket(ticket_data)
        cats = ticket_data.get("categorias", {})
        if not isinstance(cats, dict) or category_id not in cats:
            return await _v2_edit_original(inter, _error_components(inter, "Categoria não encontrada."))

        del cats[category_id]
        ticket_data["categorias"] = cats
        db[ticket_id] = ticket_data
        await self._save_ticket_db(db)

        panel = await self.build_categories_panel(inter, ticket_id)
        await _v2_edit_original(inter, panel)

    async def request_delete_ticket(self, inter: disnake.MessageInteraction, ticket_id: str) -> None:
        if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)

        ticket_data = await self._get_ticket(ticket_id)
        if not ticket_data:
            return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)

        name = str(ticket_data.get("nome", "Ticket"))
        text = (
            f"{apagar} **Confirmação**\n"  # noqa: F403
            f"-# Você tem certeza que deseja apagar o ticket **{name}**?\n"
            "-# Essa ação remove categorias e configurações desse ticket."
        )

        panel = [
            ui.Container(
                _section_with_thumb(text, inter),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(
                        label="Apagar",
                        emoji=apagar,  # noqa: F403
                        custom_id=f"ConfirmarApagarTicket_{ticket_id}",
                        style=disnake.ButtonStyle.danger,
                    ),
                    ui.Button(
                        label="Cancelar",
                        emoji=voltar,  # noqa: F403
                        custom_id=f"GerenciarTicket_{ticket_id}",
                        style=disnake.ButtonStyle.secondary,
                    ),
                ),
            )
        ]
        await _v2_edit_response(inter, panel)

    async def confirm_delete_ticket(self, inter: disnake.MessageInteraction, ticket_id: str) -> None:
        if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)

        await _v2_edit_response(inter, _loading_components(inter, "Apagando..."))
        db = await self._load_ticket_db()
        if ticket_id in db:
            del db[ticket_id]
            await self._save_ticket_db(db)
        panel = await self.build_admin_home(inter)
        await _v2_edit_original(inter, panel)

    async def update_ticket_permissions(self, ticket_id: str, *, staff_roles: List[int], allow_user_close: bool) -> bool:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return False
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        perm = cfg.get("permissoes", {}) if isinstance(cfg.get("permissoes"), dict) else {}
        perm["staff_roles"] = [int(r) for r in staff_roles]
        perm["permitir_usuario_fechar"] = bool(allow_user_close)
        cfg["permissoes"] = perm
        ticket_data["config"] = cfg
        db[ticket_id] = ticket_data
        await self._save_ticket_db(db)
        return True

    async def update_category_roles(
        self,
        ticket_id: str,
        category_id: str,
        *,
        allowed_roles: Optional[List[int]] = None,
        mention_roles: Optional[List[int]] = None,
        blocked_roles: Optional[List[int]] = None,
    ) -> bool:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return False
        ticket_data = _normalize_ticket(ticket_data)
        cats = ticket_data.get("categorias", {})
        if not isinstance(cats, dict) or category_id not in cats:
            return False
        cat = cats.get(category_id)
        if not isinstance(cat, dict):
            return False

        if allowed_roles is not None:
            cat["roles_permitidos"] = [int(r) for r in allowed_roles]
        if mention_roles is not None:
            cat["roles_mencionar"] = [int(r) for r in mention_roles]
        if blocked_roles is not None:
            cat["roles_bloqueados"] = [int(r) for r in blocked_roles]
        cats[category_id] = cat
        ticket_data["categorias"] = cats
        db[ticket_id] = ticket_data
        await self._save_ticket_db(db)
        return True

    async def update_category_form(self, ticket_id: str, category_id: str, form_list: List[Dict[str, Any]]) -> bool:
        db = await self._load_ticket_db()
        ticket_data = db.get(ticket_id)
        if not isinstance(ticket_data, dict):
            return False
        ticket_data = _normalize_ticket(ticket_data)
        cats = ticket_data.get("categorias", {})
        if not isinstance(cats, dict) or category_id not in cats:
            return False
        cat = cats.get(category_id)
        if not isinstance(cat, dict):
            return False
        cat["formulario"] = list(form_list)
        cats[category_id] = cat
        ticket_data["categorias"] = cats
        db[ticket_id] = ticket_data
        await self._save_ticket_db(db)
        return True

    async def _template_values(
        self,
        *,
        guild: disnake.Guild,
        ticket: Dict[str, Any],
        categoria: Dict[str, Any],
        user_id: int,
        motivo: str = "",
        fechado_por: Optional[disnake.Member] = None,
    ) -> Dict[str, Any]:
        base = {
            "usuario": f"<@{user_id}>",
            "usuario_nome": "",
            "categoria": categoria.get("nome", "Categoria"),
            "ticket": ticket.get("nome", "Ticket"),
            "servidor": guild.name,
            "id": user_id,
            "motivo": motivo,
            "fechado_por": (fechado_por.mention if fechado_por else "Sistema"),
        }
        member = guild.get_member(user_id)
        if member:
            base["usuario_nome"] = member.name
        return base

    def build_public_ticket_message(self, *, guild: disnake.Guild, ticket_id: str, ticket: Dict[str, Any]) -> List[ui.UIComponent]:
        ticket = _normalize_ticket(ticket)
        cfg = ticket.get("config", {})
        msg = cfg.get("mensagem_publica", {})
        embed = ticket.get("embed", {}) if isinstance(ticket.get("embed"), dict) else {}
        hex_color = embed.get("hex")
        icon_url = str(embed.get("icon") or "").strip()
        banner_url = str(embed.get("banner") or "").strip()

        title = str(msg.get("titulo") or _DEFAULT_PUBLIC_MESSAGE["titulo"])
        subtitle = str(msg.get("subtitulo") or _DEFAULT_PUBLIC_MESSAGE["subtitulo"])
        footer = str(msg.get("rodape") or "").strip()

        cats = ticket.get("categorias", {}) if isinstance(ticket.get("categorias"), dict) else {}
        items: List[Tuple[str, Dict[str, Any]]] = []
        for cid, cdata in cats.items():
            if isinstance(cdata, dict):
                items.append((cid, cdata))

        lines: List[str] = []
        for cid, cdata in items[:24]:
            emoji = _pick_custom_emoji(cdata.get("emoji"), diretorio)  # noqa: F403
            pre = cdata.get("pre_descricao") or "Sem descrição"
            lines.append(f"{emoji} **{cdata.get('nome','Categoria')}**\n-# {pre}")
        if not lines:
            lines.append(f"{negativo} `Nenhuma categoria cadastrada`")  # noqa: F403

        text = f"**{title}**\n-# {subtitle}\n\n" + "\n\n".join(lines)
        if footer:
            text += f"\n\n-# {footer}"

        mode = cfg.get("modo_selecao", "dropdown")
        components_body: List[ui.UIComponent] = []

        if banner_url:
            components_body.append(ui.MediaGallery(disnake.MediaGalleryItem(banner_url)))
            components_body.append(ui.Separator())

        components_body.append(_section_with_thumb(text, guild, thumb_url=icon_url))
        components_body.append(ui.Separator())

        if mode == "botoes":
            buttons: List[ui.Button] = []
            for cid, cdata in items[:20]:
                emoji = _pick_custom_emoji(cdata.get("emoji"), diretorio)  # noqa: F403
                buttons.append(
                    ui.Button(
                        label=str(cdata.get("nome", "Categoria"))[:80],
                        emoji=emoji,
                        custom_id=f"AbrirTicketCategoria_{ticket_id}_{cid}",
                        style=disnake.ButtonStyle.primary,
                    )
                )
            if not buttons:
                buttons.append(
                    ui.Button(
                        label="Sem categorias",
                        emoji=negativo,  # noqa: F403
                        custom_id="__noop__",
                        style=disnake.ButtonStyle.secondary,
                        disabled=True,
                    )
                )
            for i in range(0, len(buttons), 5):
                components_body.append(ui.ActionRow(*buttons[i : i + 5]))
        else:
            options: List[disnake.SelectOption] = []
            for cid, cdata in items[:25]:
                emoji = _pick_custom_emoji(cdata.get("emoji"), diretorio)  # noqa: F403
                pre = str(cdata.get("pre_descricao") or "Abrir categoria")[:100]
                options.append(
                    disnake.SelectOption(
                        label=str(cdata.get("nome", "Categoria"))[:100],
                        value=cid,
                        description=pre,
                        emoji=emoji,
                    )
                )
            if not options:
                options.append(
                    disnake.SelectOption(
                        label="Nenhuma categoria disponível",
                        value="__none__",
                        emoji=negativo,  # noqa: F403
                    )
                )
            select = ui.StringSelect(
                custom_id=f"AbrirCategoriaDropdown_{ticket_id}",
                placeholder="Selecione uma categoria",
                options=options,
                min_values=1,
                max_values=1,
                disabled=len(items) == 0,
            )
            components_body.append(ui.ActionRow(select))

        return [
            ui.Container(
                *components_body,
            )
        ]

    async def build_admin_home(self, inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = await self._load_ticket_db()
        open_count = len(self._open_tickets)

        header = (
            f"**Gerenciar Tickets**\n"
            f"-# Painel avançado (UI v2) com permissões, mensagens, auto-close e sincronização."
        )

        stats = (
            f"{ticket} **Tickets cadastrados:** `{len(db)}`\n"  # noqa: F403
            f"{canal} **Tickets abertos (cache):** `{open_count}`"  # noqa: F403
        )

        options: List[disnake.SelectOption] = []
        for tid, tdata in db.items():
            if not isinstance(tdata, dict):
                continue
            cats = tdata.get("categorias", {}) if isinstance(tdata.get("categorias"), dict) else {}
            options.append(
                disnake.SelectOption(
                    value=tid,
                    label=str(tdata.get("nome", "Ticket"))[:100],
                    description=f"Categorias: {len(cats)}",
                    emoji=config2,  # noqa: F403
                )
            )
        if not options:
            options.append(
                disnake.SelectOption(
                    label="Nenhum ticket disponível",
                    value="__none__",
                    emoji=negativo,  # noqa: F403
                )
            )

        select = ui.StringSelect(
            custom_id="GerenciarTicket",
            placeholder="Selecionar ticket para gerenciar",
            options=options,
            min_values=1,
            max_values=1,
            disabled=len(db) == 0,
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(stats),
                ui.Separator(),
                ui.ActionRow(select),
            ui.ActionRow(
                ui.Button(label="Criar ticket", emoji=mais2, custom_id="CriarTicket", style=disnake.ButtonStyle.success),  # noqa: F403
                ui.Button(label="Recarregar abertos", emoji=reload, custom_id="RecarregarPainelTickets", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ui.Button(label="Voltar", emoji=voltar, custom_id="PainelInicial", style=disnake.ButtonStyle.secondary),  # noqa: F403
            ),
        )
    ]

    async def build_ticket_overview(self, inter: disnake.MessageInteraction, ticket_id: str) -> List[ui.UIComponent]:
        ticket_data = await self._get_ticket(ticket_id)
        if not ticket_data:
            return _error_components(inter, "Ticket não encontrado.")
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        embed = ticket_data.get("embed", {}) if isinstance(ticket_data.get("embed"), dict) else {}
        cats = ticket_data.get("categorias", {}) if isinstance(ticket_data.get("categorias"), dict) else {}

        icon_url = str(embed.get("icon") or "").strip()
        banner_url = str(embed.get("banner") or "").strip()
        hex_color = embed.get("hex")

        name = str(ticket_data.get("nome", "Ticket"))
        desc = _format_optional_text(ticket_data.get("description"), "Sem descrição")

        modo_selecao = cfg.get("modo_selecao", "dropdown")
        modo_criacao = cfg.get("modo_criacao", "thread_privada")
        max_open = cfg.get("max_abertos_por_usuario", 1)
        mention_support = cfg.get("mention_suporte", True)

        body = (
            f"{mensagem} **Descrição**\n{desc}\n\n"  # noqa: F403
            f"{embedE} **Aparência**\n"  # noqa: F403
            f"-# Ícone: {_format_optional_text(icon_url, 'Não definido')}\n"
            f"-# Banner: {_format_optional_text(banner_url, 'Não definido')}\n"
            f"-# Hex: {_format_optional_text(hex_color, 'Não definido')}\n\n"
            f"{diretorio} **Categorias:** `{len(cats)}`\n"  # noqa: F403
            f"{config3} **Fluxo**\n"  # noqa: F403
            f"-# Seleção: `{modo_selecao}` • Criação: `{modo_criacao}`\n"
            f"-# Limite por usuário: `{max_open}` • Mencionar suporte: `{'Sim' if mention_support else 'Não'}`"
        )

        children: List[ui.UIComponent] = [
            _section_with_thumb(f"**Gerenciar Ticket**\n-# {name}", inter, thumb_url=icon_url),
            ui.Separator(),
            ui.TextDisplay(body),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(label="Editar", emoji=editar, custom_id=f"EditarTicket_{ticket_id}", style=disnake.ButtonStyle.primary),  # noqa: F403
                ui.Button(label="Configurar", emoji=config2, custom_id=f"ConfigTicket_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ui.Button(label="Categorias", emoji=diretorio, custom_id=f"CategoriasTicket_{ticket_id}", style=disnake.ButtonStyle.success),  # noqa: F403
                ui.Button(label="Apagar", emoji=apagar, custom_id=f"ApagarTicket_{ticket_id}", style=disnake.ButtonStyle.danger),  # noqa: F403
            ),
            ui.ActionRow(
                ui.Button(label="Preview", emoji=embedE, custom_id=f"PreviewTicket_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ui.Button(label="Enviar", emoji=arrow, custom_id=f"EnviarTicket_{ticket_id}", style=disnake.ButtonStyle.primary),  # noqa: F403
                ui.Button(label="Sincronizar", emoji=reload, custom_id=f"SincronizarTicket_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ui.Button(label="Voltar", emoji=voltar, custom_id="GerenciarPainelTicket", style=disnake.ButtonStyle.secondary),  # noqa: F403
            ),
        ]

        if banner_url:
            children.insert(1, ui.MediaGallery(disnake.MediaGalleryItem(banner_url)))
            children.insert(2, ui.Separator())

        return [ui.Container(*children)]

    async def build_ticket_config_panel(self, inter: disnake.MessageInteraction, ticket_id: str) -> List[ui.UIComponent]:
        ticket_data = await self._get_ticket(ticket_id)
        if not ticket_data:
            return _error_components(inter, "Ticket não encontrado.")
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        perm = cfg.get("permissoes", {})
        ac = cfg.get("autoclose", {})

        placeholders = "`{usuario}` `{usuario_nome}` `{categoria}` `{ticket}` `{servidor}` `{id}` `{motivo}` `{fechado_por}`"

        summary = (
            f"{config3} **Geral**\n"  # noqa: F403
            f"-# Limite por usuário: `{cfg.get('max_abertos_por_usuario', 1)}`\n"
            f"-# Seleção: `{cfg.get('modo_selecao', 'dropdown')}` • Criação: `{cfg.get('modo_criacao', 'thread_privada')}`\n"
            f"-# Mencionar suporte: `{'Sim' if cfg.get('mention_suporte', True) else 'Não'}`\n"
            f"-# Categoria de canais: `{cfg.get('categoria_canais_id') or 'auto'}`\n"
            f"-# Template: `{cfg.get('thread_template', '{categoria}・{usuario}・{id}')}`\n\n"
            f"{config2} **Permissões**\n"  # noqa: F403
            f"-# Staff roles: `{len(perm.get('staff_roles', []) if isinstance(perm, dict) else [])}`\n"
            f"-# Usuário pode fechar: `{'Sim' if perm.get('permitir_usuario_fechar', True) else 'Não'}`\n\n"
            f"{clock} **Auto-close**\n"  # noqa: F403
            f"-# Ativado: `{'Sim' if ac.get('ativado', False) else 'Não'}`\n"
            f"-# Inatividade: `{ac.get('inatividade_minutos', 1440)}` min • Aviso: `{ac.get('aviso_minutos', 60)}` min\n"
            f"-# Ação: `{ac.get('acao', 'arquivar')}`\n\n"
            f"{mensagem} **Placeholders:** {placeholders}"  # noqa: F403
        )

        return [
            ui.Container(
                _section_with_thumb(f"**Configurações**\n-# Ticket: **{ticket_data.get('nome','Ticket')}**", inter),
                ui.Separator(),
                ui.TextDisplay(summary),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(label="Geral", emoji=config2, custom_id=f"EditarConfigGeral_{ticket_id}", style=disnake.ButtonStyle.primary),  # noqa: F403
                    ui.Button(label="Permissões", emoji=users, custom_id=f"PermissoesTicket_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Mensagens", emoji=mensagem, custom_id=f"MensagensTicket_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Auto-close", emoji=clock, custom_id=f"EditarAutoClose_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Categoria", emoji=canal, custom_id=f"CategoriaTicket_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
                ui.ActionRow(
                    ui.Button(label="Avancado", emoji=config3, custom_id=f"ConfigTicketAvancado_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Voltar", emoji=voltar, custom_id=f"GerenciarTicket_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
            )
        ]

    async def build_ticket_advanced_panel(self, inter: disnake.MessageInteraction, ticket_id: str) -> List[ui.UIComponent]:
        ticket_data = await self._get_ticket(ticket_id)
        if not ticket_data:
            return _error_components(inter, "Ticket nao encontrado.")
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})

        horario = cfg.get("horario_atendimento", {}) if isinstance(cfg.get("horario_atendimento"), dict) else {}
        ver_cfg = cfg.get("verificacao", {}) if isinstance(cfg.get("verificacao"), dict) else {}
        trans_cfg = cfg.get("transcripts", {}) if isinstance(cfg.get("transcripts"), dict) else {}
        ai_cfg = cfg.get("ai", {}) if isinstance(cfg.get("ai"), dict) else {}
        close_cfg = cfg.get("fechamento", {}) if isinstance(cfg.get("fechamento"), dict) else {}
        painel_att = cfg.get("painel_atendente", {}) if isinstance(cfg.get("painel_atendente"), dict) else {}
        painel_user = cfg.get("painel_usuario", {}) if isinstance(cfg.get("painel_usuario"), dict) else {}

        horario_start = str(horario.get("inicio") or "--:--")
        horario_end = str(horario.get("fim") or "--:--")
        dias_folga = ", ".join(horario.get("dias_folga", []) if isinstance(horario.get("dias_folga"), list) else []) or "Nenhum"
        ver_role_id = _as_int(ver_cfg.get("role_id")) if ver_cfg.get("role_id") else None
        ver_role_text = f"<@&{ver_role_id}>" if ver_role_id else "auto"
        trans_limit = trans_cfg.get("limit")
        trans_limit_text = str(trans_limit) if trans_limit else "auto"
        att_disabled = painel_att.get("botoes_desativados", []) if isinstance(painel_att.get("botoes_desativados"), list) else []
        user_disabled = painel_user.get("botoes_desativados", []) if isinstance(painel_user.get("botoes_desativados"), list) else []

        summary = (
            f"{clock} **Horario**\n"  # noqa: F403
            f"-# Ativado: `{'Sim' if horario.get('ativado', False) else 'Nao'}` | {horario_start} - {horario_end}\n"
            f"-# Folgas: `{dias_folga}`\n\n"
            f"{safety} **Verificacao**\n"  # noqa: F403
            f"-# Ativado: `{'Sim' if ver_cfg.get('ativado', False) else 'Nao'}` | Cargo: {ver_role_text}\n\n"
            f"{recibo} **Transcripts**\n"  # noqa: F403
            f"-# Enviar: `{'Sim' if trans_cfg.get('send_on_close', False) else 'Nao'}` | Usuario: `{'Sim' if trans_cfg.get('send_to_user', False) else 'Nao'}` | Logs: `{'Sim' if trans_cfg.get('send_to_logs', False) else 'Nao'}`\n"
            f"-# Limite: `{trans_limit_text}`\n\n"
            f"{config2} **IA**\n"  # noqa: F403
            f"-# Ativado: `{'Sim' if ai_cfg.get('enabled', False) else 'Nao'}` | Contexto: `{'Sim' if ai_cfg.get('use_context', False) else 'Nao'}` | Silenciar staff: `{'Sim' if ai_cfg.get('silence_on_staff', True) else 'Nao'}`\n\n"
            f"{users} **Paineis**\n"  # noqa: F403
            f"-# Atendente desativados: `{len(att_disabled)}` | Usuario desativados: `{len(user_disabled)}`\n\n"
            f"{apagar} **Fechamento**\n"  # noqa: F403
            f"-# Motivo obrigatorio: `{'Sim' if close_cfg.get('motivo_obrigatorio', False) else 'Nao'}`"
        )

        close_required = bool(close_cfg.get("motivo_obrigatorio", False))
        close_style = disnake.ButtonStyle.success if close_required else disnake.ButtonStyle.secondary

        return [
            ui.Container(
                _section_with_thumb(f"**Config Avancada**\n-# Ticket: **{ticket_data.get('nome','Ticket')}**", inter),
                ui.Separator(),
                ui.TextDisplay(summary),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(label="Horario", emoji=clock, custom_id=f"TicketHorario_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Verificacao", emoji=safety, custom_id=f"TicketVerificacao_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Transcripts", emoji=recibo, custom_id=f"TicketTranscripts_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="IA", emoji=config2, custom_id=f"TicketIA_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="API IA", emoji=config3, custom_id=f"TicketIAApi_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
                ui.ActionRow(
                    ui.Button(label="Paineis", emoji=users, custom_id=f"TicketPaineis_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Mensagens extras", emoji=mensagem, custom_id=f"TicketMensagensExtras_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Motivo obrigatorio", emoji=apagar, custom_id=f"TicketFechamento_{ticket_id}", style=close_style),  # noqa: F403
                    ui.Button(label="Voltar", emoji=voltar, custom_id=f"ConfigTicket_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
            )
        ]

    async def build_ticket_panels_panel(self, inter: disnake.MessageInteraction, ticket_id: str) -> List[ui.UIComponent]:
        ticket_data = await self._get_ticket(ticket_id)
        if not ticket_data:
            return _error_components(inter, "Ticket nao encontrado.")
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        att_cfg = cfg.get("painel_atendente", {}) if isinstance(cfg.get("painel_atendente"), dict) else {}
        user_cfg = cfg.get("painel_usuario", {}) if isinstance(cfg.get("painel_usuario"), dict) else {}

        att_disabled = att_cfg.get("botoes_desativados", []) if isinstance(att_cfg.get("botoes_desativados"), list) else []
        user_disabled = user_cfg.get("botoes_desativados", []) if isinstance(user_cfg.get("botoes_desativados"), list) else []

        try:
            from Functions.Tickets import panels as ticket_panels
            staff_map = ticket_panels.TEAM_BUTTONS
            user_map = ticket_panels.MEMBER_BUTTONS
        except Exception:
            staff_map = {}
            user_map = {}

        def _format_disabled(keys: List[str], mapping: Dict[str, Dict[str, Any]]) -> str:
            labels = []
            for key in keys:
                label = str(mapping.get(key, {}).get("label") or key)
                if label:
                    labels.append(label)
            if not labels:
                return f"{negativo} `Nenhum`"  # noqa: F403
            return ", ".join(labels[:10])

        staff_text = _format_disabled(att_disabled, staff_map)
        user_text = _format_disabled(user_disabled, user_map)

        staff_options = [
            disnake.SelectOption(label=str(data.get("label") or key)[:100], value=str(key))
            for key, data in staff_map.items()
        ]
        user_options = [
            disnake.SelectOption(label=str(data.get("label") or key)[:100], value=str(key))
            for key, data in user_map.items()
        ]

        staff_select = ui.StringSelect(
            custom_id=f"SalvarPaineisTicket_{ticket_id}_staff",
            placeholder="Selecione botoes desativados (atendente)",
            options=staff_options or [disnake.SelectOption(label="Nenhuma opcao", value="__none__")],
            min_values=0,
            max_values=min(25, len(staff_options)) if staff_options else 1,
            disabled=len(staff_options) == 0,
        )
        user_select = ui.StringSelect(
            custom_id=f"SalvarPaineisTicket_{ticket_id}_user",
            placeholder="Selecione botoes desativados (usuario)",
            options=user_options or [disnake.SelectOption(label="Nenhuma opcao", value="__none__")],
            min_values=0,
            max_values=min(25, len(user_options)) if user_options else 1,
            disabled=len(user_options) == 0,
        )

        summary = (
            f"{users} **Atendente desativados**\n{staff_text}\n\n"  # noqa: F403
            f"{user} **Usuario desativados**\n{user_text}"  # noqa: F403
        )

        return [
            ui.Container(
                _section_with_thumb(f"**Configurar Paineis**\n-# Ticket: **{ticket_data.get('nome','Ticket')}**", inter),
                ui.Separator(),
                ui.TextDisplay(summary),
                ui.Separator(),
                ui.ActionRow(staff_select),
                ui.ActionRow(user_select),
                ui.ActionRow(
                    ui.Button(label="Voltar", emoji=voltar, custom_id=f"PainelTicketAvancado_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
            )
        ]

    async def build_ticket_extra_messages_panel(self, inter: disnake.MessageInteraction, ticket_id: str) -> List[ui.UIComponent]:
        ticket_data = await self._get_ticket(ticket_id)
        if not ticket_data:
            return _error_components(inter, "Ticket nao encontrado.")
        ticket_data = _normalize_ticket(ticket_data)

        placeholders = "`{autor_mention}` `{autor_name}` `{alvo_mention}` `{alvo_name}` `{user_mention}` `{user_name}` `{old_owner_mention}` `{new_owner_mention}` `{channel_name}` `{guild_name}` `{invite_url}` `{rating}`"
        summary = (
            f"{mensagem} **Mensagens extras**\n"  # noqa: F403
            "-# Configure textos usados em adicionar/remover, transferencias, notificacoes, calls e transcript.\n\n"
            f"{config2} **Placeholders:** {placeholders}"  # noqa: F403
        )

        return [
            ui.Container(
                _section_with_thumb(f"**Mensagens Extras**\n-# Ticket: **{ticket_data.get('nome','Ticket')}**", inter),
                ui.Separator(),
                ui.TextDisplay(summary),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(label="Usuarios", emoji=users, custom_id=f"EditarMensagensExtrasUsers_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Notificacoes", emoji=sino, custom_id=f"EditarMensagensExtrasNotify_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Calls", emoji=canal, custom_id=f"EditarMensagensExtrasCalls_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
                ui.ActionRow(
                    ui.Button(label="Outros", emoji=mensagem, custom_id=f"EditarMensagensExtras_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Voltar", emoji=voltar, custom_id=f"PainelTicketAvancado_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
            )
        ]

    def build_category_channel_panel(
        self,
        inter: disnake.MessageInteraction,
        ticket_id: str,
        cfg: Dict[str, Any],
    ) -> List[ui.UIComponent]:
        cfg = cfg if isinstance(cfg, dict) else {}
        current = cfg.get("categoria_canais_id")
        current_text = f"<#{current}>" if current else f"{negativo} `auto`"  # noqa: F403

        select = ui.ChannelSelect(
            custom_id=f"SelecionarCategoriaTicket_{ticket_id}",
            channel_types=[disnake.ChannelType.category],
            placeholder="Selecione a categoria onde criar canais (modo canal_privado)",
            min_values=1,
            max_values=1,
        )

        return [
            ui.Container(
                _section_with_thumb(
                    f"**Categoria de Canais**\n-# Atual: {current_text}\n-# Em `auto`, o bot tenta usar a categoria do canal atual.",
                    inter,
                ),
                ui.Separator(),
                ui.ActionRow(select),
                ui.ActionRow(
                    ui.Button(
                        label="Usar AUTO (limpar)",
                        emoji=apagar,  # noqa: F403
                        custom_id=f"LimparCategoriaTicket_{ticket_id}",
                        style=disnake.ButtonStyle.danger,
                    ),
                    ui.Button(
                        label="Voltar",
                        emoji=voltar,  # noqa: F403
                        custom_id=f"ConfigTicket_{ticket_id}",
                        style=disnake.ButtonStyle.secondary,
                    ),
                ),
            )
        ]

    async def build_ticket_messages_panel(self, inter: disnake.MessageInteraction, ticket_id: str) -> List[ui.UIComponent]:
        ticket_data = await self._get_ticket(ticket_id)
        if not ticket_data:
            return _error_components(inter, "Ticket não encontrado.")
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        pub = cfg.get("mensagem_publica", {})
        ab = cfg.get("mensagem_abertura", {})
        logs = cfg.get("mensagem_logs", {})
        rem = cfg.get("mensagem_lembrete", {})
        clo = cfg.get("mensagem_fechamento", {})
        clolog = cfg.get("mensagem_fechamento_logs", {})
        acwarn = cfg.get("mensagem_autoclose_aviso", {})

        summary = (
            f"{mensagem} **Pública**\n"  # noqa: F403
            f"-# `{pub.get('titulo','')}`\n\n"
            f"{mensagem} **Abertura**\n"  # noqa: F403
            f"-# `{ab.get('titulo','')}`\n\n"
            f"{mensagem} **Logs (Abertura)**\n"  # noqa: F403
            f"-# `{logs.get('titulo','')}`\n\n"
            f"{mensagem} **Lembrete (DM)**\n"  # noqa: F403
            f"-# `{rem.get('titulo','')}`\n\n"
            f"{mensagem} **Fechamento (DM)**\n"  # noqa: F403
            f"-# `{clo.get('titulo','')}`\n\n"
            f"{mensagem} **Logs (Fechamento)**\n"  # noqa: F403
            f"-# `{clolog.get('titulo','')}`\n\n"
            f"{mensagem} **Auto-close (Aviso)**\n"  # noqa: F403
            f"-# `{acwarn.get('titulo','')}`"
        )

        return [
            ui.Container(
                _section_with_thumb(f"**Mensagens**\n-# Ticket: **{ticket_data.get('nome','Ticket')}**", inter),
                ui.Separator(),
                ui.TextDisplay(summary),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(label="Pública", emoji=mensagem, custom_id=f"EditarMsgPublica_{ticket_id}", style=disnake.ButtonStyle.primary),  # noqa: F403
                    ui.Button(label="Abertura", emoji=mensagem, custom_id=f"EditarMsgAbertura_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Logs abertura", emoji=mensagem, custom_id=f"EditarMsgLogs_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
                ui.ActionRow(
                    ui.Button(label="Lembrete", emoji=clock, custom_id=f"EditarMsgLembrete_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Fechamento", emoji=apagar, custom_id=f"EditarMsgFechamento_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Logs fechamento", emoji=mensagem, custom_id=f"EditarMsgFechamentoLogs_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
                ui.ActionRow(
                    ui.Button(label="Auto-close aviso", emoji=clock, custom_id=f"EditarMsgAutoClose_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Extras", emoji=config2, custom_id=f"TicketMensagensExtras_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Voltar", emoji=voltar, custom_id=f"ConfigTicket_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
            )
        ]

    async def build_ticket_permissions_panel(self, inter: disnake.MessageInteraction, ticket_id: str) -> List[ui.UIComponent]:
        ticket_data = await self._get_ticket(ticket_id)
        if not ticket_data:
            return _error_components(inter, "Ticket não encontrado.")
        ticket_data = _normalize_ticket(ticket_data)
        cfg = ticket_data.get("config", {})
        perm = cfg.get("permissoes", {})

        staff_roles = perm.get("staff_roles", []) if isinstance(perm, dict) else []
        allow_user_close = bool(perm.get("permitir_usuario_fechar", True)) if isinstance(perm, dict) else True

        staff_mentions = " ".join(f"<@&{rid}>" for rid in staff_roles[:10]) if staff_roles else f"{negativo} `Nenhum`"  # noqa: F403
        text = (
            f"{users} **Staff roles**\n{staff_mentions}\n\n"  # noqa: F403
            f"{config2} **Usuário pode fechar**: `{'Sim' if allow_user_close else 'Não'}`\n"  # noqa: F403
            "-# Staff roles podem lembrar/assumir/fechar tickets.\n"
            "-# Admin sempre tem acesso."
        )

        role_select = ui.RoleSelect(
            custom_id=f"PermStaffRoles_{ticket_id}",
            placeholder="Selecionar staff roles",
            min_values=0,
            max_values=10,
        )

        return [
            ui.Container(
                _section_with_thumb(f"**Permissões**\n-# Ticket: **{ticket_data.get('nome','Ticket')}**", inter),
                ui.Separator(),
                ui.TextDisplay(text),
                ui.Separator(),
                ui.ActionRow(role_select),
                ui.ActionRow(
                    ui.Button(
                        label=("Bloquear usuário fechar" if allow_user_close else "Permitir usuário fechar"),
                        emoji=users,  # noqa: F403
                        custom_id=f"ToggleUserClose_{ticket_id}",
                        style=disnake.ButtonStyle.primary,
                    ),
                    ui.Button(
                        label="Limpar staff roles",
                        emoji=apagar,  # noqa: F403
                        custom_id=f"ClearStaffRoles_{ticket_id}",
                        style=disnake.ButtonStyle.danger,
                    ),
                    ui.Button(
                        label="Voltar",
                        emoji=voltar,  # noqa: F403
                        custom_id=f"ConfigTicket_{ticket_id}",
                        style=disnake.ButtonStyle.secondary,
                    ),
                ),
            )
        ]

    async def set_staff_roles(self, inter: disnake.MessageInteraction, ticket_id: str, values: List[str]) -> None:
        if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)

        role_ids: List[int] = []
        for v in values:
            rid = _as_int(v)
            if rid:
                role_ids.append(rid)

        ticket_data = await self._get_ticket(ticket_id)
        if not ticket_data:
            return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)

        cfg = ticket_data.get("config", {}) if isinstance(ticket_data.get("config"), dict) else {}
        perm = cfg.get("permissoes", {}) if isinstance(cfg.get("permissoes"), dict) else dict(_DEFAULT_PERMISSIONS)
        allow_user_close = bool(perm.get("permitir_usuario_fechar", True))

        await self.update_ticket_permissions(ticket_id, staff_roles=role_ids, allow_user_close=allow_user_close)
        await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
        panel = await self.build_ticket_permissions_panel(inter, ticket_id)
        await _v2_edit_original(inter, panel)

    async def toggle_user_close(self, inter: disnake.MessageInteraction, ticket_id: str) -> None:
        if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)

        ticket_data = await self._get_ticket(ticket_id)
        if not ticket_data:
            return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)

        cfg = ticket_data.get("config", {}) if isinstance(ticket_data.get("config"), dict) else {}
        perm = cfg.get("permissoes", {}) if isinstance(cfg.get("permissoes"), dict) else dict(_DEFAULT_PERMISSIONS)
        staff_roles = perm.get("staff_roles", []) if isinstance(perm.get("staff_roles"), list) else []
        allow = bool(perm.get("permitir_usuario_fechar", True))
        await self.update_ticket_permissions(ticket_id, staff_roles=[int(x) for x in staff_roles], allow_user_close=(not allow))
        await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
        panel = await self.build_ticket_permissions_panel(inter, ticket_id)
        await _v2_edit_original(inter, panel)

    async def clear_staff_roles(self, inter: disnake.MessageInteraction, ticket_id: str) -> None:
        if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)

        ticket_data = await self._get_ticket(ticket_id)
        if not ticket_data:
            return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)

        cfg = ticket_data.get("config", {}) if isinstance(ticket_data.get("config"), dict) else {}
        perm = cfg.get("permissoes", {}) if isinstance(cfg.get("permissoes"), dict) else dict(_DEFAULT_PERMISSIONS)
        allow = bool(perm.get("permitir_usuario_fechar", True))

        await self.update_ticket_permissions(ticket_id, staff_roles=[], allow_user_close=allow)
        await _v2_edit_response(inter, _loading_components(inter, "Limpando..."))
        panel = await self.build_ticket_permissions_panel(inter, ticket_id)
        await _v2_edit_original(inter, panel)

    async def build_categories_panel(self, inter: disnake.MessageInteraction, ticket_id: str) -> List[ui.UIComponent]:
        ticket_data = await self._get_ticket(ticket_id)
        if not ticket_data:
            return _error_components(inter, "Ticket não encontrado.")
        ticket_data = _normalize_ticket(ticket_data)
        cats = ticket_data.get("categorias", {}) if isinstance(ticket_data.get("categorias"), dict) else {}

        options: List[disnake.SelectOption] = []
        for cid, cdata in cats.items():
            if not isinstance(cdata, dict):
                continue
            emoji = _pick_custom_emoji(cdata.get("emoji"), diretorio)  # noqa: F403
            pre = str(cdata.get("pre_descricao") or "Sem descrição")[:100]
            options.append(
                disnake.SelectOption(
                    label=str(cdata.get("nome", "Categoria"))[:100],
                    value=cid,
                    description=pre,
                    emoji=emoji,
                )
            )

        if not options:
            options.append(
                disnake.SelectOption(
                    label="Nenhuma categoria disponível",
                    value="__none__",
                    emoji=negativo,  # noqa: F403
                )
            )

        select = ui.StringSelect(
            custom_id=f"GerenciarCategoriasTicket_{ticket_id}",
            placeholder="Selecionar categoria para gerenciar",
            options=options,
            min_values=1,
            max_values=1,
            disabled=len(cats) == 0,
        )

        body = f"{diretorio} **Categorias:** `{len(cats)}`"  # noqa: F403

        return [
            ui.Container(
                _section_with_thumb(f"**Categorias**\n-# Ticket: **{ticket_data.get('nome','Ticket')}**", inter),
                ui.Separator(),
                ui.TextDisplay(body),
                ui.Separator(),
                ui.ActionRow(select),
                ui.ActionRow(
                    ui.Button(label="Criar categoria", emoji=mais2, custom_id=f"CriarCategoria_{ticket_id}", style=disnake.ButtonStyle.success),  # noqa: F403
                    ui.Button(label="Voltar", emoji=voltar, custom_id=f"GerenciarTicket_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
            )
        ]

    async def build_category_overview(self, inter: disnake.MessageInteraction, ticket_id: str, category_id: str) -> List[ui.UIComponent]:
        ticket_data = await self._get_ticket(ticket_id)
        cat = await self._get_category(ticket_id, category_id)
        if not ticket_data or not cat:
            return _error_components(inter, "Ticket ou categoria não encontrados.")
        ticket_data = _normalize_ticket(ticket_data)

        pre = _format_optional_text(cat.get("pre_descricao"), "Não definido")
        desc = _format_optional_text(cat.get("descricao"), "Não definido")
        emoji = _format_optional_text(cat.get("emoji"), "Não definido")

        allowed_roles = cat.get("roles_permitidos", []) if isinstance(cat.get("roles_permitidos"), list) else []
        mention_roles = cat.get("roles_mencionar", []) if isinstance(cat.get("roles_mencionar"), list) else []
        blocked_roles = cat.get("roles_bloqueados", []) if isinstance(cat.get("roles_bloqueados"), list) else []
        form_list = cat.get("formulario", []) if isinstance(cat.get("formulario"), list) else []

        allowed_text = " ".join(f"<@&{rid}>" for rid in allowed_roles[:10]) if allowed_roles else f"{negativo} `Nenhum`"  # noqa: F403
        mention_text = " ".join(f"<@&{rid}>" for rid in mention_roles[:10]) if mention_roles else f"{negativo} `Nenhum`"  # noqa: F403
        blocked_text = " ".join(f"<@&{rid}>" for rid in blocked_roles[:10]) if blocked_roles else f"{negativo} `Nenhum`"  # noqa: F403

        body = (
            f"{mensagem} **Pre-descricao**\n{pre}\n\n"  # noqa: F403
            f"{mensagem} **Descricao**\n{desc}\n\n"  # noqa: F403
            f"{embedE} **Emoji**\n{emoji}\n\n"  # noqa: F403
            f"{config2} **Permissoes por cargo**\n"  # noqa: F403
            f"-# Pode abrir: {allowed_text}\n"
            f"-# Bloqueados: {blocked_text}\n"
            f"-# Mencionar ao abrir: {mention_text}\n\n"
            f"{mensagem} **Formulario**\n-# Perguntas: `{len(form_list)}`"
        )

        return [
            ui.Container(
                _section_with_thumb(
                    f"**Gerenciar Categoria**\n-# Ticket: **{ticket_data.get('nome','Ticket')}**\n-# Categoria: **{cat.get('nome','Categoria')}**",
                    inter,
                ),
                ui.Separator(),
                ui.TextDisplay(body),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(label="Editar", emoji=editar, custom_id=f"EditarCategoria_{ticket_id}_{category_id}", style=disnake.ButtonStyle.primary),  # noqa: F403
                    ui.Button(label="Permissões", emoji=users, custom_id=f"PermissoesCategoria_{ticket_id}_{category_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Formulario", emoji=mensagem, custom_id=f"TicketFormularioCategoria_{ticket_id}_{category_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                    ui.Button(label="Apagar", emoji=apagar, custom_id=f"ApagarCategoria_{ticket_id}_{category_id}", style=disnake.ButtonStyle.danger),  # noqa: F403
                ),
                ui.ActionRow(
                    ui.Button(label="Voltar", emoji=voltar, custom_id=f"CategoriasTicket_{ticket_id}", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
            )
        ]

    async def build_category_permissions_panel(self, inter: disnake.MessageInteraction, ticket_id: str, category_id: str) -> List[ui.UIComponent]:
        ticket_data = await self._get_ticket(ticket_id)
        cat = await self._get_category(ticket_id, category_id)
        if not ticket_data or not cat:
            return _error_components(inter, "Ticket ou categoria não encontrados.")
        ticket_data = _normalize_ticket(ticket_data)

        allowed_roles = cat.get("roles_permitidos", []) if isinstance(cat.get("roles_permitidos"), list) else []
        mention_roles = cat.get("roles_mencionar", []) if isinstance(cat.get("roles_mencionar"), list) else []
        blocked_roles = cat.get("roles_bloqueados", []) if isinstance(cat.get("roles_bloqueados"), list) else []

        allowed_text = " ".join(f"<@&{rid}>" for rid in allowed_roles[:10]) if allowed_roles else f"{negativo} `Nenhum`"  # noqa: F403
        mention_text = " ".join(f"<@&{rid}>" for rid in mention_roles[:10]) if mention_roles else f"{negativo} `Nenhum`"  # noqa: F403
        blocked_text = " ".join(f"<@&{rid}>" for rid in blocked_roles[:10]) if blocked_roles else f"{negativo} `Nenhum`"  # noqa: F403

        help_text = (
            f"{users} **Pode abrir esta categoria**\n{allowed_text}\n\n"  # noqa: F403
            f"{mensagem} **Mencionar ao abrir**\n{mention_text}\n\n"  # noqa: F403
            f"{apagar} **Bloqueados**\n{blocked_text}\n\n"  # noqa: F403
            "-# Se 'Pode abrir' estiver vazio, qualquer usuario pode abrir.\n"
            "-# Staff/Admin sempre pode abrir/gerenciar.\n"
            "-# Mencionar ao abrir e util para equipes especificas."
        )

        select_allowed = ui.RoleSelect(
            custom_id=f"CatAllowedRoles_{ticket_id}_{category_id}",
            placeholder="Selecionar cargos que podem abrir",
            min_values=0,
            max_values=10,
        )
        select_mention = ui.RoleSelect(
            custom_id=f"CatMentionRoles_{ticket_id}_{category_id}",
            placeholder="Selecionar cargos para mencionar ao abrir",
            min_values=0,
            max_values=10,
        )
        select_blocked = ui.RoleSelect(
            custom_id=f"CatBlockedRoles_{ticket_id}_{category_id}",
            placeholder="Selecionar cargos bloqueados",
            min_values=0,
            max_values=10,
        )

        return [
            ui.Container(
                _section_with_thumb(
                    f"**Permissões da Categoria**\n-# Ticket: **{ticket_data.get('nome','Ticket')}**\n-# Categoria: **{cat.get('nome','Categoria')}**",
                    inter,
                ),
                ui.Separator(),
                ui.TextDisplay(help_text),
                ui.Separator(),
                ui.ActionRow(select_allowed),
                ui.ActionRow(select_mention),
                ui.ActionRow(select_blocked),
                ui.ActionRow(
                    ui.Button(
                        label="Limpar 'Pode abrir'",
                        emoji=apagar,  # noqa: F403
                        custom_id=f"ClearCatAllowed_{ticket_id}_{category_id}",
                        style=disnake.ButtonStyle.danger,
                    ),
                    ui.Button(
                        label="Limpar 'Mencionar'",
                        emoji=apagar,  # noqa: F403
                        custom_id=f"ClearCatMentions_{ticket_id}_{category_id}",
                        style=disnake.ButtonStyle.danger,
                    ),
                    ui.Button(
                        label="Limpar 'Bloqueados'",
                        emoji=apagar,  # noqa: F403
                        custom_id=f"ClearCatBlocked_{ticket_id}_{category_id}",
                        style=disnake.ButtonStyle.danger,
                    ),
                    ui.Button(
                        label="Voltar",
                        emoji=voltar,  # noqa: F403
                        custom_id=f"CategoriasTicket_{ticket_id}",
                        style=disnake.ButtonStyle.secondary,
                    ),
                ),
            )
        ]

    async def set_category_allowed_roles(self, inter: disnake.MessageInteraction, ticket_id: str, category_id: str, values: List[str]) -> None:
        if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)

        role_ids: List[int] = []
        for v in values:
            rid = _as_int(v)
            if rid:
                role_ids.append(rid)

        await self.update_category_roles(ticket_id, category_id, allowed_roles=role_ids)
        await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
        panel = await self.build_category_permissions_panel(inter, ticket_id, category_id)
        await _v2_edit_original(inter, panel)

    async def set_category_mention_roles(self, inter: disnake.MessageInteraction, ticket_id: str, category_id: str, values: List[str]) -> None:
        if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)

        role_ids: List[int] = []
        for v in values:
            rid = _as_int(v)
            if rid:
                role_ids.append(rid)

        await self.update_category_roles(ticket_id, category_id, mention_roles=role_ids)
        await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
        panel = await self.build_category_permissions_panel(inter, ticket_id, category_id)
        await _v2_edit_original(inter, panel)

    async def set_category_blocked_roles(self, inter: disnake.MessageInteraction, ticket_id: str, category_id: str, values: List[str]) -> None:
        if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)

        role_ids: List[int] = []
        for v in values:
            rid = _as_int(v)
            if rid:
                role_ids.append(rid)

        await self.update_category_roles(ticket_id, category_id, blocked_roles=role_ids)
        await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
        panel = await self.build_category_permissions_panel(inter, ticket_id, category_id)
        await _v2_edit_original(inter, panel)

    async def clear_category_blocked_roles(self, inter: disnake.MessageInteraction, ticket_id: str, category_id: str) -> None:
        if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
        await self.update_category_roles(ticket_id, category_id, blocked_roles=[])
        await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
        panel = await self.build_category_permissions_panel(inter, ticket_id, category_id)
        await _v2_edit_original(inter, panel)

    async def clear_category_allowed_roles(self, inter: disnake.MessageInteraction, ticket_id: str, category_id: str) -> None:
        if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
        await self.update_category_roles(ticket_id, category_id, allowed_roles=[])
        await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
        panel = await self.build_category_permissions_panel(inter, ticket_id, category_id)
        await _v2_edit_original(inter, panel)

    async def clear_category_mention_roles(self, inter: disnake.MessageInteraction, ticket_id: str, category_id: str) -> None:
        if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
        await self.update_category_roles(ticket_id, category_id, mention_roles=[])
        await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
        panel = await self.build_category_permissions_panel(inter, ticket_id, category_id)
        await _v2_edit_original(inter, panel)

    def build_send_prompt(self, inter: disnake.MessageInteraction, ticket_id: str) -> List[ui.UIComponent]:
        dropdown = ui.ChannelSelect(
            custom_id=f"SelecionarCanalTicket_{ticket_id}",
            channel_types=[disnake.ChannelType.text],
            placeholder="Selecione um canal de destino",
            max_values=1,
            min_values=1,
        )
        return [
            ui.Container(
                _section_with_thumb(
                    f"{canalText if 'canalText' in globals() else canal} **Enviar painel**\n-# Selecione o canal para enviar a mensagem do ticket.",  # noqa: F403
                    inter,
                ),
                ui.Separator(),
                ui.ActionRow(dropdown),
            )
        ]

    async def send_ticket_panel(self, inter: disnake.MessageInteraction, ticket_id: str, channel_id: int) -> None:
        if not inter.guild or not isinstance(inter.user, disnake.Member):
            return await inter.response.send_message(components=_error_components(inter, "Ação inválida."), ephemeral=True)
        if not self._is_admin(inter.user):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)

        await inter.response.send_message(components=_loading_components(inter, "Enviando..."), ephemeral=True)

        ticket_data = await self._get_ticket(ticket_id)
        if not ticket_data:
            return await _v2_edit_original(inter, _error_components(inter, "Ticket não encontrado."))

        channel = inter.guild.get_channel(channel_id)
        if not isinstance(channel, disnake.TextChannel):
            return await _v2_edit_original(inter, _error_components(inter, "Canal inválido."))

        components = self.build_public_ticket_message(guild=inter.guild, ticket_id=ticket_id, ticket=ticket_data)
        try:
            msg = await channel.send(components=components)
        except Exception:
            return await _v2_edit_original(inter, _error_components(inter, "Não foi possível enviar a mensagem."))

        db = await self._load_ticket_db()
        t = db.get(ticket_id)
        if isinstance(t, dict):
            ids = t.get("ids")
            if not isinstance(ids, list):
                ids = []
            ids.append(f"{channel_id}_{msg.id}")
            t["ids"] = ids
            db[ticket_id] = t
            await self._save_ticket_db(db)

        await _v2_edit_original(inter, _success_link_components(inter, "Mensagem enviada com sucesso.", url=msg.jump_url, label="Abrir mensagem"))

    async def sync_ticket_panels(self, inter: disnake.MessageInteraction, ticket_id: str) -> None:
        if not inter.guild or not isinstance(inter.user, disnake.Member):
            return await inter.response.send_message(components=_error_components(inter, "Ação inválida."), ephemeral=True)
        if not self._is_admin(inter.user):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)

        await inter.response.send_message(components=_loading_components(inter, "Sincronizando..."), ephemeral=True)

        ticket_data = await self._get_ticket(ticket_id)
        if not ticket_data:
            return await _v2_edit_original(inter, _error_components(inter, "Ticket não encontrado."))

        db = await self._load_ticket_db()
        t = db.get(ticket_id)
        if not isinstance(t, dict):
            return await _v2_edit_original(inter, _error_components(inter, "Ticket não encontrado."))

        ids = t.get("ids", [])
        if not isinstance(ids, list):
            ids = []
        new_ids: List[str] = []
        updated = 0
        failed = 0
        components = self.build_public_ticket_message(guild=inter.guild, ticket_id=ticket_id, ticket=ticket_data)

        for ref in ids:
            try:
                ch_id_str, msg_id_str = str(ref).split("_", 1)
                ch_id = int(ch_id_str)
                msg_id = int(msg_id_str)
            except Exception:
                continue
            channel = inter.guild.get_channel(ch_id)
            if not isinstance(channel, disnake.TextChannel):
                continue
            try:
                msg = await channel.fetch_message(msg_id)
                await _v2_msg_edit(msg, components)
                new_ids.append(f"{ch_id}_{msg_id}")
                updated += 1
            except Exception:
                failed += 1

        t["ids"] = new_ids
        db[ticket_id] = t
        await self._save_ticket_db(db)

        await _v2_edit_original(inter, _success_components(inter, f"Sincronizado. Atualizados: {updated} • Falharam: {failed}"))

    async def preview_ticket_panel(self, inter: disnake.MessageInteraction, ticket_id: str) -> None:
        ticket_data = await self._get_ticket(ticket_id)
        if not ticket_data or not inter.guild:
            return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)
        components = self.build_public_ticket_message(guild=inter.guild, ticket_id=ticket_id, ticket=ticket_data)
        await inter.response.send_message(components=components, ephemeral=True)

    async def _count_open_for_user(self, user_id: int, *, ticket_id: Optional[str] = None) -> int:
        count = 0
        for record in self._open_tickets.values():
            if int(record.get("user_id")) != int(user_id):
                continue
            if ticket_id and str(record.get("ticketID")) != str(ticket_id):
                continue
            count += 1
        return count

    def _resolve_open_channel(
        self,
        *,
        guild: disnake.Guild,
        ticket: Dict[str, Any],
        source_channel: Optional[disnake.abc.GuildChannel],
    ) -> Optional[disnake.TextChannel]:
        if isinstance(source_channel, disnake.TextChannel):
            return source_channel
        ids = ticket.get("ids", [])
        if isinstance(ids, list):
            for ref in ids:
                try:
                    channel_id = int(str(ref).split("_", 1)[0])
                except Exception:
                    continue
                channel = guild.get_channel(channel_id)
                if isinstance(channel, disnake.TextChannel):
                    return channel
        if isinstance(getattr(guild, "system_channel", None), disnake.TextChannel):
            return guild.system_channel
        for channel in getattr(guild, "text_channels", []):
            if isinstance(channel, disnake.TextChannel):
                return channel
        return None

    async def open_ticket_for_user(
        self,
        *,
        user: disnake.Member,
        ticket_id: str,
        category_id: str,
        source_channel: Optional[disnake.abc.GuildChannel] = None,
        inter: Optional[disnake.MessageInteraction] = None,
        allow_form_skip: bool = False,
        form_answers: Optional[Dict[str, str]] = None,
        form_questions: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        if not _acquire_open_lock(user.id):
            return {"ok": False, "reason": "Aguarde alguns segundos antes de abrir outro ticket."}

        try:
            guild = getattr(user, "guild", None)
            if not guild:
                return {"ok": False, "reason": "Servidor invalido."}

            ticket_data = await self._get_ticket(ticket_id)
            categoria = await self._get_category(ticket_id, category_id)
            if not ticket_data or not categoria:
                return {"ok": False, "reason": "Ticket ou categoria nao encontrados."}

            cfg = ticket_data.get("config", {}) if isinstance(ticket_data.get("config"), dict) else {}
            is_staff = self._is_staff(user, cfg)

            ver_cfg = cfg.get("verificacao", {}) if isinstance(cfg.get("verificacao"), dict) else {}
            if ver_cfg.get("ativado", False) and not is_staff:
                role_id = _as_int(ver_cfg.get("role_id"))
                ver_channel_id = None
                try:
                    from Functions.Tickets import helpers as ticket_helpers
                    if not role_id:
                        role_id = ticket_helpers.get_verified_role_id()
                    ver_channel_id = ticket_helpers.get_verification_channel_id()
                except Exception:
                    if not role_id:
                        role_id = None
                if role_id and not any(role.id == role_id for role in user.roles):
                    msg = str(ver_cfg.get("mensagem") or _DEFAULT_VERIFICACAO["mensagem"])
                    if ver_channel_id:
                        msg = f"{msg} <#{ver_channel_id}>"
                    return {"ok": False, "reason": msg}

            horario = cfg.get("horario_atendimento", {}) if isinstance(cfg.get("horario_atendimento"), dict) else {}
            if horario.get("ativado", False):
                start_str = str(horario.get("inicio") or "").strip()
                end_str = str(horario.get("fim") or "").strip()
                if start_str and end_str:
                    try:
                        now = datetime.now(timezone(timedelta(hours=-3)))
                        start_time = datetime.strptime(start_str, "%H:%M").time()
                        end_time = datetime.strptime(end_str, "%H:%M").time()
                        days_map = {0: "seg", 1: "ter", 2: "qua", 3: "qui", 4: "sex", 5: "sab", 6: "dom"}
                        today_label = days_map.get(now.weekday())
                        off_days = horario.get("dias_folga", []) if isinstance(horario.get("dias_folga"), list) else []
                        is_off_day = today_label in off_days
                        is_outside = not (start_time <= now.time() <= end_time)
                        if is_off_day or is_outside:
                            msg_tpl = horario.get("mensagem") or _DEFAULT_OFFICE_HOURS["mensagem"]
                            msg = _render_template(msg_tpl, inicio=start_str, fim=end_str)
                            return {"ok": False, "reason": msg or "Atendimento indisponivel no momento."}
                    except Exception:
                        pass

            roles_bloqueados = categoria.get("roles_bloqueados", []) if isinstance(categoria.get("roles_bloqueados"), list) else []
            if roles_bloqueados and not is_staff and self._has_any_role(user, [str(r) for r in roles_bloqueados]):
                roles_mentions = " ".join(f"<@&{rid}>" for rid in roles_bloqueados[:8])
                return {"ok": False, "reason": f"Voce nao pode abrir esta categoria. Cargos bloqueados: {roles_mentions or '`Nao disponivel`'}"}

            roles_permitidos = categoria.get("roles_permitidos", []) if isinstance(categoria.get("roles_permitidos"), list) else []
            if roles_permitidos and not is_staff and not self._has_any_role(user, [str(r) for r in roles_permitidos]):
                roles_mentions = " ".join(f"<@&{rid}>" for rid in roles_permitidos[:8])
                return {"ok": False, "reason": f"Voce nao pode abrir esta categoria. Cargos necessarios: {roles_mentions or '`Nao disponivel`'}"}

            form_list = categoria.get("formulario", []) if isinstance(categoria.get("formulario"), list) else []
            if form_list and not (form_answers or allow_form_skip):
                return {"ok": False, "reason": "Categoria exige formulario para abrir ticket."}

            max_open = int(cfg.get("max_abertos_por_usuario", 1))
            open_count = await self._count_open_for_user(user.id, ticket_id=ticket_id)
            if open_count >= max_open:
                return {"ok": False, "reason": f"Voce ja possui {open_count} ticket(s) aberto(s) neste painel. Limite: {max_open}."}

            modo = str(cfg.get("modo_criacao", "thread_privada"))
            open_channel = self._resolve_open_channel(guild=guild, ticket=ticket_data, source_channel=source_channel)
            if modo == "thread_privada" and not open_channel:
                return {"ok": False, "reason": "Nenhum canal valido para criar o ticket."}

            open_id = _gen_id()
            context = SimpleNamespace(guild=guild, user=user, channel=open_channel)
            channel, first_message = await self._create_ticket_destination(
                inter=context,
                ticket=ticket_data,
                categoria=categoria,
                open_id=open_id,
            )
            if not channel or not first_message:
                return {"ok": False, "reason": "Nao foi possivel criar o ticket."}

            url = first_message.jump_url
            record: Dict[str, Any] = {
                "ticketID": ticket_id,
                "categoriaID": category_id,
                "guild_id": guild.id,
                "channel_id": channel.id,
                "message_id": first_message.id,
                "user_id": user.id,
                "created_at": time_mod.time(),
                "last_activity": time_mod.time(),
                "warn_sent": False,
                "claimed_by": None,
                "closed_at": None,
                "modo_criacao": str(cfg.get("modo_criacao", "thread_privada")),
            }

            async with self._open_lock:
                self._open_tickets[open_id] = record
                self._channel_to_open[int(channel.id)] = open_id
                self._mark_open_dirty()

            await self._send_open_log(
                guild=guild,
                ticket=ticket_data,
                categoria=categoria,
                user_id=user.id,
                url=url,
                channel=channel,
                open_id=open_id,
            )

            await log_audit_event(
                inter=inter,
                bot=self.bot,
                guild=guild,
                user=user,
                action="ticket.abrir",
                category="tickets",
                label="Abrir ticket",
                target={"type": "ticket", "id": ticket_id, "name": ticket_data.get("nome")},
                after={
                    "channel_id": channel.id,
                    "categoria_id": category_id,
                    "open_id": open_id,
                    "modo_criacao": record.get("modo_criacao"),
                },
                extra={"message_id": first_message.id},
            )

            try:
                from Functions.Tickets import actions as ticket_actions
                from Functions.Tickets import meta as ticket_meta

                ticket_meta.ensure_ticket_meta(record, form_answers=form_answers or None)
                ticket_meta.log_ticket_event(channel.id, "create", user.id, {"ticket_id": ticket_id, "category_id": category_id})

                await ticket_actions.send_setup_panel(channel)

                if form_answers:
                    questions = form_questions or form_list
                    question_map = {}
                    for question in questions or []:
                        qid = str(question.get("id") or "").strip()
                        if qid:
                            question_map[qid] = str(question.get("label") or "Pergunta")
                    lines = ["Respostas do formulario:"]
                    for key, value in form_answers.items():
                        label = question_map.get(str(key), "Pergunta")
                        value_text = str(value).strip()
                        if value_text:
                            lines.append(f"**{label}:** {value_text}")
                    if len(lines) > 1:
                        await channel.send("\n".join(lines))
            except Exception:
                pass

            return {"ok": True, "open_id": open_id, "channel": channel, "url": url, "record": record}
        finally:
            _release_open_lock(user.id)

    def _mention_strings_for_open(self, *, guild: disnake.Guild, cfg: Dict[str, Any], categoria: Dict[str, Any]) -> List[str]:
        mentions: List[str] = []
        if cfg.get("mention_suporte"):
            support_id = self._support_role_id()
            if support_id:
                mentions.append(f"<@&{support_id}>")
        roles_mencionar = categoria.get("roles_mencionar", []) if isinstance(categoria.get("roles_mencionar"), list) else []
        for rid in roles_mencionar:
            r_int = _as_int(rid)
            if r_int:
                mentions.append(f"<@&{r_int}>")
        return mentions[:10]

    async def open_ticket_interaction(
        self,
        inter: disnake.MessageInteraction,
        ticket_id: str,
        category_id: str,
        *,
        form_answers: Optional[Dict[str, str]] = None,
        form_questions: Optional[List[Dict[str, Any]]] = None,
        loading_sent: bool = False,
    ) -> None:
        if not _acquire_open_lock(inter.user.id):
            return await inter.response.send_message(components=_warn_components(inter, "Aguarde alguns segundos antes de abrir outro ticket."), ephemeral=True)

        try:
            if not inter.guild or not isinstance(inter.user, disnake.Member):
                return await _v2_edit_original(inter, _error_components(inter, "Use este painel dentro de um servidor."))

            ticket_data = await self._get_ticket(ticket_id)
            categoria = await self._get_category(ticket_id, category_id)
            if not ticket_data or not categoria:
                return await _v2_edit_original(inter, _error_components(inter, "Ticket ou categoria nao encontrados."))

            cfg = ticket_data.get("config", {})
            is_staff = self._is_staff(inter.user, cfg)

            ver_cfg = cfg.get("verificacao", {}) if isinstance(cfg.get("verificacao"), dict) else {}
            if ver_cfg.get("ativado", False) and not is_staff:
                role_id = _as_int(ver_cfg.get("role_id"))
                ver_channel_id = None
                try:
                    from Functions.Tickets import helpers as ticket_helpers
                    if not role_id:
                        role_id = ticket_helpers.get_verified_role_id()
                    ver_channel_id = ticket_helpers.get_verification_channel_id()
                except Exception:
                    if not role_id:
                        role_id = None
                if role_id and not any(role.id == role_id for role in inter.user.roles):
                    msg = str(ver_cfg.get("mensagem") or _DEFAULT_VERIFICACAO["mensagem"])
                    if ver_channel_id:
                        msg = f"{msg} <#{ver_channel_id}>"
                    return await _v2_edit_original(inter, _error_components(inter, msg))

            horario = cfg.get("horario_atendimento", {}) if isinstance(cfg.get("horario_atendimento"), dict) else {}
            if horario.get("ativado", False):
                start_str = str(horario.get("inicio") or "").strip()
                end_str = str(horario.get("fim") or "").strip()
                if start_str and end_str:
                    try:
                        now = datetime.now(timezone(timedelta(hours=-3)))
                        start_time = datetime.strptime(start_str, "%H:%M").time()
                        end_time = datetime.strptime(end_str, "%H:%M").time()
                        days_map = {0: "seg", 1: "ter", 2: "qua", 3: "qui", 4: "sex", 5: "sab", 6: "dom"}
                        today_label = days_map.get(now.weekday())
                        off_days = horario.get("dias_folga", []) if isinstance(horario.get("dias_folga"), list) else []
                        is_off_day = today_label in off_days
                        is_outside = not (start_time <= now.time() <= end_time)
                        if is_off_day or is_outside:
                            msg_tpl = horario.get("mensagem") or _DEFAULT_OFFICE_HOURS["mensagem"]
                            msg = _render_template(msg_tpl, inicio=start_str, fim=end_str)
                            return await _v2_edit_original(inter, _error_components(inter, msg or "Atendimento indisponivel no momento."))
                    except Exception:
                        pass

            roles_bloqueados = categoria.get("roles_bloqueados", []) if isinstance(categoria.get("roles_bloqueados"), list) else []
            if roles_bloqueados and not is_staff and self._has_any_role(inter.user, [str(r) for r in roles_bloqueados]):
                roles_mentions = " ".join(f"<@&{rid}>" for rid in roles_bloqueados[:8])
                return await _v2_edit_original(inter, _error_components(inter, f"Voce nao pode abrir esta categoria. Cargos bloqueados: {roles_mentions or '`Nao disponivel`'}"))

            roles_permitidos = categoria.get("roles_permitidos", []) if isinstance(categoria.get("roles_permitidos"), list) else []
            if roles_permitidos and not is_staff and not self._has_any_role(inter.user, [str(r) for r in roles_permitidos]):
                roles_mentions = " ".join(f"<@&{rid}>" for rid in roles_permitidos[:8])
                return await _v2_edit_original(inter, _error_components(inter, f"Voce nao pode abrir esta categoria. Cargos necessarios: {roles_mentions or '`Nao disponivel`'}"))

            form_list = categoria.get("formulario", []) if isinstance(categoria.get("formulario"), list) else []
            if form_list and not form_answers:
                from Functions.Tickets.forms import TicketFormModal
                return await inter.response.send_modal(
                    TicketFormModal(self, ticket_id=ticket_id, category_id=category_id, questions=form_list)
                )

            if not loading_sent:
                if not inter.response.is_done():
                    await inter.response.send_message(components=_loading_components(inter, "Abrindo seu ticket..."), ephemeral=True)
                else:
                    await _v2_edit_original(inter, _loading_components(inter, "Abrindo seu ticket..."))

            max_open = int(cfg.get("max_abertos_por_usuario", 1))
            open_count = await self._count_open_for_user(inter.user.id, ticket_id=ticket_id)
            if open_count >= max_open:
                return await _v2_edit_original(inter, _error_components(inter, f"Voce ja possui {open_count} ticket(s) aberto(s) neste painel. Limite: {max_open}."))

            open_id = _gen_id()
            channel, first_message = await self._create_ticket_destination(inter=inter, ticket=ticket_data, categoria=categoria, open_id=open_id)
            if not channel or not first_message:
                return await _v2_edit_original(inter, _error_components(inter, "Nao foi possivel criar o ticket."))

            url = first_message.jump_url
            await _v2_edit_original(inter, _success_link_components(inter, "Ticket criado com sucesso.", url=url, label="Acessar ticket"))

            record: Dict[str, Any] = {
                "ticketID": ticket_id,
                "categoriaID": category_id,
                "guild_id": inter.guild.id,
                "channel_id": channel.id,
                "message_id": first_message.id,
                "user_id": inter.user.id,
                "created_at": time_mod.time(),
                "last_activity": time_mod.time(),
                "warn_sent": False,
                "claimed_by": None,
                "closed_at": None,
                "modo_criacao": str(cfg.get("modo_criacao", "thread_privada")),
            }

            async with self._open_lock:
                self._open_tickets[open_id] = record
                self._channel_to_open[int(channel.id)] = open_id
                self._mark_open_dirty()

            await self._send_open_log(guild=inter.guild, ticket=ticket_data, categoria=categoria, user_id=inter.user.id, url=url, channel=channel, open_id=open_id)
            await log_audit_event(
                inter=inter,
                action="ticket.abrir",
                category="tickets",
                label="Abrir ticket",
                target={"type": "ticket", "id": ticket_id, "name": ticket_data.get("nome")},
                after={
                    "channel_id": channel.id,
                    "categoria_id": category_id,
                    "open_id": open_id,
                    "modo_criacao": record.get("modo_criacao"),
                },
                extra={"message_id": first_message.id},
            )

            try:
                from Functions.Tickets import actions as ticket_actions
                from Functions.Tickets import meta as ticket_meta

                ticket_meta.ensure_ticket_meta(record, form_answers=form_answers or None)
                ticket_meta.log_ticket_event(channel.id, "create", inter.user.id, {"ticket_id": ticket_id, "category_id": category_id})

                await ticket_actions.send_setup_panel(channel)

                if form_answers:
                    questions = form_questions or form_list
                    question_map = {}
                    for question in questions or []:
                        qid = str(question.get("id") or "").strip()
                        if qid:
                            question_map[qid] = str(question.get("label") or "Pergunta")
                    lines = ["Respostas do formulario:"]
                    for key, value in form_answers.items():
                        label = question_map.get(str(key), "Pergunta")
                        value_text = str(value).strip()
                        if value_text:
                            lines.append(f"**{label}:** {value_text}")
                    if len(lines) > 1:
                        await channel.send("\n".join(lines))
            except Exception:
                pass

        finally:
            _release_open_lock(inter.user.id)

    async def _create_ticket_destination(
        self,
        *,
        inter: disnake.MessageInteraction,
        ticket: Dict[str, Any],
        categoria: Dict[str, Any],
        open_id: str,
    ) -> Tuple[Optional[Union[disnake.TextChannel, disnake.Thread]], Optional[disnake.Message]]:
        guild = inter.guild
        assert guild is not None
        cfg = ticket.get("config", {}) if isinstance(ticket.get("config"), dict) else {}
        modo = cfg.get("modo_criacao", "thread_privada")

        template = str(cfg.get("thread_template") or "{categoria}・{usuario}・{id}")
        name_raw = _render_template(
            template,
            categoria=categoria.get("nome", "Categoria"),
            usuario=inter.user.name,
            id=inter.user.id,
            ticket=ticket.get("nome", "Ticket"),
            servidor=guild.name,
        )
        name_raw = re.sub(r"[\n\r\t]+", " ", name_raw).strip()
        if not name_raw:
            name_raw = f"{categoria.get('nome','Categoria')}-{inter.user.name}-{inter.user.id}"
        name = name_raw[:100]

        embed = ticket.get("embed", {}) if isinstance(ticket.get("embed"), dict) else {}
        banner_url = str(embed.get("banner") or "").strip()

        if modo == "canal_privado":
            category_parent: Optional[disnake.CategoryChannel] = None
            cat_id = _as_int(cfg.get("categoria_canais_id"))
            if cat_id:
                maybe_parent = guild.get_channel(cat_id)
                if isinstance(maybe_parent, disnake.CategoryChannel):
                    category_parent = maybe_parent
            if not category_parent and isinstance(getattr(inter.channel, "category", None), disnake.CategoryChannel):
                category_parent = inter.channel.category

            overwrites: Dict[disnake.abc.Snowflake, disnake.PermissionOverwrite] = {
                guild.default_role: disnake.PermissionOverwrite(view_channel=False)
            }
            overwrites[inter.user] = disnake.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                attach_files=True,
                embed_links=True,
            )

            perm = cfg.get("permissoes", {}) if isinstance(cfg.get("permissoes"), dict) else {}
            staff_roles = perm.get("staff_roles", []) if isinstance(perm.get("staff_roles"), list) else []
            for rid in staff_roles:
                role = guild.get_role(_as_int(rid) or 0)
                if role:
                    overwrites[role] = disnake.PermissionOverwrite(
                        view_channel=True,
                        send_messages=True,
                        read_message_history=True,
                        manage_messages=True,
                        manage_channels=True,
                    )

            try:
                channel = await guild.create_text_channel(name=name, category=category_parent, overwrites=overwrites)
            except Exception:
                return None, None

            panel = self.build_ticket_channel_panel(
                guild=guild,
                user=inter.user,
                user_id=inter.user.id,
                ticket=ticket,
                categoria=categoria,
                open_id=open_id,
                claimed_by=None,
            )

            allowed_mentions = disnake.AllowedMentions(users=True, roles=True, everyone=False)
            mentions = self._mention_strings_for_open(guild=guild, cfg=cfg, categoria=categoria)
            mention_line = " ".join([inter.user.mention] + mentions).strip()
            extra: List[ui.UIComponent] = [ui.TextDisplay(mention_line)] if mention_line else []
            components_to_send = extra + panel

            try:
                msg = await channel.send(components=components_to_send, allowed_mentions=allowed_mentions)
            except Exception:
                try:
                    await channel.delete()
                except Exception:
                    pass
                return None, None

            if banner_url:
                try:
                    await channel.edit(topic=f"Ticket {ticket.get('nome','Ticket')} • {categoria.get('nome','Categoria')}", reason="Ticket system")
                except Exception:
                    pass

            return channel, msg

        if not isinstance(inter.channel, disnake.TextChannel):
            return None, None

        try:
            thread = await inter.channel.create_thread(name=name, type=disnake.ChannelType.private_thread, invitable=False)
        except Exception:
            return None, None

        try:
            await thread.add_user(inter.user)
        except Exception:
            pass

        panel = self.build_ticket_channel_panel(
            guild=guild,
            user=inter.user,
            user_id=inter.user.id,
            ticket=ticket,
            categoria=categoria,
            open_id=open_id,
            claimed_by=None,
        )
        allowed_mentions = disnake.AllowedMentions(users=True, roles=True, everyone=False)
        mentions = self._mention_strings_for_open(guild=guild, cfg=cfg, categoria=categoria)
        mention_line = " ".join([inter.user.mention] + mentions).strip()
        extra: List[ui.UIComponent] = [ui.TextDisplay(mention_line)] if mention_line else []
        components_to_send = extra + panel
        try:
            msg = await thread.send(components=components_to_send, allowed_mentions=allowed_mentions)
        except Exception:
            try:
                await thread.delete()
            except Exception:
                pass
            return None, None

        return thread, msg

    async def _send_open_log(
        self,
        *,
        guild: disnake.Guild,
        ticket: Dict[str, Any],
        categoria: Dict[str, Any],
        user_id: int,
        url: str,
        channel: Union[disnake.TextChannel, disnake.Thread],
        open_id: str,
    ) -> None:
        log_channel_id = self._logs_channel_id()
        if not log_channel_id:
            return
        log_channel = guild.get_channel(log_channel_id)
        if not isinstance(log_channel, disnake.TextChannel):
            return

        cfg = ticket.get("config", {}) if isinstance(ticket.get("config"), dict) else {}
        msg_logs = cfg.get("mensagem_logs", {}) if isinstance(cfg.get("mensagem_logs"), dict) else dict(_DEFAULT_LOG_OPEN_MESSAGE)
        values = await self._template_values(guild=guild, ticket=ticket, categoria=categoria, user_id=user_id)
        titulo = _render_template(msg_logs.get("titulo", _DEFAULT_LOG_OPEN_MESSAGE["titulo"]), **values)
        descricao = _render_template(msg_logs.get("descricao", _DEFAULT_LOG_OPEN_MESSAGE["descricao"]), **values)

        body = (
            f"{config2} **Ticket:** `{ticket.get('nome','Ticket')}`\n"  # noqa: F403
            f"{diretorio} **Categoria:** `{categoria.get('nome','Categoria')}`\n"  # noqa: F403
            f"{users} **Usuário:** <@{user_id}> (`{user_id}`)\n"  # noqa: F403
            f"{canal} **Canal:** {channel.mention}"  # noqa: F403
        )

        parts: List[ui.UIComponent] = [
            _section_with_thumb(f"**{titulo}**\n-# {descricao}", guild),
            ui.Separator(),
            ui.TextDisplay(body),
        ]
        if url:
            parts.append(ui.Separator())
            parts.append(ui.ActionRow(ui.Button(label="Acessar", url=url, emoji=arrow)))  # noqa: F403

        components = [ui.Container(*parts)]
        try:
            await log_channel.send(components=components, allowed_mentions=disnake.AllowedMentions(users=True, roles=True, everyone=False))
        except Exception:
            pass

    def build_ticket_channel_panel(
        self,
        *,
        guild: disnake.Guild,
        user: Optional[disnake.Member],
        user_id: int,
        ticket: Dict[str, Any],
        categoria: Dict[str, Any],
        open_id: str,
        claimed_by: Optional[int],
    ) -> List[ui.UIComponent]:
        ticket_name = str(ticket.get("nome", "Ticket"))
        cat_name = str(categoria.get("nome", "Categoria"))
        embed = ticket.get("embed", {}) if isinstance(ticket.get("embed"), dict) else {}
        hex_color = embed.get("hex")
        icon_url = str(embed.get("icon") or "").strip()
        banner_url = str(embed.get("banner") or "").strip()

        cfg = ticket.get("config", {}) if isinstance(ticket.get("config"), dict) else {}
        msg_open = cfg.get("mensagem_abertura", {}) if isinstance(cfg.get("mensagem_abertura"), dict) else dict(_DEFAULT_OPEN_MESSAGE)

        values = {
            "usuario": (user.mention if user else f"<@{user_id}>"),
            "usuario_nome": (user.name if user else ""),
            "categoria": cat_name,
            "ticket": ticket_name,
            "servidor": guild.name,
            "id": user_id,
        }

        titulo = _render_template(msg_open.get("titulo", _DEFAULT_OPEN_MESSAGE["titulo"]), **values)
        descricao = _render_template(msg_open.get("descricao", _DEFAULT_OPEN_MESSAGE["descricao"]), **values)
        rodape = _render_template(msg_open.get("rodape", ""), **values)

        claim_text = f"<@{claimed_by}>" if claimed_by else f"{negativo} `Não assumido`"  # noqa: F403
        header = f"**{titulo}**\n-# Ticket: **{ticket_name}** • Categoria: **{cat_name}**"
        body = f"{mensagem} **Descrição**\n{_format_optional_text(descricao, 'Sem descrição')}\n\n{users} **Assumido por:** {claim_text}"  # noqa: F403
        if rodape:
            body += f"\n\n{config2} **Observação**\n{rodape}"  # noqa: F403

        parts: List[ui.UIComponent] = []
        if banner_url:
            parts.append(ui.MediaGallery(disnake.MediaGalleryItem(banner_url)))
            parts.append(ui.Separator())

        parts.append(_section_with_thumb(f"{header}\n{body}", guild, thumb_url=icon_url))
        parts.append(ui.Separator())
        parts.append(
            ui.ActionRow(
                ui.Button(label="Assumir", custom_id=f"TicketAssumir_{open_id}", emoji=users, style=disnake.ButtonStyle.secondary),  # noqa: F403
                ui.Button(label="Lembrar", custom_id=f"TicketLembrar_{open_id}", emoji=clock, style=disnake.ButtonStyle.primary),  # noqa: F403
                ui.Button(label="Fechar", custom_id=f"TicketFechar_{open_id}", emoji=apagar, style=disnake.ButtonStyle.danger),  # noqa: F403
            )
        )

        return [ui.Container(*parts)]

    def _resolve_guild_from_record(self, record: Dict[str, Any]) -> Optional[disnake.Guild]:
        gid = _as_int(record.get("guild_id"))
        if gid:
            g = self.bot.get_guild(gid)
            if g:
                return g
        for g in getattr(self.bot, "guilds", []):
            if g:
                return g
        return None

    async def _resolve_member(self, guild: disnake.Guild, user_id: int) -> Optional[disnake.Member]:
        member = guild.get_member(user_id)
        if member:
            return member
        try:
            return await guild.fetch_member(user_id)
        except Exception:
            return None

    async def _resolve_channel(self, guild: disnake.Guild, channel_id: int) -> Optional[Union[disnake.TextChannel, disnake.Thread]]:
        ch = guild.get_channel(channel_id)
        if isinstance(ch, (disnake.TextChannel, disnake.Thread)):
            return ch
        getter = getattr(guild, "get_thread", None)
        if callable(getter):
            th = guild.get_thread(channel_id)
            if isinstance(th, disnake.Thread):
                return th
        try:
            fetched = await guild.fetch_channel(channel_id)
            if isinstance(fetched, (disnake.TextChannel, disnake.Thread)):
                return fetched
        except Exception:
            pass
        return None

    async def _record_ticket_url(self, record: Dict[str, Any], *, guild: disnake.Guild) -> str:
        channel = await self._resolve_channel(guild, int(record.get("channel_id", 0)))
        msg_id = _as_int(record.get("message_id"))
        if channel and msg_id:
            try:
                msg = await channel.fetch_message(msg_id)
                return msg.jump_url
            except Exception:
                pass
        if isinstance(channel, disnake.Thread):
            try:
                return channel.jump_url
            except Exception:
                return ""
        if isinstance(channel, disnake.TextChannel):
            try:
                return channel.jump_url
            except Exception:
                return ""
        return ""

    async def remind_user(self, inter: disnake.MessageInteraction, open_id: str) -> None:
        record = self._open_tickets.get(open_id)
        if not record:
            return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)

        guild = inter.guild or self._resolve_guild_from_record(record)
        if not guild or not isinstance(inter.user, disnake.Member):
            return await inter.response.send_message(components=_error_components(inter, "Servidor não encontrado."), ephemeral=True)

        ticket = await self._get_ticket(str(record.get("ticketID")))
        categoria = await self._get_category(str(record.get("ticketID")), str(record.get("categoriaID")))
        if not ticket or not categoria:
            return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)

        cfg = ticket.get("config", {})
        if not self._is_staff(inter.user, cfg):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
        if not verificar_permissao(inter.user.id, "ticket.action.remind"):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)

        await inter.response.send_message(components=_loading_components(inter, "Enviando lembrete..."), ephemeral=True)

        member = await self._resolve_member(guild, int(record["user_id"]))
        if not member:
            return await _v2_edit_original(inter, _error_components(inter, "Usuário não encontrado."))

        msg_cfg = cfg.get("mensagem_lembrete", {}) if isinstance(cfg.get("mensagem_lembrete"), dict) else dict(_DEFAULT_REMINDER_MESSAGE)
        url = await self._record_ticket_url(record, guild=guild)
        values = await self._template_values(guild=guild, ticket=ticket, categoria=categoria, user_id=int(record["user_id"]))
        titulo = _render_template(msg_cfg.get("titulo", _DEFAULT_REMINDER_MESSAGE["titulo"]), **values)
        descricao = _render_template(msg_cfg.get("descricao", _DEFAULT_REMINDER_MESSAGE["descricao"]), **values)
        rodape = _render_template(msg_cfg.get("rodape", ""), **values)
        text = "\n".join([p for p in [descricao, rodape] if p]).strip()

        parts: List[ui.UIComponent] = [
            _section_with_thumb(f"**{titulo}**", guild),
            ui.Separator(),
            ui.TextDisplay(text or " "),
        ]
        if url:
            parts.append(ui.Separator())
            parts.append(ui.ActionRow(ui.Button(label="Acessar ticket", url=url, emoji=arrow)))  # noqa: F403
        components = [ui.Container(*parts)]
        try:
            await member.send(components=components, allowed_mentions=disnake.AllowedMentions(users=True, roles=False, everyone=False))
        except Exception:
            return await _v2_edit_original(inter, _error_components(inter, "Não foi possível enviar DM."))

        try:
            from Functions.Tickets import meta as ticket_meta
            ticket_meta.log_ticket_event(int(record.get("channel_id") or 0), "notify", inter.user.id, {"direction": "reminder", "notified_user_id": member.id})
        except Exception:
            pass

        log_channel_id = self._logs_channel_id()
        if log_channel_id:
            log_channel = guild.get_channel(log_channel_id)
            if isinstance(log_channel, disnake.TextChannel):
                body = (
                    f"{users} **Atendente:** {inter.user.mention} (`{inter.user.id}`)\n"  # noqa: F403
                    f"{users} **Usuario lembrado:** {member.mention} (`{member.id}`)\n"  # noqa: F403
                    f"{canal} **Canal:** {inter.channel.mention}"  # noqa: F403
                )
                parts = [
                    _section_with_thumb("**Lembrete de ticket**", guild),
                    ui.Separator(),
                    ui.TextDisplay(body),
                ]
                if url:
                    parts.append(ui.Separator())
                    parts.append(ui.ActionRow(ui.Button(label="Acessar ticket", url=url, emoji=arrow)))  # noqa: F403
                try:
                    await log_channel.send(components=[ui.Container(*parts)], allowed_mentions=disnake.AllowedMentions(users=True, roles=True, everyone=False))
                except Exception:
                    pass

        await _v2_edit_original(inter, _success_components(inter, "Lembrete enviado."))

    async def claim_ticket(self, inter: disnake.MessageInteraction, open_id: str) -> None:
        record = self._open_tickets.get(open_id)
        if not record:
            return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)
        if not inter.guild or not isinstance(inter.user, disnake.Member):
            return await inter.response.send_message(components=_error_components(inter, "Ação inválida."), ephemeral=True)

        ticket = await self._get_ticket(str(record.get("ticketID")))
        categoria = await self._get_category(str(record.get("ticketID")), str(record.get("categoriaID")))
        if not ticket or not categoria:
            return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)

        cfg = ticket.get("config", {})
        if not self._is_staff(inter.user, cfg):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
        if not verificar_permissao(inter.user.id, "ticket.action.claim"):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)

        current = _as_int(record.get("claimed_by"))
        new_value: Optional[int]
        if current == inter.user.id:
            new_value = None
        else:
            new_value = inter.user.id

        async with self._open_lock:
            if open_id not in self._open_tickets:
                return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)
            self._open_tickets[open_id]["claimed_by"] = new_value
            self._mark_open_dirty()

        try:
            from Functions.Tickets import meta as ticket_meta
            ticket_meta.update_ticket_meta(int(record.get("channel_id") or 0), {"assumed_by": new_value})
            if new_value:
                ticket_meta.log_ticket_event(int(record.get("channel_id") or 0), "assume", inter.user.id, {"assumed_by": new_value})
        except Exception:
            pass

        await self._refresh_ticket_panel_message(open_id=open_id)
        label = "Ticket desassumido." if new_value is None else "Ticket assumido."
        await inter.response.send_message(components=_success_components(inter, label), ephemeral=True)

    async def _refresh_ticket_panel_message(self, open_id: str) -> None:
        record = self._open_tickets.get(open_id)
        if not record:
            return
        guild = self._resolve_guild_from_record(record)
        if not guild:
            return
        channel = await self._resolve_channel(guild, int(record["channel_id"]))
        if not channel:
            return
        msg_id = _as_int(record.get("message_id"))
        if not msg_id:
            return
        try:
            msg = await channel.fetch_message(msg_id)
        except Exception:
            return

        ticket = await self._get_ticket(str(record.get("ticketID")))
        categoria = await self._get_category(str(record.get("ticketID")), str(record.get("categoriaID")))
        if not ticket or not categoria:
            return
        user = await self._resolve_member(guild, int(record["user_id"]))
        panel = self.build_ticket_channel_panel(
            guild=guild,
            user=user,
            user_id=int(record["user_id"]),
            ticket=ticket,
            categoria=categoria,
            open_id=open_id,
            claimed_by=_as_int(record.get("claimed_by")),
        )
        cfg = ticket.get("config", {}) if isinstance(ticket.get("config"), dict) else {}
        mentions = self._mention_strings_for_open(guild=guild, cfg=cfg, categoria=categoria)
        mention_user = user.mention if user else f"<@{int(record['user_id'])}>"
        mention_line = " ".join([mention_user] + mentions).strip()
        components_to_edit = ([ui.TextDisplay(mention_line)] + panel) if mention_line else panel
        try:
            await _v2_msg_edit(msg, components_to_edit)
        except Exception:
            pass

    async def close_ticket_modal(self, inter: disnake.ModalInteraction, open_id: str, reason: str) -> None:
        record = self._open_tickets.get(open_id)
        if not record:
            return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)

        guild = inter.guild or self._resolve_guild_from_record(record)
        if not guild or not isinstance(inter.user, disnake.Member):
            return await inter.response.send_message(components=_error_components(inter, "Ação inválida."), ephemeral=True)

        ticket = await self._get_ticket(str(record.get("ticketID")))
        categoria = await self._get_category(str(record.get("ticketID")), str(record.get("categoriaID")))
        if not ticket or not categoria:
            return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)

        cfg = ticket.get("config", {})
        perm = cfg.get("permissoes", {}) if isinstance(cfg.get("permissoes"), dict) else {}
        allow_user_close = bool(perm.get("permitir_usuario_fechar", True))
        is_owner = int(record.get("user_id")) == inter.user.id

        if not self._is_staff(inter.user, cfg) and not (allow_user_close and is_owner):
            return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
        if not (allow_user_close and is_owner):
            if not verificar_permissao(inter.user.id, "ticket.action.close"):
                return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)

        await inter.response.send_message(components=_loading_components(inter, "Fechando ticket..."), ephemeral=True)

        await self._close_ticket_internal(open_id=open_id, record=record, ticket=ticket, categoria=categoria, closed_by=inter.user, reason=reason or "Sem motivo", auto=False)

        async with self._open_lock:
            self._open_tickets.pop(open_id, None)
            self._channel_to_open.pop(int(record["channel_id"]), None)
            self._mark_open_dirty()

        await _v2_edit_original(inter, _success_components(inter, "Ticket fechado."))

    async def _close_ticket_internal(
        self,
        *,
        open_id: str,
        record: Dict[str, Any],
        ticket: Dict[str, Any],
        categoria: Dict[str, Any],
        closed_by: Optional[disnake.Member],
        reason: str,
        auto: bool,
    ) -> None:
        guild = self._resolve_guild_from_record(record)
        if not guild and closed_by:
            guild = closed_by.guild
        if not guild:
            return
        cfg = ticket.get("config", {}) if isinstance(ticket.get("config"), dict) else {}
        autoclose = cfg.get("autoclose", {}) if isinstance(cfg.get("autoclose"), dict) else dict(_DEFAULT_AUTOCLOSE_CONFIG)

        action = "deletar" if not auto else str(autoclose.get("acao") or "arquivar")

        user = await self._resolve_member(guild, int(record["user_id"]))
        channel = await self._resolve_channel(guild, int(record["channel_id"]))
        url = await self._record_ticket_url(record, guild=guild)
        values = await self._template_values(
            guild=guild,
            ticket=ticket,
            categoria=categoria,
            user_id=int(record["user_id"]),
            motivo=reason,
            fechado_por=closed_by,
        )

        actor_id = closed_by.id if closed_by else (self.bot.user.id if self.bot and self.bot.user else 0)
        ticket_meta = None
        try:
            from Functions.Tickets import meta as ticket_meta
            ticket_meta.ensure_ticket_meta(record)
            ticket_meta.set_ticket_closed(int(record.get("channel_id") or 0), closed_by.id if closed_by else None, reason)
            ticket_meta.set_ai_silenced(int(record.get("channel_id") or 0), False)
            ticket_meta.log_ticket_event(int(record.get("channel_id") or 0), "close", actor_id, {"reason": reason, "auto": auto})
        except Exception:
            ticket_meta = None

        await log_audit_event(
            bot=self.bot,
            guild=guild,
            user=closed_by or (self.bot.user if self.bot else None),
            action="ticket.fechar",
            category="tickets",
            label="Fechar ticket",
            target={"type": "ticket", "id": record.get("ticketID"), "name": ticket.get("nome")},
            before={"status": "open"},
            after={"status": "closed"},
            extra={
                "channel_id": record.get("channel_id"),
                "categoria_id": record.get("categoriaID"),
                "motivo": reason,
                "auto": auto,
            },
        )

        await self._send_close_dm(user=user, ticket=ticket, values=values, url=url)
        await self._send_close_log(guild=guild, ticket=ticket, categoria=categoria, values=values, url=url, auto=auto, channel=channel)

        trans_cfg = cfg.get("transcripts", {}) if isinstance(cfg.get("transcripts"), dict) else {}
        if trans_cfg.get("send_on_close") and channel:
            try:
                from Functions.Tickets import transcripts as ticket_transcripts
                file = await ticket_transcripts.generate_transcript(channel, self.bot, limit=trans_cfg.get("limit"))
                if file:
                    extra_msgs = cfg.get("mensagens_extras", {}) if isinstance(cfg.get("mensagens_extras"), dict) else {}
                    msg_tpl = extra_msgs.get("transcript_dm") or _DEFAULT_EXTRA_MESSAGES["transcript_dm"]
                    msg = _render_template(
                        msg_tpl,
                        channel_name=channel.name,
                        guild_name=guild.name,
                        user_mention=user.mention if user else "",
                        user_name=user.display_name if user else "",
                    )
                    if trans_cfg.get("send_to_user") and user:
                        await ticket_transcripts.send_transcript_to_dm(user, file, message=msg or "Transcript do ticket.")
                        if trans_cfg.get("send_to_logs"):
                            try:
                                file.fp.seek(0)
                            except Exception:
                                pass
                    if trans_cfg.get("send_to_logs"):
                        log_channel_id = self._logs_channel_id()
                        await ticket_transcripts.log_transcript(self.bot, file, log_channel_id=log_channel_id, content=f"Transcript do ticket {channel.name}.")
                    if ticket_meta:
                        ticket_meta.log_ticket_event(int(record.get("channel_id") or 0), "transcript", actor_id, {"auto": auto})
            except Exception:
                pass

        if channel:
            try:
                notice = [
                    ui.Container(
                        _section_with_thumb(f"{apagar} **Ticket fechado**\n-# {values.get('fechado_por')} • Motivo: `{reason}`", guild),  # noqa: F403
                    )
                ]
                await channel.send(components=notice, allowed_mentions=disnake.AllowedMentions(users=True, roles=True, everyone=False))
            except Exception:
                pass
            await self._finalize_channel(channel, action=action)

    async def _send_close_dm(self, *, user: Optional[disnake.Member], ticket: Dict[str, Any], values: Dict[str, Any], url: str) -> None:
        if not user:
            return
        cfg = ticket.get("config", {}) if isinstance(ticket.get("config"), dict) else {}
        msg_cfg = cfg.get("mensagem_fechamento", {}) if isinstance(cfg.get("mensagem_fechamento"), dict) else dict(_DEFAULT_CLOSE_MESSAGE)
        titulo = _render_template(msg_cfg.get("titulo", _DEFAULT_CLOSE_MESSAGE["titulo"]), **values)
        descricao = _render_template(msg_cfg.get("descricao", _DEFAULT_CLOSE_MESSAGE["descricao"]), **values)
        rodape = _render_template(msg_cfg.get("rodape", _DEFAULT_CLOSE_MESSAGE["rodape"]), **values)

        text = "\n".join([p for p in [descricao, rodape] if p]).strip()

        parts: List[ui.UIComponent] = [
            _section_with_thumb(f"**{titulo}**", user),
            ui.Separator(),
            ui.TextDisplay(text or " "),
        ]
        if url:
            parts.append(ui.Separator())
            parts.append(ui.ActionRow(ui.Button(label="Abrir contexto", url=url, emoji=arrow)))  # noqa: F403

        components = [ui.Container(*parts)]
        try:
            await user.send(components=components, allowed_mentions=disnake.AllowedMentions(users=True, roles=False, everyone=False))
        except Exception:
            pass

    async def _send_close_log(
        self,
        *,
        guild: disnake.Guild,
        ticket: Dict[str, Any],
        categoria: Dict[str, Any],
        values: Dict[str, Any],
        url: str,
        auto: bool,
        channel: Optional[Union[disnake.TextChannel, disnake.Thread]],
    ) -> None:
        log_channel_id = self._logs_channel_id()
        if not log_channel_id:
            return
        log_channel = guild.get_channel(log_channel_id)
        if not isinstance(log_channel, disnake.TextChannel):
            return

        cfg = ticket.get("config", {}) if isinstance(ticket.get("config"), dict) else {}
        msg_cfg = cfg.get("mensagem_fechamento_logs", {}) if isinstance(cfg.get("mensagem_fechamento_logs"), dict) else dict(_DEFAULT_CLOSE_LOG_MESSAGE)
        titulo = _render_template(msg_cfg.get("titulo", _DEFAULT_CLOSE_LOG_MESSAGE["titulo"]), **values)
        descricao = _render_template(msg_cfg.get("descricao", _DEFAULT_CLOSE_LOG_MESSAGE["descricao"]), **values)
        auto_tag = " (auto-close)" if auto else ""

        chan_text = channel.mention if channel else "`Canal indisponível`"
        body = (
            f"{config2} **Ticket:** `{ticket.get('nome','Ticket')}`\n"  # noqa: F403
            f"{diretorio} **Categoria:** `{categoria.get('nome','Categoria')}`\n"  # noqa: F403
            f"{users} **Usuário:** {values.get('usuario','')} (`{values.get('id','')}`)\n"  # noqa: F403
            f"{config2} **Fechado por:** {values.get('fechado_por','')}\n"  # noqa: F403
            f"{mensagem} **Motivo:** `{values.get('motivo') or 'Sem motivo'}`{auto_tag}\n"  # noqa: F403
            f"{canal} **Canal:** {chan_text}"  # noqa: F403
        )

        parts: List[ui.UIComponent] = [
            _section_with_thumb(f"**{titulo}**\n-# {descricao}", guild),
            ui.Separator(),
            ui.TextDisplay(body),
        ]
        if url:
            parts.append(ui.Separator())
            parts.append(ui.ActionRow(ui.Button(label="Abrir contexto", url=url, emoji=arrow)))  # noqa: F403
        components = [ui.Container(*parts)]
        try:
            await log_channel.send(components=components, allowed_mentions=disnake.AllowedMentions(users=True, roles=True, everyone=False))
        except Exception:
            pass

    async def _finalize_channel(self, channel: Union[disnake.TextChannel, disnake.Thread], *, action: str) -> None:
        if isinstance(channel, disnake.Thread):
            if action == "deletar":
                try:
                    await channel.delete()
                    return
                except Exception:
                    pass
            try:
                await channel.edit(archived=True, locked=True)
            except Exception:
                pass
            return

        if action == "deletar":
            try:
                await channel.delete()
                return
            except Exception:
                pass

        try:
            overwrites = channel.overwrites
            for target, overwrite in overwrites.items():
                if isinstance(target, (disnake.Member, disnake.Role)):
                    overwrite.send_messages = False
            await channel.edit(overwrites=overwrites, name=f"fechado-{channel.name}"[:100])
        except Exception:
            pass

    @tasks.loop(minutes=1)
    async def autoclose_loop(self) -> None:
        await self.bot.wait_until_ready()
        now = time_mod.time()

        async with self._open_lock:
            items = list(self._open_tickets.items())

        to_warn: List[str] = []
        to_close: List[str] = []

        for open_id, record in items:
            ticket_id = str(record.get("ticketID"))
            cat_id = str(record.get("categoriaID"))
            ticket = await self._get_ticket(ticket_id)
            categoria = await self._get_category(ticket_id, cat_id)
            if not ticket or not categoria:
                continue
            cfg = ticket.get("config", {}) if isinstance(ticket.get("config"), dict) else {}
            autoclose = cfg.get("autoclose", {}) if isinstance(cfg.get("autoclose"), dict) else dict(_DEFAULT_AUTOCLOSE_CONFIG)
            if not autoclose.get("ativado"):
                continue

            last_activity = record.get("last_activity", record.get("created_at", now))
            try:
                last_activity_f = float(last_activity)
            except Exception:
                last_activity_f = now
            elapsed = max(0.0, now - last_activity_f)

            close_after = int(autoclose.get("inatividade_minutos", 1440)) * 60
            warn_before = int(autoclose.get("aviso_minutos", 60)) * 60
            warn_at = max(0, close_after - warn_before)

            if elapsed >= close_after:
                to_close.append(open_id)
            elif warn_before > 0 and not bool(record.get("warn_sent", False)) and elapsed >= warn_at:
                to_warn.append(open_id)

        for open_id in to_warn:
            await self._send_autoclose_warning(open_id)

        for open_id in to_close:
            await self._autoclose_ticket(open_id)

    async def _send_autoclose_warning(self, open_id: str) -> None:
        record = self._open_tickets.get(open_id)
        if not record:
            return
        guild = self._resolve_guild_from_record(record)
        if not guild:
            return
        ticket = await self._get_ticket(str(record.get("ticketID")))
        categoria = await self._get_category(str(record.get("ticketID")), str(record.get("categoriaID")))
        if not ticket or not categoria:
            return
        cfg = ticket.get("config", {}) if isinstance(ticket.get("config"), dict) else {}
        msg_cfg = cfg.get("mensagem_autoclose_aviso", {}) if isinstance(cfg.get("mensagem_autoclose_aviso"), dict) else dict(_DEFAULT_AUTOCLOSE_WARNING_MESSAGE)

        user = await self._resolve_member(guild, int(record["user_id"]))
        url = await self._record_ticket_url(record, guild=guild)
        values = await self._template_values(guild=guild, ticket=ticket, categoria=categoria, user_id=int(record["user_id"]))
        titulo = _render_template(msg_cfg.get("titulo", _DEFAULT_AUTOCLOSE_WARNING_MESSAGE["titulo"]), **values)
        descricao = _render_template(msg_cfg.get("descricao", _DEFAULT_AUTOCLOSE_WARNING_MESSAGE["descricao"]), **values)

        text = "\n".join([p for p in [descricao] if p]).strip()
        parts: List[ui.UIComponent] = [
            _section_with_thumb(f"**{titulo}**", guild),
            ui.Separator(),
            ui.TextDisplay(text or " "),
        ]
        if url:
            parts.append(ui.Separator())
            parts.append(ui.ActionRow(ui.Button(label="Abrir ticket", url=url, emoji=arrow)))  # noqa: F403
        components = [ui.Container(*parts)]

        channel = await self._resolve_channel(guild, int(record["channel_id"]))
        mention_line = user.mention if user else f"<@{int(record['user_id'])}>"
        components_to_send = ([ui.TextDisplay(mention_line)] + components) if mention_line else components
        try:
            if channel:
                await channel.send(
                    components=components_to_send,
                    allowed_mentions=disnake.AllowedMentions(users=True, roles=False, everyone=False),
                )
        except Exception:
            pass
        try:
            if user:
                await user.send(components=components, allowed_mentions=disnake.AllowedMentions(users=True, roles=False, everyone=False))
        except Exception:
            pass

        async with self._open_lock:
            if open_id in self._open_tickets:
                self._open_tickets[open_id]["warn_sent"] = True
                self._mark_open_dirty()

    async def _autoclose_ticket(self, open_id: str) -> None:
        record = self._open_tickets.get(open_id)
        if not record:
            return
        guild = self._resolve_guild_from_record(record)
        if not guild:
            async with self._open_lock:
                self._open_tickets.pop(open_id, None)
                self._channel_to_open.pop(int(record["channel_id"]), None)
                self._mark_open_dirty()
            return

        ticket = await self._get_ticket(str(record.get("ticketID")))
        categoria = await self._get_category(str(record.get("ticketID")), str(record.get("categoriaID")))
        if not ticket or not categoria:
            async with self._open_lock:
                self._open_tickets.pop(open_id, None)
                self._channel_to_open.pop(int(record["channel_id"]), None)
                self._mark_open_dirty()
            return

        await self._close_ticket_internal(
            open_id=open_id,
            record=record,
            ticket=ticket,
            categoria=categoria,
            closed_by=None,
            reason="Fechado por inatividade",
            auto=True,
        )

        async with self._open_lock:
            self._open_tickets.pop(open_id, None)
            self._channel_to_open.pop(int(record["channel_id"]), None)
            self._mark_open_dirty()

    @commands.Cog.listener()
    async def on_message(self, message: disnake.Message) -> None:
        if message.author.bot or not message.guild:
            return
        open_id = self._channel_to_open.get(message.channel.id)
        if not open_id:
            return
        async with self._open_lock:
            record = self._open_tickets.get(open_id)
            if not record:
                return
            record["last_activity"] = time_mod.time()
            record["warn_sent"] = False
            self._open_tickets[open_id] = record
            self._mark_open_dirty()

        try:
            from Functions.Tickets import meta as ticket_meta
            ticket_meta.update_ticket_meta(message.channel.id, {"last_activity": time_mod.time()})
        except Exception:
            pass

    @commands.Cog.listener("on_button_click")
    async def on_button_click(self, inter: disnake.MessageInteraction) -> None:
        cid = getattr(inter.component, "custom_id", "") or ""
        with audit_context(inter=inter, source="panel.ticket", extra={"custom_id": cid}):
    
            scope = _ticket_scope_for_custom_id(cid)
            if scope:
                ok, reason = _avaliar_ticket_scope(inter.user.id, scope)
                if not ok:
                    return await inter.response.send_message(components=_error_components(inter, reason), ephemeral=True)
    
            if _is_ticket_custom_id(cid) and not _is_ticket_public_action(cid):
                ok, reason = verificar_acesso_sistema(inter.user.id, "ticket")
                if not ok:
                    return await inter.response.send_message(components=_error_components(inter, reason), ephemeral=True)
            if cid == "GerenciarPainelTicket":
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                await _v2_edit_response(inter, _loading_components(inter, "Carregando..."))
                panel = await self.build_admin_home(inter)
                return await _v2_edit_original(inter, panel)
    
            if cid == "RecarregarPainelTickets":
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                await _v2_edit_response(inter, _loading_components(inter, "Recarregando..."))
                await self._reload_open_cache()
                panel = await self.build_admin_home(inter)
                return await _v2_edit_original(inter, panel)
    
            if cid == "CriarTicket":
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                return await inter.response.send_modal(CreateTicketModal(self))
    
            if cid.startswith("GerenciarTicket_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                await _v2_edit_response(inter, _loading_components(inter, "Carregando..."))
                panel = await self.build_ticket_overview(inter, ticket_id)
                return await _v2_edit_original(inter, panel)
    
            if cid.startswith("EditarTicket_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)
                return await inter.response.send_modal(EditTicketModal(self, ticket_id, ticket_data))
    
            if cid.startswith("ConfigTicket_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                await _v2_edit_response(inter, _loading_components(inter, "Carregando..."))
                panel = await self.build_ticket_config_panel(inter, ticket_id)
                return await _v2_edit_original(inter, panel)
    
            if cid.startswith("ConfigTicketAvancado_") or cid.startswith("PainelTicketAvancado_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                await _v2_edit_response(inter, _loading_components(inter, "Carregando..."))
                panel = await self.build_ticket_advanced_panel(inter, ticket_id)
                return await _v2_edit_original(inter, panel)
    
            if cid.startswith("TicketHorario_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket nao encontrado."), ephemeral=True)
                return await inter.response.send_modal(OfficeHoursModal(self, ticket_id, ticket_data.get("config", {})))
    
            if cid.startswith("TicketVerificacao_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket nao encontrado."), ephemeral=True)
                return await inter.response.send_modal(VerificationModal(self, ticket_id, ticket_data.get("config", {})))
    
            if cid.startswith("TicketTranscripts_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket nao encontrado."), ephemeral=True)
                return await inter.response.send_modal(TranscriptsModal(self, ticket_id, ticket_data.get("config", {})))
    
            if cid.startswith("TicketIAApi_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                return await inter.response.send_modal(AIAPIConfigModal(self, ticket_id))
    
            if cid.startswith("TicketIA_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket nao encontrado."), ephemeral=True)
                return await inter.response.send_modal(AIConfigModal(self, ticket_id, ticket_data.get("config", {})))
    
            if cid.startswith("TicketPaineis_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                await _v2_edit_response(inter, _loading_components(inter, "Carregando..."))
                panel = await self.build_ticket_panels_panel(inter, ticket_id)
                return await _v2_edit_original(inter, panel)
    
            if cid.startswith("TicketMensagensExtras_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                await _v2_edit_response(inter, _loading_components(inter, "Carregando..."))
                panel = await self.build_ticket_extra_messages_panel(inter, ticket_id)
                return await _v2_edit_original(inter, panel)
    
            if cid.startswith("EditarMensagensExtrasUsers_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket nao encontrado."), ephemeral=True)
                return await inter.response.send_modal(ExtraMessagesUsersModal(self, ticket_id, ticket_data.get("config", {})))
    
            if cid.startswith("EditarMensagensExtrasNotify_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket nao encontrado."), ephemeral=True)
                return await inter.response.send_modal(ExtraMessagesNotifyModal(self, ticket_id, ticket_data.get("config", {})))
    
            if cid.startswith("EditarMensagensExtrasCalls_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket nao encontrado."), ephemeral=True)
                return await inter.response.send_modal(ExtraMessagesCallsModal(self, ticket_id, ticket_data.get("config", {})))
    
            if cid.startswith("EditarMensagensExtras_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket nao encontrado."), ephemeral=True)
                return await inter.response.send_modal(ExtraMessagesGeneralModal(self, ticket_id, ticket_data.get("config", {})))
    
            if cid.startswith("TicketFechamento_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket nao encontrado."), ephemeral=True)
                ticket_data = _normalize_ticket(ticket_data)
                close_cfg = ticket_data.get("config", {}).get("fechamento", {})
                new_value = not bool(close_cfg.get("motivo_obrigatorio", False))
                await self.update_ticket_close_prefs(ticket_id=ticket_id, require_reason=new_value)
                panel = await self.build_ticket_advanced_panel(inter, ticket_id)
                return await _v2_edit_original(inter, panel)
    
            if cid.startswith("TicketFormularioCategoria_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
                parts = cid.split("_")
                if len(parts) < 3:
                    return
                ticket_id = parts[1]
                category_id = parts[2]
                cat = await self._get_category(ticket_id, category_id)
                if not cat:
                    return await inter.response.send_message(components=_error_components(inter, "Categoria nao encontrada."), ephemeral=True)
                form_list = cat.get("formulario", []) if isinstance(cat.get("formulario"), list) else []
                return await inter.response.send_modal(CategoryFormModal(self, ticket_id, category_id, form_list))
    
            if cid.startswith("ClearCatBlocked_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
                parts = cid.split("_")
                if len(parts) < 3:
                    return
                await self.clear_category_blocked_roles(inter, parts[1], parts[2])
    
            if cid.startswith("CategoriaTicket_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissoes."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket nao encontrado."), ephemeral=True)
                cfg = ticket_data.get("config", {})
                await _v2_edit_response(inter, _loading_components(inter, "Carregando..."))
                panel = self.build_category_channel_panel(inter, ticket_id, cfg)
                return await _v2_edit_original(inter, panel)
    
            if cid.startswith("LimparCategoriaTicket_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissoes."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
                await self.update_ticket_category_parent(ticket_id, None)
                panel = await self.build_ticket_config_panel(inter, ticket_id)
                return await _v2_edit_original(inter, panel)
    
            if cid.startswith("EditarConfigGeral_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)
                cfg = ticket_data.get("config", {})
                return await inter.response.send_modal(GeneralConfigModal(self, ticket_id, cfg))
    
            if cid.startswith("EditarAutoClose_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)
                cfg = ticket_data.get("config", {})
                return await inter.response.send_modal(AutoCloseConfigModal(self, ticket_id, cfg))
    
            if cid.startswith("MensagensTicket_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                await _v2_edit_response(inter, _loading_components(inter, "Carregando..."))
                panel = await self.build_ticket_messages_panel(inter, ticket_id)
                return await _v2_edit_original(inter, panel)
    
            if cid.startswith("EditarMsgPublica_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)
                return await inter.response.send_modal(PublicMessageModal(self, ticket_id, ticket_data.get("config", {})))
    
            if cid.startswith("EditarMsgAbertura_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)
                return await inter.response.send_modal(OpenMessageModal(self, ticket_id, ticket_data.get("config", {})))
    
            if cid.startswith("EditarMsgLogs_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)
                return await inter.response.send_modal(OpenLogMessageModal(self, ticket_id, ticket_data.get("config", {})))
    
            if cid.startswith("EditarMsgLembrete_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)
                return await inter.response.send_modal(ReminderMessageModal(self, ticket_id, ticket_data.get("config", {})))
    
            if cid.startswith("EditarMsgFechamentoLogs_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)
                return await inter.response.send_modal(CloseLogMessageModal(self, ticket_id, ticket_data.get("config", {})))
    
            if cid.startswith("EditarMsgFechamento_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)
                return await inter.response.send_modal(CloseMessageModal(self, ticket_id, ticket_data.get("config", {})))
    
            if cid.startswith("EditarMsgAutoClose_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket não encontrado."), ephemeral=True)
                return await inter.response.send_modal(AutoCloseWarningMessageModal(self, ticket_id, ticket_data.get("config", {})))
    
            if cid.startswith("PermissoesTicket_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                await _v2_edit_response(inter, _loading_components(inter, "Carregando..."))
                panel = await self.build_ticket_permissions_panel(inter, ticket_id)
                return await _v2_edit_original(inter, panel)
    
            if cid.startswith("ToggleUserClose_"):
                ticket_id = cid.split("_", 1)[1]
                return await self.toggle_user_close(inter, ticket_id)
    
            if cid.startswith("ClearStaffRoles_"):
                ticket_id = cid.split("_", 1)[1]
                return await self.clear_staff_roles(inter, ticket_id)
    
            if cid.startswith("CategoriasTicket_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                await _v2_edit_response(inter, _loading_components(inter, "Carregando..."))
                panel = await self.build_categories_panel(inter, ticket_id)
                return await _v2_edit_original(inter, panel)
    
            if cid.startswith("CriarCategoria_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                return await inter.response.send_modal(CreateCategoryModal(self, ticket_id))
    
            if cid.startswith("EditarCategoria_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                parts = cid.split("_")
                if len(parts) < 3:
                    return
                ticket_id = parts[1]
                category_id = parts[2]
                cat = await self._get_category(ticket_id, category_id)
                if not cat:
                    return await inter.response.send_message(components=_error_components(inter, "Categoria não encontrada."), ephemeral=True)
                return await inter.response.send_modal(EditCategoryModal(self, ticket_id, category_id, cat))
    
            if cid.startswith("PermissoesCategoria_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                parts = cid.split("_")
                if len(parts) < 3:
                    return
                ticket_id = parts[1]
                category_id = parts[2]
                await _v2_edit_response(inter, _loading_components(inter, "Carregando..."))
                panel = await self.build_category_permissions_panel(inter, ticket_id, category_id)
                return await _v2_edit_original(inter, panel)
    
            if cid.startswith("ClearCatAllowed_"):
                parts = cid.split("_")
                if len(parts) < 3:
                    return
                return await self.clear_category_allowed_roles(inter, parts[1], parts[2])
    
            if cid.startswith("ClearCatMentions_"):
                parts = cid.split("_")
                if len(parts) < 3:
                    return
                return await self.clear_category_mention_roles(inter, parts[1], parts[2])
    
            if cid.startswith("ApagarCategoria_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                parts = cid.split("_")
                if len(parts) < 3:
                    return
                return await self.delete_category(inter, parts[1], parts[2])
    
            if cid.startswith("ApagarTicket_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                return await self.request_delete_ticket(inter, ticket_id)
    
            if cid.startswith("ConfirmarApagarTicket_"):
                ticket_id = cid.split("_", 1)[1]
                return await self.confirm_delete_ticket(inter, ticket_id)
    
            if cid.startswith("PreviewTicket_"):
                ticket_id = cid.split("_", 1)[1]
                return await self.preview_ticket_panel(inter, ticket_id)
    
            if cid.startswith("EnviarTicket_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                return await inter.response.send_message(components=self.build_send_prompt(inter, ticket_id), ephemeral=True)
    
            if cid.startswith("SincronizarTicket_"):
                ticket_id = cid.split("_", 1)[1]
                return await self.sync_ticket_panels(inter, ticket_id)
    
            if cid.startswith("AbrirTicketCategoria_"):
                parts = cid.split("_")
                if len(parts) < 3:
                    return
                ticket_id = parts[1]
                category_id = parts[2]
                return await self.open_ticket_interaction(inter, ticket_id, category_id)
    
            if cid.startswith("TicketLembrar_"):
                open_id = cid.split("_", 1)[1]
                return await self.remind_user(inter, open_id)
    
            if cid.startswith("TicketAssumir_"):
                open_id = cid.split("_", 1)[1]
                return await self.claim_ticket(inter, open_id)
    
            if cid.startswith("TicketFechar_"):
                open_id = cid.split("_", 1)[1]
                return await inter.response.send_modal(CloseTicketModal(self, open_id))
    
            if cid.startswith("LembrarUsuario_"):
                open_id = cid.split("_", 1)[1]
                return await self.remind_user(inter, open_id)
    
            if cid.startswith("ApagarTicketAberto_"):
                open_id = cid.split("_", 1)[1]
                return await inter.response.send_modal(CloseTicketModal(self, open_id))
    
    @commands.Cog.listener("on_dropdown")
    async def on_dropdown(self, inter: disnake.MessageInteraction) -> None:
        cid = getattr(inter.component, "custom_id", "") or ""
        with audit_context(inter=inter, source="panel.ticket", extra={"custom_id": cid}):
    
            scope = _ticket_scope_for_custom_id(cid)
            if scope:
                ok, reason = _avaliar_ticket_scope(inter.user.id, scope)
                if not ok:
                    return await inter.response.send_message(components=_error_components(inter, reason), ephemeral=True)
    
            if _is_ticket_custom_id(cid) and not _is_ticket_public_action(cid):
                ok, reason = verificar_acesso_sistema(inter.user.id, "ticket")
                if not ok:
                    return await inter.response.send_message(components=_error_components(inter, reason), ephemeral=True)
            if cid == "GerenciarTicket":
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = inter.values[0]
                if ticket_id == "__none__":
                    return await inter.response.send_message(components=_error_components(inter, "Nenhum ticket disponível."), ephemeral=True)
                await _v2_edit_response(inter, _loading_components(inter, "Carregando..."))
                panel = await self.build_ticket_overview(inter, ticket_id)
                return await _v2_edit_original(inter, panel)
    
            if cid.startswith("GerenciarCategoriasTicket_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissões."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                category_id = inter.values[0]
                if category_id == "__none__":
                    return await inter.response.send_message(components=_error_components(inter, "Nenhuma categoria disponível."), ephemeral=True)
                await _v2_edit_response(inter, _loading_components(inter, "Carregando..."))
                panel = await self.build_category_overview(inter, ticket_id, category_id)
                return await _v2_edit_original(inter, panel)
    
            if cid.startswith("SelecionarCanalTicket_"):
                ticket_id = cid.split("_", 1)[1]
                try:
                    channel_id = int(inter.values[0])
                except Exception:
                    return await inter.response.send_message(components=_error_components(inter, "Canal inválido."), ephemeral=True)
                return await self.send_ticket_panel(inter, ticket_id, channel_id)
    
    
            if cid.startswith("SelecionarCategoriaTicket_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissoes."), ephemeral=True)
                ticket_id = cid.split("_", 1)[1]
                try:
                    categoria_id = int(inter.values[0])
                except Exception:
                    return await inter.response.send_message(components=_error_components(inter, "Categoria invalida."), ephemeral=True)
                await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
                await self.update_ticket_category_parent(ticket_id, categoria_id)
                panel = await self.build_ticket_config_panel(inter, ticket_id)
                return await _v2_edit_original(inter, panel)
            if cid.startswith("PermStaffRoles_"):
                ticket_id = cid.split("_", 1)[1]
                return await self.set_staff_roles(inter, ticket_id, list(inter.values))
    
            if cid.startswith("SalvarPaineisTicket_"):
                if not isinstance(inter.user, disnake.Member) or not self._is_admin(inter.user):
                    return await inter.response.send_message(components=_error_components(inter, "Faltam permissA?es."), ephemeral=True)
                parts = cid.split("_", 2)
                if len(parts) < 3:
                    return
                ticket_id = parts[1]
                target = parts[2]
                ticket_data = await self._get_ticket(ticket_id)
                if not ticket_data:
                    return await inter.response.send_message(components=_error_components(inter, "Ticket nao encontrado."), ephemeral=True)
                ticket_data = _normalize_ticket(ticket_data)
                cfg = ticket_data.get("config", {})
                att_cfg = cfg.get("painel_atendente", {}) if isinstance(cfg.get("painel_atendente"), dict) else {}
                user_cfg = cfg.get("painel_usuario", {}) if isinstance(cfg.get("painel_usuario"), dict) else {}
                disabled_staff = att_cfg.get("botoes_desativados", []) if isinstance(att_cfg.get("botoes_desativados"), list) else []
                disabled_user = user_cfg.get("botoes_desativados", []) if isinstance(user_cfg.get("botoes_desativados"), list) else []
    
                values = [v for v in list(inter.values) if v and v != "__none__"]
                try:
                    from Functions.Tickets import panels as ticket_panels
                    staff_keys = set(ticket_panels.TEAM_BUTTONS.keys())
                    user_keys = set(ticket_panels.MEMBER_BUTTONS.keys())
                except Exception:
                    staff_keys = set()
                    user_keys = set()
    
                if target == "staff":
                    if staff_keys:
                        disabled_staff = [v for v in values if v in staff_keys]
                    else:
                        disabled_staff = list(values)
                elif target == "user":
                    if user_keys:
                        disabled_user = [v for v in values if v in user_keys]
                    else:
                        disabled_user = list(values)
                else:
                    return
    
                await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
                ok = await self.update_ticket_panels(ticket_id=ticket_id, disabled_staff=disabled_staff, disabled_user=disabled_user)
                if not ok:
                    return await _v2_edit_original(inter, _error_components(inter, "Nao foi possivel salvar."))
                panel = await self.build_ticket_panels_panel(inter, ticket_id)
                return await _v2_edit_original(inter, panel)
    
            if cid.startswith("CatAllowedRoles_"):
                parts = cid.split("_")
                if len(parts) < 3:
                    return
                return await self.set_category_allowed_roles(inter, parts[1], parts[2], list(inter.values))
    
            if cid.startswith("CatMentionRoles_"):
                parts = cid.split("_")
                if len(parts) < 3:
                    return
                return await self.set_category_mention_roles(inter, parts[1], parts[2], list(inter.values))
    
            if cid.startswith("CatBlockedRoles_"):
                parts = cid.split("_")
                if len(parts) < 3:
                    return
                return await self.set_category_blocked_roles(inter, parts[1], parts[2], list(inter.values))
    
            if cid.startswith("AbrirCategoriaDropdown_"):
                ticket_id = cid.split("_", 1)[1]
                category_id = inter.values[0]
                if category_id == "__none__":
                    return await inter.response.send_message(components=_error_components(inter, "Nenhuma categoria disponível."), ephemeral=True)
                return await self.open_ticket_interaction(inter, ticket_id, category_id)
    
    
def setup(bot: commands.Bot) -> None:
    bot.add_cog(TicketSystem(bot))
