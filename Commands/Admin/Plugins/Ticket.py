import disnake
import json
import re
from datetime import datetime
import random
import string
import time
from typing import Any, Dict, List, Optional

from disnake.ext import commands
from disnake import *
from disnake import ui

from Functions.CarregarEmojis import *  # noqa: F403
from Functions.VerificarPerms import *  # noqa: F403
from Functions.Config.Repostagem.Ticket import *  # noqa: F403


_CUSTOM_EMOJI_RE = re.compile(r"^<a?:\\w+:\\d+>$")
_TICKET_DB_PATH = "Database/Tickets/ticket.json"
_TICKETS_OPEN_PATH = "Database/Tickets/ticketsAbertos.json"
_OPEN_TICKET_LOCKS: Dict[int, float] = {}
_OPEN_TICKET_LOCK_TTL = 12.0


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
_DEFAULT_LOG_MESSAGE = {
    "titulo": "Ticket Aberto",
    "descricao": "Um usuário abriu um ticket. Veja os detalhes abaixo.",
}


def _pick_custom_emoji(raw: Optional[str], fallback: str) -> str:
    if raw and _CUSTOM_EMOJI_RE.fullmatch(str(raw).strip()):
        return str(raw).strip()
    return fallback


def _format_optional_text(value: Optional[str], empty_label: str) -> str:
    if not value or not str(value).strip():
        return f"{negativo} `{empty_label}`"  # noqa: F403
    return str(value).strip()


def _panel_accent(hex_color: Optional[str] = None) -> disnake.Colour:
    if isinstance(hex_color, str):
        hx = hex_color.strip().lstrip("#")
        if re.fullmatch(r"[0-9a-fA-F]{6}", hx):
            return disnake.Colour(int(hx, 16))
    return disnake.Colour(0x00FFFF)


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


def _section_with_thumb(
    text: str,
    inter_or_guild: Any,
    *,
    thumb_url: str = "",
) -> ui.UIComponent:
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
            accent_colour=_panel_accent(),
        )
    ]


def _success_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{positivo} **{text}**", inter_or_guild),  # noqa: F403
            accent_colour=disnake.Colour(0x57F287),
        )
    ]


def _error_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{negativo} **{text}**", inter_or_guild),  # noqa: F403
            accent_colour=disnake.Colour(0xED4245),
        )
    ]


def _success_link_components(
    inter_or_guild: Any, text: str, *, url: str, label: str
) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{positivo} **{text}**", inter_or_guild),  # noqa: F403
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    label=label,
                    url=url,
                    emoji=arrow,  # noqa: F403
                )
            ),
            accent_colour=disnake.Colour(0x57F287),
        )
    ]


