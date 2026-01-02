import disnake
import json
import re
from datetime import *
from typing import Any, Dict, List, Optional

from disnake.ext import commands
from disnake import *
from disnake import ui

from Functions.CarregarEmojis import *  # noqa: F403


_CUSTOM_EMOJI_RE = re.compile(r"^<a?:\\w+:\\d+>$")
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
        with open("Database/Tickets/ticket.json", "r", encoding="utf-8") as f:
            db = json.load(f)
    except Exception:
        db = {}
    return db if isinstance(db, dict) else {}

def ObterTicket(ticketID: str) -> Optional[Dict[str, Any]]:
    db = ObterDatabase()
    ticket = db.get(ticketID)
    if not isinstance(ticket, dict):
        return None
    _normalize_ticket_config(ticket)
    return ticket

def ObterCategoria(ticketID: str, categoriaID: str):
    ticket = ObterTicket(ticketID)
    if not ticket: return None

    try:
        return ticket["categorias"][categoriaID]
    except: return None

def GerarMensagemTicket(inter: disnake.MessageInteraction, ticketID: str) -> List[ui.UIComponent]:
    ticket = ObterTicket(ticketID)

    if not ticket:
        raise ValueError(f"O ticket com ID {ticketID} não foi encontrado.")

    nome = ticket.get("nome", "Sem Nome")
    descricao = str(ticket.get("description") or "").strip()
    embed_data = ticket.get("embed", {}) if isinstance(ticket.get("embed", {}), dict) else {}
    categorias = ticket.get("categorias", {}) if isinstance(ticket.get("categorias", {}), dict) else {}
    cfg = _normalize_ticket_config(ticket)

    hex_color = embed_data.get("hex", None)
    banner = embed_data.get("banner", None)
    icon = embed_data.get("icon", None)

    msg_publica = cfg.get("mensagem_publica", {})
    titulo = _render_template(
        msg_publica.get("titulo", _DEFAULT_PUBLIC_MESSAGE["titulo"]),
        ticket=nome,
        servidor=inter.guild.name if inter.guild else "",
    )
    subtitulo = _render_template(
        msg_publica.get("subtitulo", _DEFAULT_PUBLIC_MESSAGE["subtitulo"]),
        ticket=nome,
        servidor=inter.guild.name if inter.guild else "",
    )
    rodape = _render_template(
        msg_publica.get("rodape", ""),
        ticket=nome,
        servidor=inter.guild.name if inter.guild else "",
    )

    header = f"**{titulo}**\n{subtitulo}"
    if descricao:
        header = f"{header}\n{descricao}"
    if rodape:
        header = f"{header}\n-# {rodape}"

    children: List[ui.UIComponent] = [
        _section_with_thumb(header, inter, thumb_url=str(icon or "")),
        ui.Separator(),
    ]

    if banner:
        children.insert(1, ui.MediaGallery(disnake.MediaGalleryItem(str(banner))))
        children.insert(2, ui.Separator())

    modo = cfg.get("modo_selecao", "dropdown")
    if modo == "botoes" and len(categorias) > 25:
        modo = "dropdown"
    if len(categorias) == 1:
        for categoriaID, categoria in categorias.items():
            if not isinstance(categoria, dict):
                continue
            label = str(categoria.get("nome", "Categoria"))[:80]
            raw_emoji = categoria.get("emoji")
            emoji = _pick_custom_emoji(raw_emoji, diretorio)  # noqa: F403
            children.append(
                ui.ActionRow(
                    ui.Button(
                        label=label,
                        emoji=emoji,
                        custom_id=f"AbrirTicketCategoria_{ticketID}_{categoriaID}",
                        style=disnake.ButtonStyle.primary,
                    )
                )
            )
            break
    elif modo == "botoes":
        row_items: List[ui.Button] = []
        for categoriaID, categoria in categorias.items():
            if not isinstance(categoria, dict):
                continue
            label = str(categoria.get("nome", "Categoria"))[:80]
            raw_emoji = categoria.get("emoji")
            emoji = _pick_custom_emoji(raw_emoji, diretorio)  # noqa: F403
            row_items.append(
                ui.Button(
                    label=label,
                    emoji=emoji,
                    custom_id=f"AbrirTicketCategoria_{ticketID}_{categoriaID}",
                    style=disnake.ButtonStyle.primary,
                )
            )
            if len(row_items) == 5:
                children.append(ui.ActionRow(*row_items))
                row_items = []
        if row_items:
            children.append(ui.ActionRow(*row_items))
        if not categorias:
            children.append(
                ui.ActionRow(
                    ui.Button(
                        label="Nenhuma categoria disponível",
                        emoji=negativo,  # noqa: F403
                        custom_id="__none__",
                        style=disnake.ButtonStyle.secondary,
                        disabled=True,
                    )
                )
            )
    else:
        options: List[disnake.SelectOption] = []
        for categoriaID, categoria in categorias.items():
            if not isinstance(categoria, dict):
                continue
            raw_emoji = categoria.get("emoji")
            emoji = _pick_custom_emoji(raw_emoji, diretorio)  # noqa: F403
            options.append(
                disnake.SelectOption(
                    label=str(categoria.get("nome", "Sem Nome"))[:100],
                    value=categoriaID,
                    description=str(categoria.get("pre_descricao") or "Sem descrição")[:100],
                    emoji=emoji,
                )
            )

        if not options:
            options.append(
                disnake.SelectOption(
                    label="Nenhuma categoria disponível",
                    emoji=negativo,  # noqa: F403
                    value="__none__",
                )
            )

        dropdown = ui.StringSelect(
            placeholder="Selecione uma categoria para abrir",
            custom_id=f"AbrirCategoriaDropdown_{ticketID}",
            options=options,
            disabled=len(categorias) == 0,
            min_values=1,
            max_values=1,
        )
        children.append(ui.ActionRow(dropdown))

    return [
        ui.Container(
            *children,
            accent_colour=_panel_accent(hex_color),
        )
    ]

async def SincronizarTicket(inter: disnake.MessageInteraction, ticketID: str):
    try:
        with open("config.json") as f:
            config = json.load(f)
            server = config["server"]
        
        server = int(server)
        server = inter.bot.get_guild(server)
        
        if not server:
            return await inter.edit_original_message(
                content="",
                embed=None,
                components=_error_components(inter, "Servidor não encontrado."),
            )
        
        db = ObterDatabase()
        
        if not db[ticketID]:
            return await inter.edit_original_message(
                content="",
                embed=None,
                components=_error_components(inter, "Ticket não encontrado."),
            )

        ticket = ObterTicket(ticketID)
        components = GerarMensagemTicket(inter, ticketID)

        novos_ids = []
        for ids in ticket.get("ids", []):
            channelID, messageID = ids.split("_")
            try:
                channel = inter.bot.get_channel(int(channelID))
            except Exception as e:
                continue
            
            if channel:
                try:
                    oldmsg = await channel.fetch_message(int(messageID))
                    if oldmsg:
                        await oldmsg.delete()
                except Exception as e:
                    continue

                newmsg = await channel.send(content="", components=components)
                novos_ids.append(f"{newmsg.channel.id}_{newmsg.id}")
        
        db[ticketID]["ids"] = novos_ids
        with open("Database/Tickets/ticket.json", "w") as f:
            json.dump(db, f, indent=4)
        
        await inter.edit_original_message(
            content="",
            embed=None,
            components=_success_components(
                inter, "Mensagens sincronizadas para todos os canais."
            ),
        )
        
    except Exception as e:
        return await inter.edit_original_message(
            content="",
            embed=None,
            components=_error_components(
                inter, f"Ocorreu um erro ao sincronizar os canais: {str(e)}"
            ),
        )