def _load_open_tickets() -> Dict[str, Any]:
    try:
        with open(_TICKETS_OPEN_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _save_open_tickets(data: Dict[str, Any]) -> None:
    try:
        with open(_TICKETS_OPEN_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
    except Exception:
        pass


def _acquire_open_lock(user_id: int) -> bool:
    now = time.time()
    last = _OPEN_TICKET_LOCKS.get(user_id)
    if last and now - last < _OPEN_TICKET_LOCK_TTL:
        return False
    _OPEN_TICKET_LOCKS[user_id] = now
    return True


def _release_open_lock(user_id: int) -> None:
    _OPEN_TICKET_LOCKS.pop(user_id, None)


def _normalize_ticket_config(ticket: Dict[str, Any]) -> Dict[str, Any]:
    cfg = ticket.get("config")
    if not isinstance(cfg, dict):
        cfg = {}
    cfg.setdefault("max_abertos_por_usuario", 1)
    cfg.setdefault("mention_suporte", True)
    cfg.setdefault("modo_selecao", "dropdown")
    cfg.setdefault("thread_template", "{categoria}・{usuario}・{id}")

    msg_publica = cfg.get("mensagem_publica")
    if not isinstance(msg_publica, dict):
        msg_publica = {}
    for key, value in _DEFAULT_PUBLIC_MESSAGE.items():
        msg_publica.setdefault(key, value)
    cfg["mensagem_publica"] = msg_publica

    msg_abertura = cfg.get("mensagem_abertura")
    if not isinstance(msg_abertura, dict):
        msg_abertura = {}
    for key, value in _DEFAULT_OPEN_MESSAGE.items():
        msg_abertura.setdefault(key, value)
    cfg["mensagem_abertura"] = msg_abertura

    msg_logs = cfg.get("mensagem_logs")
    if not isinstance(msg_logs, dict):
        msg_logs = {}
    for key, value in _DEFAULT_LOG_MESSAGE.items():
        msg_logs.setdefault(key, value)
    cfg["mensagem_logs"] = msg_logs

    try:
        cfg["max_abertos_por_usuario"] = max(1, int(cfg.get("max_abertos_por_usuario", 1)))
    except Exception:
        cfg["max_abertos_por_usuario"] = 1
    cfg["mention_suporte"] = bool(cfg.get("mention_suporte", True))
    if cfg.get("modo_selecao") not in ("dropdown", "botoes"):
        cfg["modo_selecao"] = "dropdown"

    ticket["config"] = cfg
    return cfg


def _render_template(text: Optional[str], **values: Any) -> str:
    if not text:
        return ""
    rendered = str(text)
    for key, value in values.items():
        rendered = rendered.replace(f"{{{key}}}", str(value))
    return rendered.strip()

def ObterDatabase() -> Dict[str, Any]:
    try:
        with open(_TICKET_DB_PATH, "r", encoding="utf-8") as f:
            db = json.load(f)
    except Exception:
        db = {}
    return db if isinstance(db, dict) else {}

def ObterTicket(ticketID: str) -> Optional[Dict[str, Any]]:
    db = ObterDatabase()
    ticket = db.get(ticketID)
    if not isinstance(ticket, dict):
        return None

    cfg = _normalize_ticket_config(ticket)
    db[ticketID] = ticket
    try:
        with open(_TICKET_DB_PATH, "w", encoding="utf-8") as f:
            json.dump(db, f, indent=4, ensure_ascii=False)
    except Exception:
        pass

    return ticket

def ObterCategoria(ticketID: str, categoriaID: str):
    ticket = ObterTicket(ticketID)
    if not ticket: return None

    try:
        return ticket["categorias"][categoriaID]
    except: return None

def ObterTicketAberto(ticketID: str):
    tickets = _load_open_tickets()
    ticket = tickets.get(ticketID)
    return ticket if isinstance(ticket, dict) else None

def GerarString():
    return ''.join(random.choices(string.ascii_letters + string.digits, k=13))

def ObterPainelTicket(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    db = ObterDatabase()

    header = (
        "**Gerenciar Tickets**\n"
        "-# Utilize este painel para gerenciar o sistema de ticket no seu servidor."
    )
    stats = f"{ticket} **Tickets cadastrados:** `{len(db)}`"  # noqa: F403

    options: List[disnake.SelectOption] = []
    for ticketID, ticketData in db.items():
        nome = str(ticketData.get("nome", "Ticket"))
        categorias = ticketData.get("categorias", {}) if isinstance(ticketData.get("categorias", {}), dict) else {}
        options.append(
            disnake.SelectOption(
                value=ticketID,
                label=nome[:100],
                description=f"Categorias: {len(categorias)}",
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
        placeholder="Selecione um ticket para gerenciar",
        options=options,
        disabled=len(db) == 0,
        min_values=1,
        max_values=1,
    )

    return [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(stats),
            ui.Separator(),
            ui.ActionRow(select),
            ui.ActionRow(
                ui.Button(
                    label="Criar Ticket",
                    emoji=mais2,  # noqa: F403
                    custom_id="CriarTicket",
                    style=disnake.ButtonStyle.success,
                ),
                ui.Button(
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id="PainelInicial",
                    style=disnake.ButtonStyle.secondary,
                ),
            ),
            accent_colour=_panel_accent(),
        )
    ]

class Ticket():
    class CriarTicket(disnake.ui.Modal):
        def __init__(self):
            components = [
                disnake.ui.TextInput(
                    label="Título",
                    custom_id="name",
                    style=TextInputStyle.short,
                ),
                disnake.ui.TextInput(
                    label="Descrição",
                    custom_id="description",
                    required=False,
                    style=TextInputStyle.paragraph,
                ),
                disnake.ui.TextInput(
                    label="Banner",
                    custom_id="banner",
                    placeholder="Coloque o URL do banner",
                    required=False,
                    style=TextInputStyle.long,
                ),
                disnake.ui.TextInput(
                    label="Ícone",
                    custom_id="icon",
                    placeholder="Coloque o URL do ícone",
                    required=False,
                    style=TextInputStyle.long,
                ),
                disnake.ui.TextInput(
                    label="Hex",
                    custom_id="hex",
                    placeholder="#FFFFFF",
                    min_length=7,
                    max_length=7,
                    required=False,
                    style=TextInputStyle.short,
                ),
            ]
            super().__init__(title="Criar Ticket", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            name = inter.text_values["name"]
            desc = inter.text_values["description"] or None
            banner = inter.text_values["banner"] or None
            icon = inter.text_values["icon"] or None
            hex = inter.text_values["hex"] or None

            def verificar_hex(cor: str) -> str | None:
                """Valida e formata um código hexadecimal para o formato 0xHEX."""
                if not re.fullmatch(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$", cor):
                    return None
                return "#" + cor[1:].upper()

            if hex:
                hex_formatado = verificar_hex(hex)
                if not hex_formatado:
                    await inter.response.send_message(
                        f"{negativo} O código hexadecimal fornecido é inválido. Use um formato como `#RRGGBB` ou `#RGB`.",
                        ephemeral=True
                    )
                    return
                hex = hex_formatado

            db = ObterDatabase()

            if len(db) >= 25:
                await inter.response.send_message(
                    components=_error_components(inter, "Você não pode ter mais que 25 tickets."),
                    ephemeral=True,
                )
                return

            ticket_id = GerarString()
            ticket_data = {
                "nome": name,
                "description": desc,
                "categorias": {},
                "embed": {
                    "hex": hex,
                    "banner": banner,
                    "icon": icon,
                },
                "ids": [],
                "config": {},
            }
            _normalize_ticket_config(ticket_data)
            db[ticket_id] = ticket_data

            with open("Database/Tickets/ticket.json", "w") as f:
                json.dump(db, f, indent=4)

            components = await Ticket.ObterPainel(inter, ticket_id)
            await inter.response.edit_message(content="", embeds=[], components=components)

    class EditarTicket(disnake.ui.Modal):
        def __init__(self, ticket_id: str):
            self.ticket_id = ticket_id

            db = ObterDatabase()
            ticket = db.get(ticket_id, {})

            nome = ticket.get("nome", "Sem título")
            descricao = ticket.get("description", "")
            banner = ticket.get("embed", {}).get("banner", "")
            icon = ticket.get("embed", {}).get("icon", "")
            hex = ticket.get("embed", {}).get("hex", "#FFFFFF")

            components = [
                disnake.ui.TextInput(
                    label="Título",
                    custom_id="name",
                    value=nome,
                    style=TextInputStyle.short,
                ),
                disnake.ui.TextInput(
                    label="Descrição",
                    custom_id="description",
                    value=descricao,
                    required=False,
                    style=TextInputStyle.paragraph,
                ),
                disnake.ui.TextInput(
                    label="Banner",
                    custom_id="banner",
                    placeholder="Coloque o URL do banner",
                    value=banner,
                    required=False,
                    style=TextInputStyle.long,
                ),
                disnake.ui.TextInput(
                    label="Ícone",
                    custom_id="icon",
                    placeholder="Coloque o URL do ícone",
                    value=icon,
                    required=False,
                    style=TextInputStyle.long,
                ),
                disnake.ui.TextInput(
                    label="Hex",
                    custom_id="hex",
                    placeholder="#FFFFFF",
                    value=hex,
                    min_length=7,
                    max_length=7,
                    required=False,
                    style=TextInputStyle.short,
                ),
            ]
            super().__init__(title="Editar Ticket", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            name = inter.text_values["name"]
            desc = inter.text_values["description"] or None
            banner = inter.text_values["banner"] or None
            icon = inter.text_values["icon"] or None
            hex = inter.text_values["hex"] or None

            def verificar_hex(cor: str) -> str | None:
                """Valida e formata um código hexadecimal para o formato 0xHEX."""
                if not re.fullmatch(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$", cor):
                    return None
                return "#" + cor[1:].upper()

            if hex:
                hex_formatado = verificar_hex(hex)
                if not hex_formatado:
                    await inter.response.send_message(
                        f"{negativo} O código hexadecimal fornecido é inválido. Use um formato como `#RRGGBB` ou `#RGB`.",
                        ephemeral=True
                    )
                    return
                hex = hex_formatado

            db = ObterDatabase()

            if self.ticket_id not in db:
                await inter.response.send_message(
                    components=_error_components(inter, "O ticket não foi encontrado!"),
                    ephemeral=True,
                )
                return

            db[self.ticket_id]["nome"] = name
            db[self.ticket_id]["description"] = desc
            db[self.ticket_id]["embed"]["hex"] = hex
            db[self.ticket_id]["embed"]["banner"] = banner
            db[self.ticket_id]["embed"]["icon"] = icon

            with open("Database/Tickets/ticket.json", "w") as f:
                json.dump(db, f, indent=4)

            components = await Ticket.ObterPainel(inter, self.ticket_id)
            await inter.response.edit_message(content="", embeds=[], components=components)

    class ConfigGeral(disnake.ui.Modal):
        def __init__(self, ticket_id: str):
            self.ticket_id = ticket_id
            ticket = ObterTicket(ticket_id) or {}
            cfg = _normalize_ticket_config(ticket) if isinstance(ticket, dict) else {}

            components = [
                disnake.ui.TextInput(
                    label="Limite por usuário",
                    custom_id="limit",
                    placeholder="1",
                    value=str(cfg.get("max_abertos_por_usuario", 1)),
                    style=TextInputStyle.short,
                    max_length=4,
                ),
                disnake.ui.TextInput(
                    label="Mencionar suporte (sim/nao)",
                    custom_id="mention",
                    placeholder="sim",
                    value="sim" if cfg.get("mention_suporte", True) else "nao",
                    style=TextInputStyle.short,
                    max_length=5,
                ),
                disnake.ui.TextInput(
                    label="Modo seleção (dropdown/botoes)",
                    custom_id="modo",
                    placeholder="dropdown",
                    value=str(cfg.get("modo_selecao", "dropdown")),
                    style=TextInputStyle.short,
                    max_length=10,
                ),
                disnake.ui.TextInput(
                    label="Template do canal",
                    custom_id="template",
                    placeholder="{categoria}・{usuario}・{id}",
                    value=str(cfg.get("thread_template", "{categoria}・{usuario}・{id}")),
                    style=TextInputStyle.short,
                    max_length=80,
                ),
            ]
            super().__init__(title="Configurações Gerais", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            db = ObterDatabase()
            ticket = db.get(self.ticket_id)
            if not isinstance(ticket, dict):
                return await inter.response.send_message(
                    components=_error_components(inter, "Ticket não encontrado."),
                    ephemeral=True,
                )

            cfg = _normalize_ticket_config(ticket)

            limit_raw = (inter.text_values.get("limit") or "").strip()
            mention_raw = (inter.text_values.get("mention") or "").strip().lower()
            modo_raw = (inter.text_values.get("modo") or "").strip().lower()
            template_raw = (inter.text_values.get("template") or "").strip()

            try:
                limit_val = max(1, int(limit_raw))
            except Exception:
                return await inter.response.send_message(
                    components=_error_components(inter, "Limite inválido. Use um número inteiro."),
                    ephemeral=True,
                )

            if mention_raw not in ("sim", "nao", "true", "false", "1", "0"):
                return await inter.response.send_message(
                    components=_error_components(inter, "Use sim/nao para mencionar suporte."),
                    ephemeral=True,
                )

            if modo_raw not in ("dropdown", "botoes"):
                return await inter.response.send_message(
                    components=_error_components(inter, "Modo inválido. Use dropdown ou botoes."),
                    ephemeral=True,
                )

            if not template_raw:
                template_raw = "{categoria}・{usuario}・{id}"

            cfg["max_abertos_por_usuario"] = limit_val
            cfg["mention_suporte"] = mention_raw in ("sim", "true", "1")
            cfg["modo_selecao"] = modo_raw
            cfg["thread_template"] = template_raw
            ticket["config"] = cfg

            db[self.ticket_id] = ticket
            with open(_TICKET_DB_PATH, "w", encoding="utf-8") as f:
                json.dump(db, f, indent=4, ensure_ascii=False)

            components = Ticket.ObterPainelConfig(inter, self.ticket_id)
            await inter.response.edit_message(content="", embeds=[], components=components)

    class ConfigMensagemPublica(disnake.ui.Modal):
        def __init__(self, ticket_id: str):
            self.ticket_id = ticket_id
            ticket = ObterTicket(ticket_id) or {}
            cfg = _normalize_ticket_config(ticket) if isinstance(ticket, dict) else {}
            msg = cfg.get("mensagem_publica", {})

            components = [
                disnake.ui.TextInput(
                    label="Título",
                    custom_id="title",
                    value=str(msg.get("titulo", "")),
                    style=TextInputStyle.short,
                    max_length=120,
                ),
                disnake.ui.TextInput(
                    label="Subtítulo",
                    custom_id="subtitle",
                    value=str(msg.get("subtitulo", "")),
                    style=TextInputStyle.paragraph,
                    max_length=500,
                ),
                disnake.ui.TextInput(
                    label="Rodapé",
                    custom_id="footer",
                    value=str(msg.get("rodape", "")),
                    required=False,
                    style=TextInputStyle.short,
                    max_length=120,
                ),
            ]
            super().__init__(title="Mensagem Pública", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            db = ObterDatabase()
            ticket = db.get(self.ticket_id)
            if not isinstance(ticket, dict):
                return await inter.response.send_message(
                    components=_error_components(inter, "Ticket não encontrado."),
                    ephemeral=True,
                )

            cfg = _normalize_ticket_config(ticket)
            cfg["mensagem_publica"] = {
                "titulo": (inter.text_values.get("title") or "").strip() or _DEFAULT_PUBLIC_MESSAGE["titulo"],
                "subtitulo": (inter.text_values.get("subtitle") or "").strip()
                or _DEFAULT_PUBLIC_MESSAGE["subtitulo"],
                "rodape": (inter.text_values.get("footer") or "").strip(),
            }
            ticket["config"] = cfg
            db[self.ticket_id] = ticket
            with open(_TICKET_DB_PATH, "w", encoding="utf-8") as f:
                json.dump(db, f, indent=4, ensure_ascii=False)

            components = Ticket.ObterPainelConfig(inter, self.ticket_id)
            await inter.response.edit_message(content="", embeds=[], components=components)

    class ConfigMensagemAbertura(disnake.ui.Modal):
        def __init__(self, ticket_id: str):
            self.ticket_id = ticket_id
            ticket = ObterTicket(ticket_id) or {}
            cfg = _normalize_ticket_config(ticket) if isinstance(ticket, dict) else {}
            msg = cfg.get("mensagem_abertura", {})

            components = [
                disnake.ui.TextInput(
                    label="Título",
                    custom_id="title",
                    value=str(msg.get("titulo", "")),
                    style=TextInputStyle.short,
                    max_length=120,
                ),
                disnake.ui.TextInput(
                    label="Descrição",
                    custom_id="desc",
                    value=str(msg.get("descricao", "")),
                    style=TextInputStyle.paragraph,
                    max_length=1000,
                ),
                disnake.ui.TextInput(
                    label="Rodapé",
                    custom_id="footer",
                    value=str(msg.get("rodape", "")),
                    required=False,
                    style=TextInputStyle.short,
                    max_length=120,
                ),
            ]
            super().__init__(title="Mensagem de Abertura", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            db = ObterDatabase()
            ticket = db.get(self.ticket_id)
            if not isinstance(ticket, dict):
                return await inter.response.send_message(
                    components=_error_components(inter, "Ticket não encontrado."),
                    ephemeral=True,
                )

            cfg = _normalize_ticket_config(ticket)
            cfg["mensagem_abertura"] = {
                "titulo": (inter.text_values.get("title") or "").strip() or _DEFAULT_OPEN_MESSAGE["titulo"],
                "descricao": (inter.text_values.get("desc") or "").strip()
                or _DEFAULT_OPEN_MESSAGE["descricao"],
                "rodape": (inter.text_values.get("footer") or "").strip(),
            }
            ticket["config"] = cfg
            db[self.ticket_id] = ticket
            with open(_TICKET_DB_PATH, "w", encoding="utf-8") as f:
                json.dump(db, f, indent=4, ensure_ascii=False)

            components = Ticket.ObterPainelConfig(inter, self.ticket_id)
            await inter.response.edit_message(content="", embeds=[], components=components)

    class ConfigMensagemLogs(disnake.ui.Modal):
        def __init__(self, ticket_id: str):
            self.ticket_id = ticket_id
            ticket = ObterTicket(ticket_id) or {}
            cfg = _normalize_ticket_config(ticket) if isinstance(ticket, dict) else {}
            msg = cfg.get("mensagem_logs", {})

            components = [
                disnake.ui.TextInput(
                    label="Título",
                    custom_id="title",
                    value=str(msg.get("titulo", "")),
                    style=TextInputStyle.short,
                    max_length=120,
                ),
                disnake.ui.TextInput(
                    label="Descrição",
                    custom_id="desc",
                    value=str(msg.get("descricao", "")),
                    style=TextInputStyle.paragraph,
                    max_length=600,
                ),
            ]
            super().__init__(title="Mensagem de Logs", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            db = ObterDatabase()
            ticket = db.get(self.ticket_id)
            if not isinstance(ticket, dict):
                return await inter.response.send_message(
                    components=_error_components(inter, "Ticket não encontrado."),
                    ephemeral=True,
                )

            cfg = _normalize_ticket_config(ticket)
            cfg["mensagem_logs"] = {
                "titulo": (inter.text_values.get("title") or "").strip() or _DEFAULT_LOG_MESSAGE["titulo"],
                "descricao": (inter.text_values.get("desc") or "").strip()
                or _DEFAULT_LOG_MESSAGE["descricao"],
            }
            ticket["config"] = cfg
            db[self.ticket_id] = ticket
            with open(_TICKET_DB_PATH, "w", encoding="utf-8") as f:
                json.dump(db, f, indent=4, ensure_ascii=False)

            components = Ticket.ObterPainelConfig(inter, self.ticket_id)
            await inter.response.edit_message(content="", embeds=[], components=components)

    @staticmethod
    def ObterPainelConfig(inter: disnake.MessageInteraction, ticketID: str) -> List[ui.UIComponent]:
        ticket = ObterTicket(ticketID)
        if not ticket:
            return _error_components(inter, "Ticket não encontrado.")

        cfg = _normalize_ticket_config(ticket)
        pub = cfg.get("mensagem_publica", {})
        abertura = cfg.get("mensagem_abertura", {})
        logs = cfg.get("mensagem_logs", {})

        placeholders = "`{usuario}` `{categoria}` `{ticket}` `{servidor}` `{id}`"
        header = f"**Configurações avançadas**\n-# Ticket: **{ticket.get('nome','Ticket')}**"
        summary = (
            f"{config3} **Geral**\n"  # noqa: F403
            f"-# Limite por usuário: `{cfg.get('max_abertos_por_usuario', 1)}`\n"
            f"-# Seleção: `{cfg.get('modo_selecao', 'dropdown')}`\n"
            f"-# Mencionar suporte: `{'Sim' if cfg.get('mention_suporte', True) else 'Não'}`\n"
            f"-# Template do canal: `{cfg.get('thread_template', '')}`\n\n"
            f"{mensagem} **Mensagem pública**\n"  # noqa: F403
            f"-# Título: `{pub.get('titulo','')}`\n"
            f"-# Subtítulo: `{pub.get('subtitulo','')}`\n"
            f"-# Rodapé: `{pub.get('rodape','')}`\n\n"
            f"{mensagem} **Mensagem de abertura**\n"  # noqa: F403
            f"-# Título: `{abertura.get('titulo','')}`\n"
            f"-# Descrição: `{abertura.get('descricao','')}`\n"
            f"-# Rodapé: `{abertura.get('rodape','')}`\n\n"
            f"{mensagem} **Mensagem de logs**\n"  # noqa: F403
            f"-# Título: `{logs.get('titulo','')}`\n"
            f"-# Descrição: `{logs.get('descricao','')}`\n\n"
            f"{config2} **Placeholders:** {placeholders}"  # noqa: F403
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(summary),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(
                        label="Editar geral",
                        emoji=config2,  # noqa: F403
                        custom_id=f"EditarConfigTicket_{ticketID}",
                        style=disnake.ButtonStyle.primary,
                    ),
                    ui.Button(
                        label="Mensagem pública",
                        emoji=mensagem,  # noqa: F403
                        custom_id=f"EditarMsgPublica_{ticketID}",
                        style=disnake.ButtonStyle.secondary,
                    ),
                    ui.Button(
                        label="Mensagem abertura",
                        emoji=mensagem,  # noqa: F403
                        custom_id=f"EditarMsgAbertura_{ticketID}",
                        style=disnake.ButtonStyle.secondary,
                    ),
                ),
                ui.ActionRow(
                    ui.Button(
                        label="Mensagem logs",
                        emoji=mensagem,  # noqa: F403
                        custom_id=f"EditarMsgLogs_{ticketID}",
                        style=disnake.ButtonStyle.secondary,
                    ),
                    ui.Button(
                        label="Voltar",
                        emoji=voltar,  # noqa: F403
                        custom_id=f"GerenciarTicket_{ticketID}",
                        style=disnake.ButtonStyle.secondary,
                    ),
                ),
                accent_colour=_panel_accent(ticket.get("embed", {}).get("hex")),
            )
        ]

    @staticmethod
    async def ObterPainel(inter: disnake.MessageInteraction, ticketID: str) -> List[ui.UIComponent]:
        ticket = ObterTicket(ticketID)

        with open("Database/Server/cargos.json") as f:
            cargos = json.load(f)
            cargo_suporte = cargos.get("suporte")

        if cargo_suporte:
            cargo_suporte = f"<@&{cargo_suporte}>"
        else:
            cargo_suporte = f"{negativo} `Não definido`"  # noqa: F403

        if not ticket:
            return _error_components(inter, "Ticket não encontrado.")

        cfg = _normalize_ticket_config(ticket)
        descricao = _format_optional_text(ticket.get("description"), "Não definida")
        icon_url = ticket.get("embed", {}).get("icon")
        banner_url = ticket.get("embed", {}).get("banner")
        hex_color = ticket.get("embed", {}).get("hex")

        icon_label = _format_optional_text(icon_url, "Não definido")
        banner_label = _format_optional_text(banner_url, "Não definido")
        hex_label = _format_optional_text(hex_color, "Não definido")

        categorias = ticket.get("categorias", {}) if isinstance(ticket.get("categorias", {}), dict) else {}

        header = f"**Gerenciar Ticket**\n-# Nome: **{ticket.get('nome','Ticket')}**"
        body = (
            f"{mensagem} **Descrição**\n{descricao}\n\n"  # noqa: F403
            f"{embedE} **Aparência**\n"  # noqa: F403
            f"-# Ícone: {icon_label}\n"
            f"-# Banner: {banner_label}\n"
            f"-# Hex: {hex_label}\n\n"
            f"{diretorio} **Categorias:** `{len(categorias)}`\n"  # noqa: F403
            f"{config2} **Cargo suporte:** {cargo_suporte}\n\n"  # noqa: F403
            f"{config3} **Configurações**\n"  # noqa: F403
            f"-# Limite por usuário: `{cfg.get('max_abertos_por_usuario', 1)}`\n"
            f"-# Seleção: `{cfg.get('modo_selecao', 'dropdown')}`\n"
            f"-# Mencionar suporte: `{'Sim' if cfg.get('mention_suporte', True) else 'Não'}`"
        )

        children: List[ui.UIComponent] = [
            _section_with_thumb(header, inter, thumb_url=str(icon_url or "")),
            ui.Separator(),
            ui.TextDisplay(body),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    label="Editar",
                    emoji=editar,  # noqa: F403
                    custom_id=f"EditarTicket_{ticketID}",
                    style=disnake.ButtonStyle.primary,
                ),
                ui.Button(
                    label="Categorias",
                    emoji=diretorio,  # noqa: F403
                    custom_id=f"GerenciarCategoriasTicket_{ticketID}",
                    style=disnake.ButtonStyle.success,
                ),
                ui.Button(
                    label="Configurar",
                    emoji=config2,  # noqa: F403
                    custom_id=f"ConfigTicket_{ticketID}",
                    style=disnake.ButtonStyle.secondary,
                ),
                ui.Button(
                    label="Apagar",
                    custom_id=f"ApagarTicket_{ticketID}",
                    emoji=apagar,  # noqa: F403
                    style=disnake.ButtonStyle.danger,
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    label="Enviar",
                    custom_id=f"EnviarTicket_{ticketID}",
                    emoji=arrow,  # noqa: F403
                    style=disnake.ButtonStyle.primary,
                ),
                ui.Button(
                    label="Sincronizar",
                    custom_id=f"SincronizarTicket_{ticketID}",
                    emoji=reload,  # noqa: F403
                    style=disnake.ButtonStyle.secondary,
                ),
                ui.Button(
                    label="Voltar",
                    emoji=voltar,  # noqa: F403
                    custom_id="GerenciarPainelTicket",
                    style=disnake.ButtonStyle.secondary,
                ),
            ),
        ]

        if banner_url:
            children.insert(1, ui.MediaGallery(disnake.MediaGalleryItem(banner_url)))
            children.insert(2, ui.Separator())

        return [
            ui.Container(
                *children,
                accent_colour=_panel_accent(hex_color),
            )
        ]

    @staticmethod
    async def ApagarTicket(ticketID: str):
        db = ObterDatabase()

        if ticketID in db:
            del db[ticketID]

            with open("Database/Tickets/ticket.json", "w") as f:
                json.dump(db, f, indent=4)

    @staticmethod
    async def EnviarMensagem(inter: disnake.MessageInteraction, ticketID: str):
        await inter.response.edit_message(
            content="",
            embeds=[],
            components=_loading_components(inter, "Estamos enviando sua mensagem..."),
        )
        channelID = inter.values[0]
        channel = inter.guild.get_channel(int(channelID))
        try:
            components = GerarMensagemTicket(inter, ticketID)
            msg = await channel.send(content="", components=components)
        except Exception as e:
            return await inter.edit_original_message(
                content="",
                embeds=[],
                components=_error_components(
                    inter, "Não foi possível enviar a mensagem para o canal."
                ),
            )

        db = ObterDatabase()
        db[ticketID]["ids"].append(f"{channelID}_{msg.id}")

        with open("Database/Tickets/ticket.json", "w") as f:
            json.dump(db, f, indent=4)
        
        await inter.edit_original_message(
            content="",
            embeds=[],
            components=_success_link_components(
                inter,
                "Mensagem enviada com sucesso.",
                url=msg.jump_url,
                label="Abrir mensagem",
            ),
        )


    class Categorias():
        class CriarCategoria(disnake.ui.Modal):
            def __init__(self, ticket_id: str):
                self.ticket_id = ticket_id

                components = [
                    disnake.ui.TextInput(
                        label="Nome",
                        placeholder="Suporte",
                        custom_id="name",
                        style=TextInputStyle.short,
                        max_length=50,
                    ),
                    disnake.ui.TextInput(
                        label="Descrição",
                        custom_id="description",
                        placeholder="Irá aparecer quando o usuário abrir o Ticket",
                        required=False,
                        max_length=1024,
                        style=TextInputStyle.paragraph,
                    ),
                    disnake.ui.TextInput(
                        label="Pré Descrição",
                        custom_id="pre-description",
                        max_length=100,
                        placeholder="Irá aparecer no dropdown do Ticket",
                        style=TextInputStyle.paragraph,
                        required=False
                    ),
                    disnake.ui.TextInput(
                        label="Emoji",
                        placeholder="Emoji da categoria no dropdown",
                        custom_id="emoji",
                        required=False,
                        style=TextInputStyle.short,
                    ),
                ]
                super().__init__(title="Criar Categoria", components=components)

            async def callback(self, inter: disnake.ModalInteraction):
                db = ObterDatabase()

                nome = inter.text_values["name"]
                descricao = inter.text_values["description"]
                pre_descricao = inter.text_values["pre-description"]
                emoji = (inter.text_values.get("emoji") or "").strip()
                if emoji and not _CUSTOM_EMOJI_RE.fullmatch(emoji):
                    emoji = ""

                categoriaID = GerarString()
                db[self.ticket_id]["categorias"][categoriaID] = {
                    "nome": nome,
                    "descricao": descricao if descricao != "" else None,
                    "pre_descricao": pre_descricao if pre_descricao != "" else None,
                    "emoji": emoji if emoji != "" else None
                }

                with open("Database/Tickets/ticket.json", "w") as f:
                    json.dump(db, f, indent=4)
                
                components = await Ticket.Categorias.ObterPainelCategoria(inter, self.ticket_id, categoriaID)
                await inter.response.edit_message(content="", embeds=[], components=components)

        class EditarCategoria(disnake.ui.Modal):
            def __init__(self, ticket_id: str, categoria_id: str):
                self.ticket_id = ticket_id
                self.categoria_id = categoria_id

                db = ObterDatabase()
                categoria = db.get(ticket_id, {}).get("categorias", {}).get(categoria_id, {})

                components = [
                    disnake.ui.TextInput(
                        label="Nome",
                        placeholder="Suporte",
                        custom_id="name",
                        style=TextInputStyle.short,
                        max_length=50,
                        value=categoria.get("nome", "")
                    ),
                    disnake.ui.TextInput(
                        label="Descrição",
                        custom_id="description",
                        placeholder="Irá aparecer quando o usuário abrir o Ticket",
                        required=False,
                        max_length=1024,
                        style=TextInputStyle.paragraph,
                        value=categoria.get("descricao", "") or ""
                    ),
                    disnake.ui.TextInput(
                        label="Pré Descrição",
                        custom_id="pre-description",
                        max_length=100,
                        placeholder="Irá aparecer no dropdown do Ticket",
                        style=TextInputStyle.paragraph,
                        required=False,
                        value=categoria.get("pre_descricao", "") or ""
                    ),
                    disnake.ui.TextInput(
                        label="Emoji",
                        placeholder="Emoji da categoria no dropdown",
                        custom_id="emoji",
                        required=False,
                        style=TextInputStyle.short,
                        value=categoria.get("emoji", "") or ""
                    ),
                ]
                
                super().__init__(title="Editar Categoria", components=components)

            async def callback(self, inter: disnake.ModalInteraction):
                db = ObterDatabase()

                nome = inter.text_values.get("name", "")
                descricao = inter.text_values.get("description", "")
                pre_descricao = inter.text_values.get("pre-description", "")
                emoji = (inter.text_values.get("emoji") or "").strip()
                if emoji and not _CUSTOM_EMOJI_RE.fullmatch(emoji):
                    emoji = ""

                db[self.ticket_id]["categorias"][self.categoria_id] = {
                    "nome": nome,
                    "descricao": descricao if descricao else None,
                    "pre_descricao": pre_descricao if pre_descricao else None,
                    "emoji": emoji if emoji else None
                }

                with open("Database/Tickets/ticket.json", "w") as f:
                    json.dump(db, f, indent=4)
                
                components = await Ticket.Categorias.ObterPainelCategoria(inter, self.ticket_id, self.categoria_id)
                await inter.response.edit_message(content="", embeds=[], components=components)

        @staticmethod
        async def ObterPainelGerenciarCategorias(
            inter: disnake.MessageInteraction, ticketID: str
        ) -> List[ui.UIComponent]:
            ticket = ObterTicket(ticketID)
            if not ticket:
                return _error_components(inter, "Ticket não encontrado.")

            categorias = ticket.get("categorias", {}) if isinstance(ticket.get("categorias", {}), dict) else {}
            options: List[disnake.SelectOption] = []

            for categoriaID, categoriaData in categorias.items():
                nome = str(categoriaData.get("nome", "Sem Nome"))
                pre_desc = categoriaData.get("pre_descricao") or "Sem descrição"
                raw_emoji = categoriaData.get("emoji")
                emoji = _pick_custom_emoji(raw_emoji, diretorio)  # noqa: F403

                options.append(
                    disnake.SelectOption(
                        label=nome[:100],
                        value=categoriaID,
                        description=pre_desc[:100],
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
                placeholder="Selecione uma categoria para gerenciar",
                custom_id=f"GerenciarCategoriasTicket_{ticketID}",
                options=options,
                disabled=len(categorias) == 0,
                min_values=1,
                max_values=1,
            )

            header = f"**Gerenciar Categorias**\n-# Ticket: **{ticket.get('nome','Ticket')}**"
            stats = f"{diretorio} **Categorias:** `{len(categorias)}`"  # noqa: F403

            return [
                ui.Container(
                    _section_with_thumb(header, inter),
                    ui.Separator(),
                    ui.TextDisplay(stats),
                    ui.Separator(),
                    ui.ActionRow(select),
                    ui.ActionRow(
                        ui.Button(
                            label="Criar Categoria",
                            emoji=mais2,  # noqa: F403
                            custom_id=f"CriarCategoria_{ticketID}",
                            style=disnake.ButtonStyle.success,
                        ),
                        ui.Button(
                            label="Voltar",
                            emoji=voltar,  # noqa: F403
                            custom_id=f"GerenciarTicket_{ticketID}",
                            style=disnake.ButtonStyle.secondary,
                        ),
                    ),
                    accent_colour=_panel_accent(ticket.get("embed", {}).get("hex")),
                )
            ]
            
        @staticmethod
        async def ObterPainelCategoria(
            inter: disnake.MessageInteraction, ticketID: str, categoriaID: str
        ) -> List[ui.UIComponent]:
            categoria = ObterCategoria(ticketID, categoriaID)
            ticket = ObterTicket(ticketID)
            if not categoria or not ticket:
                return _error_components(inter, "Ticket ou categoria não encontrados.")

            predesc = _format_optional_text(categoria.get("pre_descricao"), "Não definido")
            descricao = _format_optional_text(categoria.get("descricao"), "Não definido")

            raw_emoji = str(categoria.get("emoji") or "").strip()
            if _CUSTOM_EMOJI_RE.fullmatch(raw_emoji):
                emoji_display = raw_emoji
            else:
                emoji_display = f"{negativo} `Não definido`"  # noqa: F403

            header = (
                f"**Gerenciar Categoria**\n"
                f"-# Ticket: **{ticket.get('nome','Ticket')}**\n"
                f"-# Categoria: **{categoria.get('nome','Categoria')}**"
            )
            body = (
                f"{mensagem} **Pré-descrição**\n{predesc}\n\n"  # noqa: F403
                f"{mensagem} **Descrição**\n{descricao}\n\n"  # noqa: F403
                f"{embedE} **Emoji**\n{emoji_display}\n\n"  # noqa: F403
                f"{config2} **Sobre**\n"  # noqa: F403
                "-# Pré-descrição: aparece no menu da mensagem do ticket\n"
                "-# Descrição: aparece no canal quando a categoria é criada"
            )

            return [
                ui.Container(
                    _section_with_thumb(header, inter),
                    ui.Separator(),
                    ui.TextDisplay(body),
                    ui.Separator(),
                    ui.ActionRow(
                        ui.Button(
                            label="Editar",
                            emoji=editar,  # noqa: F403
                            custom_id=f"EditarCategoria_{ticketID}_{categoriaID}",
                            style=disnake.ButtonStyle.primary,
                        ),
                        ui.Button(
                            label="Apagar",
                            custom_id=f"ApagarCategoria_{ticketID}_{categoriaID}",
                            emoji=apagar,  # noqa: F403
                            style=disnake.ButtonStyle.danger,
                        ),
                        ui.Button(
                            label="Voltar",
                            custom_id=f"GerenciarCategoriasTicket_{ticketID}",
                            emoji=voltar,  # noqa: F403
                            style=disnake.ButtonStyle.secondary,
                        ),
                    ),
                    accent_colour=_panel_accent(ticket.get("embed", {}).get("hex")),
                )
            ]

        @staticmethod
        async def ApagarCategoria(ticketID: str, categoriaID: str):
            db = ObterDatabase()
            if categoriaID in db[ticketID]["categorias"]:
                del db[ticketID]["categorias"][categoriaID]

                with open("Database/Tickets/ticket.json", "w") as f:
                    json.dump(db, f, indent=4)

class Abertura():
    def VerificarTicketAberto(userID: int) -> int:
        ticketsAbertos = _load_open_tickets()
        count = 0
        for ticketData in ticketsAbertos.values():
            if not isinstance(ticketData, dict):
                continue
            server = ticketData.get("server", {})
            if str(server.get("userID")) == str(userID):
                count += 1
        return count

    @staticmethod
    async def AbrirTicket(inter: disnake.MessageInteraction, ticketID: str, categoriaID: str):
        if not _acquire_open_lock(inter.user.id):
            return await inter.response.send_message(
                components=_error_components(
                    inter, "Aguarde alguns segundos antes de abrir outro ticket."
                ),
                ephemeral=True,
            )
        try:
            await inter.response.send_message(
                components=_loading_components(inter, "Abrindo seu ticket"),
                ephemeral=True,
            )
            ticket = ObterTicket(ticketID)
            categoria = ObterCategoria(ticketID, categoriaID)
            if not categoria:
                await inter.edit_original_message(
                    content="",
                    embeds=[],
                    components=_error_components(inter, "O ticket/categoria não foram encontrados."),
                )
                return

            cfg = _normalize_ticket_config(ticket)
            max_open = int(cfg.get("max_abertos_por_usuario", 1))
            open_count = Abertura.VerificarTicketAberto(int(inter.user.id))
            if open_count >= max_open:
                await inter.edit_original_message(
                    content="",
                    embeds=[],
                    components=_error_components(
                        inter,
                        f"Você já possui {open_count} ticket(s) aberto(s). Limite: {max_open}.",
                    ),
                )
                return

            ticketIDAberto = GerarString()
            thread_template = cfg.get("thread_template", "{categoria}・{usuario}・{id}")
            thread_name = _render_template(
                thread_template,
                categoria=categoria.get("nome", "Categoria"),
                usuario=inter.user.name,
                id=inter.user.id,
                ticket=ticket.get("nome", "Ticket"),
                servidor=inter.guild.name if inter.guild else "",
            )
            if not thread_name:
                thread_name = f"{categoria.get('nome','Categoria')}・{inter.user.name}・{inter.user.id}"
            thread_name = thread_name[:100]

            try:
                topic = await inter.channel.create_thread(
                    name=thread_name,
                    type=disnake.ChannelType.private_thread,
                    invitable=False,
                )
            except Exception:
                await inter.edit_original_message(
                    content="",
                    embeds=[],
                    components=_error_components(
                        inter, "Não foi possível criar o canal do ticket."
                    ),
                )
                return

            def GerarContent():
                with open("Database/Server/cargos.json") as f:
                    cargos = json.load(f)
                if cargos["suporte"]:
                    return cargos["suporte"]
                return ""

            def GerarPainel():
                hex_color = ticket.get("embed", {}).get("hex")
                icon_url = ticket.get("embed", {}).get("icon") or ""
                banner_url = ticket.get("embed", {}).get("banner") or ""

                msg_open = cfg.get("mensagem_abertura", {})
                titulo = _render_template(
                    msg_open.get("titulo", _DEFAULT_OPEN_MESSAGE["titulo"]),
                    usuario=inter.user.mention,
                    usuario_nome=inter.user.name,
                    categoria=categoria.get("nome", "Categoria"),
                    ticket=ticket.get("nome", "Ticket"),
                    servidor=inter.guild.name if inter.guild else "",
                    id=inter.user.id,
                )
                descricao = _render_template(
                    msg_open.get("descricao", _DEFAULT_OPEN_MESSAGE["descricao"]),
                    usuario=inter.user.mention,
                    usuario_nome=inter.user.name,
                    categoria=categoria.get("nome", "Categoria"),
                    ticket=ticket.get("nome", "Ticket"),
                    servidor=inter.guild.name if inter.guild else "",
                    id=inter.user.id,
                )
                rodape = _render_template(
                    msg_open.get("rodape", ""),
                    usuario=inter.user.mention,
                    usuario_nome=inter.user.name,
                    categoria=categoria.get("nome", "Categoria"),
                    ticket=ticket.get("nome", "Ticket"),
                    servidor=inter.guild.name if inter.guild else "",
                    id=inter.user.id,
                )

                descricao_fmt = _format_optional_text(descricao, "Sem descrição")
                header = f"**{titulo}**"
                body = f"{mensagem} **Mensagem**\n{descricao_fmt}"  # noqa: F403
                if rodape:
                    body = f"{body}\n\n{config2} **Observação**\n{rodape}"  # noqa: F403

                children: List[ui.UIComponent] = [
                    _section_with_thumb(f"{header}\n{body}", inter, thumb_url=icon_url),
                    ui.Separator(),
                    ui.ActionRow(
                        ui.Button(
                            label="Lembrar",
                            custom_id=f"LembrarUsuario_{ticketIDAberto}",
                            emoji=clock,  # noqa: F403
                            style=disnake.ButtonStyle.primary,
                        ),
                        ui.Button(
                            label="Apagar",
                            custom_id=f"ApagarTicketAberto_{ticketIDAberto}",
                            emoji=apagar,  # noqa: F403
                            style=disnake.ButtonStyle.danger,
                        ),
                    ),
                ]

                if banner_url:
                    children.insert(1, ui.MediaGallery(disnake.MediaGalleryItem(banner_url)))
                    children.insert(2, ui.Separator())

                return [
                    ui.Container(
                        *children,
                        accent_colour=_panel_accent(hex_color),
                    )
                ]

            def GerarPainelLogs():
                msg_logs = cfg.get("mensagem_logs", {})
                titulo = _render_template(
                    msg_logs.get("titulo", _DEFAULT_LOG_MESSAGE["titulo"]),
                    usuario=inter.user.mention,
                    usuario_nome=inter.user.name,
                    categoria=categoria.get("nome", "Categoria"),
                    ticket=ticket.get("nome", "Ticket"),
                    servidor=inter.guild.name if inter.guild else "",
                    id=inter.user.id,
                )
                descricao = _render_template(
                    msg_logs.get("descricao", _DEFAULT_LOG_MESSAGE["descricao"]),
                    usuario=inter.user.mention,
                    usuario_nome=inter.user.name,
                    categoria=categoria.get("nome", "Categoria"),
                    ticket=ticket.get("nome", "Ticket"),
                    servidor=inter.guild.name if inter.guild else "",
                    id=inter.user.id,
                )

                header = f"**{titulo}**\n-# {descricao}"
                body = (
                    f"{config2} **Ticket:** `{ticket.get('nome','Ticket')}`\n"  # noqa: F403
                    f"{diretorio} **Categoria:** `{categoria.get('nome','Categoria')}`\n"  # noqa: F403
                    f"{users} **Usuário:** {inter.user.mention} (`{inter.user.id}`)\n"  # noqa: F403
                    f"{canal} **Canal:** {topic.mention}"  # noqa: F403
                )

                return [
                    ui.Container(
                        _section_with_thumb(header, inter),
                        ui.Separator(),
                        ui.TextDisplay(body),
                        ui.Separator(),
                        ui.ActionRow(
                            ui.Button(
                                label="Acessar",
                                url=topic.jump_url,
                                emoji=arrow,  # noqa: F403
                            )
                        ),
                        accent_colour=disnake.Colour(0xF79B11),
                    )
                ]

            suporte = GerarContent()
            suporteCargo = ""
            if cfg.get("mention_suporte", True):
                try:
                    suporte_role = inter.guild.get_role(int(suporte))
                    if suporte_role:
                        suporteCargo = suporte_role.mention
                except Exception:
                    suporteCargo = ""

            content = f"{inter.user.mention} {suporteCargo}".strip()
            components = GerarPainel()
            await topic.send(content=content, components=components)

            await inter.edit_original_message(
                content="",
                embeds=[],
                components=_success_link_components(
                    inter,
                    f"Seu ticket foi aberto em {topic.mention}.",
                    url=topic.jump_url,
                    label="Acessar ticket",
                ),
            )

            components = GerarPainelLogs()
            with open("Database/Server/canais.json") as f:
                canais = json.load(f)

            if canais.get("tickets"):
                try:
                    channel = inter.guild.get_channel(int(canais["tickets"]))
                    if channel:
                        await channel.send(components=components)
                except Exception:
                    pass

            ticketsAbertos = _load_open_tickets()
            ticketsAbertos[ticketIDAberto] = {
                "ticketID": ticketID,
                "categoriaID": categoriaID,
                "server": {
                    "userID": str(inter.user.id),
                    "topicID": topic.id,
                },
            }
            _save_open_tickets(ticketsAbertos)
        finally:
            _release_open_lock(inter.user.id)

class TicketCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener("on_button_click")
    async def TicketButtonListener(self, inter: disnake.MessageInteraction):
        if inter.component.custom_id == "GerenciarPainelTicket":
            await inter.response.edit_message(
                content="",
                embeds=[],
                components=_loading_components(inter, "Carregando informações"),
            )
            components = ObterPainelTicket(inter)
            await inter.edit_original_message(content="", embeds=[], components=components)
        
        elif inter.component.custom_id == "CriarTicket":
            await inter.response.send_modal(Ticket.CriarTicket())

        elif inter.component.custom_id.startswith("GerenciarTicket_"):
            ticketID = inter.component.custom_id.replace("GerenciarTicket_", "")
            ticket = ObterTicket(ticketID)
            if not ticket:
                return await inter.response.send_message(
                    components=_error_components(inter, "Ticket não encontrado."),
                    ephemeral=True,
                )
            await inter.response.edit_message(
                content="",
                embeds=[],
                components=_loading_components(inter, "Carregando informações"),
            )
            components = await Ticket.ObterPainel(inter, ticketID)
            await inter.edit_original_message(content="", embeds=[], components=components)

        elif inter.component.custom_id.startswith("EditarTicket_"):
            ticketID = inter.component.custom_id.replace("EditarTicket_", "")
            ticket = ObterTicket(ticketID)
            if not ticket:
                return await inter.response.send_message(
                    components=_error_components(inter, "Ticket não encontrado."),
                    ephemeral=True,
                )
            await inter.response.send_modal(Ticket.EditarTicket(ticketID))
        
        elif inter.component.custom_id.startswith("ApagarTicket_"):
            ticketID = inter.component.custom_id.replace("ApagarTicket_", "")
            await Ticket.ApagarTicket(ticketID)
            await inter.response.edit_message(
                content="",
                embeds=[],
                components=_loading_components(inter, "Carregando informações"),
            )
            components = ObterPainelTicket(inter)
            await inter.edit_original_message(content="", embeds=[], components=components)

        elif inter.component.custom_id.startswith("GerenciarCategoriasTicket_"):
            await inter.response.edit_message(
                content="",
                embeds=[],
                components=_loading_components(inter, "Carregando informações"),
            )
            ticketID = inter.component.custom_id.replace("GerenciarCategoriasTicket_", "")
            components = await Ticket.Categorias.ObterPainelGerenciarCategorias(inter, ticketID)
            await inter.edit_original_message(content="", embeds=[], components=components)

        elif inter.component.custom_id.startswith("ConfigTicket_"):
            ticketID = inter.component.custom_id.replace("ConfigTicket_", "")
            await inter.response.edit_message(
                content="",
                embeds=[],
                components=_loading_components(inter, "Carregando configurações"),
            )
            components = Ticket.ObterPainelConfig(inter, ticketID)
            await inter.edit_original_message(content="", embeds=[], components=components)

        elif inter.component.custom_id.startswith("EditarConfigTicket_"):
            ticketID = inter.component.custom_id.replace("EditarConfigTicket_", "")
            await inter.response.send_modal(Ticket.ConfigGeral(ticketID))

        elif inter.component.custom_id.startswith("EditarMsgPublica_"):
            ticketID = inter.component.custom_id.replace("EditarMsgPublica_", "")
            await inter.response.send_modal(Ticket.ConfigMensagemPublica(ticketID))

        elif inter.component.custom_id.startswith("EditarMsgAbertura_"):
            ticketID = inter.component.custom_id.replace("EditarMsgAbertura_", "")
            await inter.response.send_modal(Ticket.ConfigMensagemAbertura(ticketID))

        elif inter.component.custom_id.startswith("EditarMsgLogs_"):
            ticketID = inter.component.custom_id.replace("EditarMsgLogs_", "")
            await inter.response.send_modal(Ticket.ConfigMensagemLogs(ticketID))

        elif inter.component.custom_id.startswith("CriarCategoria_"):
            ticketID = inter.component.custom_id.replace("CriarCategoria_", "")
            await inter.response.send_modal(Ticket.Categorias.CriarCategoria(ticketID))

        elif inter.component.custom_id.startswith("EditarCategoria_"):
            _, ticketID, categoriaID = inter.component.custom_id.split("_")
            await inter.response.send_modal(Ticket.Categorias.EditarCategoria(ticketID, categoriaID))

        elif inter.component.custom_id.startswith("ApagarCategoria_"):
            _, ticketID, categoriaID = inter.component.custom_id.split("_")
            await Ticket.Categorias.ApagarCategoria(ticketID, categoriaID)
            await inter.response.edit_message(
                content="",
                embeds=[],
                components=_loading_components(inter, "Carregando informações"),
            )
            components = await Ticket.Categorias.ObterPainelGerenciarCategorias(inter, ticketID)
            await inter.edit_original_message(content="", embeds=[], components=components)

        elif inter.component.custom_id.startswith("EnviarTicket_"):
            ticketID = inter.component.custom_id.replace("EnviarTicket_", "")
            dropdown = ui.ChannelSelect(
                custom_id=f"SelecionarCanalTicket_{ticketID}",
                channel_types=[ChannelType.text],
                placeholder="Selecione um canal para enviar a mensagem",
                max_values=1,
                min_values=1,
            )
            panel = [
                ui.Container(
                    _section_with_thumb(
                        f"{canalText} **Enviar mensagem do ticket**\n-# Selecione o canal de destino.",  # noqa: F403
                        inter,
                    ),
                    ui.Separator(),
                    ui.ActionRow(dropdown),
                    accent_colour=_panel_accent(),
                )
            ]
            await inter.response.send_message(components=panel, ephemeral=True)

        elif inter.component.custom_id.startswith("SincronizarTicket_"):
            ticketID = inter.component.custom_id.replace("SincronizarTicket_", "")
            await inter.response.send_message(
                components=_loading_components(inter, "Sincronizando mensagens..."),
                ephemeral=True,
            )
            await SincronizarTicket(inter, ticketID)

        elif inter.component.custom_id.startswith("AbrirTicketCategoria_"):
            _, ticketID, categoriaID = inter.component.custom_id.split("_")
            await Abertura.AbrirTicket(inter, ticketID, categoriaID)

        elif inter.component.custom_id.startswith("LembrarUsuario_"):
            ticketID = inter.component.custom_id.replace("LembrarUsuario_", "")
            ticket = ObterTicketAberto(ticketID)

            def VerificarPermissão():
                with open("Database/Server/cargos.json") as f:
                    cargos = json.load(f)

                suporte_cargo_id = cargos.get("suporte", None)
                
                if suporte_cargo_id is None:
                    return False

                for role in inter.user.roles:
                    if str(role.id) == str(suporte_cargo_id):
                        return True

                return False

            if VerificarPermissão() == False:
                return await inter.response.send_message(
                    components=_error_components(inter, "Faltam permissões."),
                    ephemeral=True,
                )
             
            await inter.response.send_message(
                components=_loading_components(inter, "Aguarde um momento"),
                ephemeral=True,
            )

            try:
                userID = ticket["server"]["userID"]
                user_target = inter.guild.get_member(int(userID))
                if user_target:
                    reminder_panel = [
                        ui.Container(
                            _section_with_thumb(
                                f"{clock} **Lembrete de ticket**\n"  # noqa: F403
                                f"-# {user_target.mention}, você possui um ticket pendente de resposta.",
                                inter,
                            ),
                            ui.Separator(),
                            ui.ActionRow(
                                ui.Button(
                                    label="Ir para o ticket",
                                    url=inter.channel.jump_url,
                                    emoji=arrow,  # noqa: F403
                                )
                            ),
                            accent_colour=_panel_accent(),
                        )
                    ]
                    await user_target.send(components=reminder_panel)
                    await inter.edit_original_message(
                        content="",
                        embeds=[],
                        components=_success_components(
                            inter, "Eu lembrei o usuário sobre o ticket."
                        ),
                    )
                else:
                    await inter.edit_original_message(
                        content="",
                        embeds=[],
                        components=_error_components(
                            inter, "Não foi possível mandar a mensagem para o usuário."
                        ),
                    )
            except:
                await inter.edit_original_message(
                    content="",
                    embeds=[],
                    components=_error_components(
                        inter, "Não foi possível mandar a mensagem para o usuário."
                    ),
                )

        elif inter.component.custom_id.startswith("ApagarTicketAberto_"):
            ticketID = inter.component.custom_id.replace("ApagarTicketAberto_", "")
            ticket = ObterTicketAberto(ticketID)

            def VerificarPermissão():
                with open("Database/Server/cargos.json") as f:
                    cargos = json.load(f)

                suporte_cargo_id = cargos.get("suporte", None)
                
                if suporte_cargo_id is None:
                    return False

                for role in inter.user.roles:
                    if str(role.id) == str(suporte_cargo_id):
                        return True

                return False

            if VerificarPermissão() == False:
                return await inter.response.send_message(
                    components=_error_components(inter, "Faltam permissões."),
                    ephemeral=True,
                )
             
            await inter.response.send_message(
                components=_loading_components(inter, "Aguarde um momento"),
                ephemeral=True,
            )
            try:
                user = inter.guild.get_member(int(ticket["server"]["userID"]))
                if not user:
                    userMention = "`Não encontrado`"
                else:
                    userMention = user.mention
            except:
                userMention = "`Não encontrado`"

            def ObterUser():
                return [
                    ui.Container(
                        _section_with_thumb(
                            f"{apagar} **Ticket Fechado**\n"  # noqa: F403
                            "-# Seu ticket foi fechado por um moderador.",
                            inter,
                        ),
                        accent_colour=disnake.Colour(0xED4245),
                    )
                ]

            def ObterLogs():
                body = (
                    f"{users} **Usuário:** {userMention}\n"  # noqa: F403
                    f"{config2} **Moderador:** {inter.user.mention}"  # noqa: F403
                )
                return [
                    ui.Container(
                        _section_with_thumb(
                            f"{apagar} **Ticket Fechado**\n"  # noqa: F403
                            "-# Um ticket foi fechado por um moderador.",
                            inter,
                        ),
                        ui.Separator(),
                        ui.TextDisplay(body),
                        accent_colour=disnake.Colour(0xED4245),
                    )
                ]

            try:
                await inter.channel.delete()
            except:
                pass
        
            components = ObterUser()
            if userMention != "`Não encontrado`":
                await user.send(components=components)
            
            with open("Database/Server/canais.json") as f:
                canais = json.load(f)
                logs = canais["tickets"]
            
            try:
                if logs:
                    channel = inter.guild.get_channel(int(logs))
                    components = ObterLogs()
                    await channel.send(components=components)
            except: pass

            try:
                with open("Database/Tickets/ticketsAbertos.json") as f:
                    db = json.load(f)
                    del db[ticketID]
                    
                with open("Database/Tickets/ticketsAbertos.json", "w") as f:
                    json.dump(db, f, indent=4)
            except:
                pass

    @commands.Cog.listener("on_dropdown")
    async def TicketDropdownListener(self, inter: disnake.MessageInteraction):
        if inter.component.custom_id == "GerenciarTicket":
            ticketID = inter.values[0]
            if ticketID == "__none__":
                return await inter.response.send_message(
                    components=_error_components(inter, "Nenhum ticket disponível."),
                    ephemeral=True,
                )

            await inter.response.edit_message(
                content="",
                embeds=[],
                components=_loading_components(inter, "Carregando informações"),
            )
            components = await Ticket.ObterPainel(inter, ticketID)
            await inter.edit_original_message(content="", embeds=[], components=components)

        elif inter.component.custom_id.startswith("GerenciarCategoriasTicket_"):
            ticketID = inter.component.custom_id.replace("GerenciarCategoriasTicket_", "")
            categoriaID = inter.values[0]
            if categoriaID == "__none__":
                return await inter.response.send_message(
                    components=_error_components(inter, "Nenhuma categoria disponível."),
                    ephemeral=True,
                )

            components = await Ticket.Categorias.ObterPainelCategoria(inter, ticketID, categoriaID)
            await inter.response.edit_message(
                content="",
                embeds=[],
                components=_loading_components(inter, "Carregando informações"),
            )
            await inter.edit_original_message(content="", embeds=[], components=components)

        elif inter.component.custom_id.startswith("SelecionarCanalTicket_"):
            ticketID = inter.component.custom_id.replace("SelecionarCanalTicket_", "")
            await Ticket.EnviarMensagem(inter, ticketID)

        elif inter.component.custom_id.startswith("AbrirCategoriaDropdown_"):
            ticketID = inter.component.custom_id.replace("AbrirCategoriaDropdown_", "")
            categoriaID = inter.values[0]
            if categoriaID == "__none__":
                return await inter.response.send_message(
                    components=_error_components(inter, "Nenhuma categoria disponível."),
                    ephemeral=True,
                )
            await Abertura.AbrirTicket(inter, ticketID, categoriaID)


def setup(bot: commands.Bot):
    bot.add_cog(TicketCommand(bot))
