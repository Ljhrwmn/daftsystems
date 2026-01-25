import asyncio
import disnake
import json
import aiohttp
import io
from disnake.ext import commands
from disnake import *
from disnake import ui
from typing import Any, Dict, List, Optional
from Functions.CarregarEmojis import *
from Functions.Auditoria import audit_context, audit_write_json
from Functions.VerificarPerms import avaliar_permissao
from datetime import datetime

_DB_PATH = "Database/Server/acoesauto.json"


def _save_db(data: Dict[str, Any]) -> None:
    def _writer(dest: str, payload: Any) -> None:
        with open(dest, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=4, ensure_ascii=True)

    audit_write_json(_DB_PATH, data, writer=_writer)


# helpers (components v2)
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


async def _v2_edit_response(inter: Any, components: List[ui.UIComponent]) -> None:
    await inter.response.edit_message(embeds=[], components=components)


async def _v2_edit_original(inter: Any, components: List[ui.UIComponent]) -> None:
    await inter.edit_original_message(embeds=[], components=components)


def _status_text(enabled: bool) -> str:
    return f"{positivo} **Habilitado**" if enabled else f"{negativo} **Desabilitado**"  # noqa: F403


def _format_delay(delay: Optional[int]) -> str:
    return f"{positivo} `{delay} minutos`" if delay else f"{negativo} `Nao definido`"  # noqa: F403


def _format_time(value: Optional[str]) -> str:
    value = (value or "").strip()
    if not value:
        return f"{negativo} `Nao definido`"  # noqa: F403
    return f"{positivo} `{value}`"  # noqa: F403


def _format_action(action: str) -> str:
    action = (action or "").strip().lower()
    if action in ("limpar", "nuke", "limpar_fechar"):
        return f"{apagar} Limpar e fechar"  # noqa: F403
    return f"{safety} Fechar canal"  # noqa: F403


def _format_bool(enabled: bool) -> str:
    return f"{positivo} `Sim`" if enabled else f"{negativo} `Nao`"  # noqa: F403


def _format_channels(inter: disnake.MessageInteraction, channel_ids: List[Any]) -> str:
    if not channel_ids:
        return f"{negativo} `Nao definido`"  # noqa: F403

    lines: List[str] = []
    missing = 0
    for raw in channel_ids:
        try:
            channel_id = int(raw)
        except Exception:
            continue
        channel = inter.guild.get_channel(channel_id) if inter.guild else None
        if channel:
            lines.append(channel.mention)
        else:
            missing += 1
    if missing:
        lines.append(f"{negativo} `{missing} canal(is) nao encontrado(s)`")  # noqa: F403
    return "\n".join(lines) if lines else f"{negativo} `Nenhum canal valido`"  # noqa: F403


def _format_content(content: str) -> str:
    content = (content or "").strip()
    if not content:
        return f"{negativo} `Nao definido`"  # noqa: F403
    return f"```{content}```"


def _shorten_text(content: str, limit: int = 160) -> str:
    content = (content or "").strip()
    if not content:
        return ""
    if len(content) <= limit:
        return content
    return content[: limit - 3] + "..."


def _format_emoji(emoji: str) -> str:
    emoji = (emoji or "").strip()
    return f"{negativo} `Nao definido`" if not emoji else emoji  # noqa: F403


_PENDING_CONT_MEMBERS: Dict[str, Dict[str, Any]] = {}

def _ensure_mensagens(db: dict) -> dict:
    mensagens = db.get("mensagens")
    if not isinstance(mensagens, dict):
        mensagens = {}
    mensagens.setdefault("sistema", False)
    mensagens.setdefault("canal", [])
    mensagens.setdefault("delay", "")
    mensagens.setdefault("content", "")
    mensagens.setdefault("tipo", "simple")
    mensagens.setdefault(
        "embed",
        {
            "title": "",
            "description": "",
            "color": "",
            "thumbnail": "",
            "image": "",
            "footer": "",
        },
    )
    mensagens.setdefault(
        "container",
        {
            "header": "",
            "body": "",
            "footer": "",
        },
    )
    mensagens.setdefault("por_canal", {})
    mensagens.setdefault("botao_label", "Mensagem do sistema")

    button = mensagens.get("button")
    if not isinstance(button, dict):
        button = {}
    button.setdefault("mode", "disabled")
    button.setdefault("label", mensagens.get("botao_label") or "Mensagem do sistema")
    button.setdefault("style", "secondary")
    response = button.get("response")
    if not isinstance(response, dict):
        response = {}
    response.setdefault("type", "texto")
    response.setdefault("content", "")
    response.setdefault("url", "")
    button["response"] = response
    mensagens["button"] = button
    mensagens["botao_label"] = button.get("label") or "Mensagem do sistema"
    mensagens.setdefault("lastMSG", {})
    db["mensagens"] = mensagens
    return mensagens


_INVALID_CHANNEL_CHARS = {"/", "\\", "<", ">", ":", "*", "?", "\"", "|"}


def _sanitize_cont_prefix(prefixo: str) -> str:
    text = str(prefixo or "").strip()
    if not text:
        return ""
    cleaned = "".join(ch for ch in text if ch not in _INVALID_CHANNEL_CHARS)
    cleaned = " ".join(cleaned.split())
    return cleaned[:50]


def _cont_membros_format_name(prefixo: str, contagem: int, estilo: int | None) -> str:
    try:
        estilo_seguro = int(estilo)
    except Exception:
        estilo_seguro = 0
    if estilo_seguro == 1:
        return f"{prefixo} {contagem}"
    if estilo_seguro == 2:
        return f"{contagem} {prefixo}"
    if estilo_seguro == 3:
        return f"{contagem}: {prefixo}"
    return f"{prefixo}: {contagem}"


def _cont_membros_style_label(estilo: int | None) -> str:
    try:
        estilo_seguro = int(estilo)
    except Exception:
        estilo_seguro = 0
    labels = {
        0: "Prefixo: Contagem",
        1: "Prefixo Contagem",
        2: "Contagem Prefixo",
        3: "Contagem: Prefixo",
    }
    return labels.get(estilo_seguro, "Prefixo: Contagem")


def _ensure_cont_membros(db: dict) -> dict:
    cont_membros = db.get("cont_membros")
    if not isinstance(cont_membros, dict):
        cont_membros = {}
    cont_membros.setdefault("sistema", False)
    cont_membros.setdefault("contadores", [])
    cont_membros.setdefault("estilo", 0)
    db["cont_membros"] = cont_membros
    return cont_membros


def _cont_membros_for_guild(contadores: Any, guild_id: Optional[int]) -> List[dict]:
    if not isinstance(contadores, list):
        return []
    output: List[dict] = []
    for entry in contadores:
        if not isinstance(entry, dict):
            continue
        entry_gid = entry.get("guild_id")
        if guild_id and entry_gid is not None:
            try:
                if int(entry_gid) != int(guild_id):
                    continue
            except Exception:
                continue
        output.append(entry)
    return output


def _format_cont_membros_lista(inter: disnake.MessageInteraction, contadores: List[dict]) -> str:
    if not contadores:
        return f"{negativo} `Nenhum contador configurado`"  # noqa: F403
    lines: List[str] = []
    for idx, contador in enumerate(contadores[:5], start=1):
        prefixo = str(contador.get("prefixo") or "Contador")
        canal_id = contador.get("canal_id")
        cargo_id = contador.get("cargo_id")
        canal = inter.guild.get_channel(int(canal_id)) if inter.guild and canal_id else None
        cargo = inter.guild.get_role(int(cargo_id)) if inter.guild and cargo_id else None
        canal_label = canal.mention if canal else f"`{canal_id}`"
        cargo_label = cargo.mention if cargo else f"`{cargo_id}`"
        lines.append(f"{idx}. `{prefixo}` -> {canal_label} | {cargo_label}")
    if len(contadores) > 5:
        lines.append(f"... (+{len(contadores) - 5})")
    return "\n".join(lines)


def _format_mensagem_tipo(value: str) -> str:
    text = str(value or "").strip().lower()
    if text == "embed":
        return "Embed"
    if text == "container":
        return "Container"
    return "Simples"


def _format_button_mode(value: str) -> str:
    text = str(value or "").strip().lower()
    if text == "none":
        return "Nenhum"
    if text == "interactive":
        return "Interativo"
    return "Desativado"


def _format_button_response(value: dict) -> str:
    if not isinstance(value, dict):
        return "`Nao definido`"
    resp_type = _normalize_response_type(value.get("type") or "texto")
    content = str(value.get("content") or "").strip()
    url = str(value.get("url") or "").strip()
    if resp_type in ("audio", "musica", "video", "imagem"):
        if url:
            return f"`{resp_type}` + url"
        return f"`{resp_type}`"
    if content:
        return "`texto`"
    return "`Nao definido`"


def _format_button_style(value: str) -> str:
    text = str(value or "").strip().lower()
    if text == "primary":
        return "Primario"
    if text == "success":
        return "Sucesso"
    if text == "danger":
        return "Perigo"
    return "Secundario"


def _normalize_button_mode(value: str) -> str:
    text = str(value or "").strip().lower()
    if text in ("none", "disabled", "interactive"):
        return text
    return "disabled"


def _normalize_button_style(value: str) -> str:
    text = str(value or "").strip().lower()
    if text in ("primary", "secondary", "success", "danger"):
        return text
    return "secondary"


def _normalize_response_type(value: str) -> str:
    text = str(value or "").strip().lower()
    if text in ("texto", "audio", "musica", "video", "imagem", "image"):
        return "imagem" if text == "image" else text
    return "texto"


MEDIA_EXTENSIONS = {
    "imagem": {".png", ".jpg", ".jpeg", ".gif", ".webp"},
    "audio": {".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac"},
    "musica": {".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac"},
    "video": {".mp4", ".webm", ".mov", ".mkv"},
}
MAX_MEDIA_BYTES = 8 * 1024 * 1024
DEFAULT_MEDIA_EXT = {
    "imagem": ".png",
    "audio": ".mp3",
    "musica": ".mp3",
    "video": ".mp4",
}
CONTENT_TYPE_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "audio/mpeg": ".mp3",
    "audio/ogg": ".ogg",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/mp4": ".m4a",
    "audio/flac": ".flac",
    "audio/aac": ".aac",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
    "video/x-matroska": ".mkv",
}


def _url_extension(url: str) -> str:
    if not url:
        return ""
    base = url.split("?", 1)[0].split("#", 1)[0]
    if "." not in base:
        return ""
    return "." + base.rsplit(".", 1)[1].lower()


def _media_title(resp_type: str) -> str:
    if resp_type == "imagem":
        return "Imagem"
    if resp_type == "audio":
        return "Audio"
    if resp_type == "musica":
        return "Musica"
    if resp_type == "video":
        return "Video"
    return "Midia"


def _build_media_embed(resp_type: str, content: str, url: str) -> disnake.Embed:
    title = _media_title(resp_type)
    embed = disnake.Embed(title=title)
    if content:
        embed.description = content
    if url:
        embed.add_field(name="Link", value=f"[Abrir midia]({url})", inline=False)
    return embed


async def _download_media(url: str, max_bytes: int) -> Optional[tuple[bytes, str]]:
    try:
        timeout = aiohttp.ClientTimeout(total=12)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return None
                size = resp.headers.get("Content-Length")
                if size and int(size) > max_bytes:
                    return None
                data = await resp.read()
                if len(data) > max_bytes:
                    return None
                content_type = resp.headers.get("Content-Type", "")
                return data, content_type
    except Exception:
        return None


def _parse_channel_id(value: str) -> str:
    text = (value or "").strip()
    if text.startswith("<#") and text.endswith(">"):
        text = text[2:-1]
    if not text.isdigit():
        return ""
    return text


def _parse_channel_ids(value: str) -> List[str]:
    ids = []
    for line in (value or "").splitlines():
        channel_id = _parse_channel_id(line)
        if channel_id:
            ids.append(channel_id)
    return ids


def _merge_dicts(base, override):
    if not isinstance(base, dict):
        base = {}
    if not isinstance(override, dict):
        return base
    merged = dict(base)
    merged.update(override)
    return merged


def _ensure_por_canal_entry(mensagens: dict, channel_id: str) -> dict:
    overrides = mensagens.get("por_canal")
    if not isinstance(overrides, dict):
        overrides = {}
    entry = overrides.get(str(channel_id))
    if isinstance(entry, str):
        entry = {"content": entry}
    elif not isinstance(entry, dict):
        entry = {}
    overrides[str(channel_id)] = entry
    mensagens["por_canal"] = overrides
    return entry


def _remove_por_canal_entry(mensagens: dict, channel_id: str) -> None:
    overrides = mensagens.get("por_canal")
    if isinstance(overrides, dict):
        overrides.pop(str(channel_id), None)
    mensagens["por_canal"] = overrides if isinstance(overrides, dict) else {}


def _dict_has_value(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    for item in value.values():
        if isinstance(item, str) and item.strip():
            return True
        if isinstance(item, (int, float)) and item:
            return True
    return False


def _format_por_canal_list(inter: disnake.MessageInteraction, mensagens: dict, limit: int = 5) -> str:
    overrides = mensagens.get("por_canal", {})
    if not isinstance(overrides, dict) or not overrides:
        return f"{negativo} `Nenhum canal configurado`"

    lines = []
    total = len(overrides)
    for idx, (channel_id, override) in enumerate(overrides.items()):
        if idx >= limit:
            break
        channel = None
        if inter.guild:
            try:
                channel = inter.guild.get_channel(int(channel_id))
            except Exception:
                channel = None
        channel_label = channel.mention if channel else f"`{channel_id}`"
        tipo = mensagens.get("tipo", "simple")
        button_cfg = mensagens.get("button", {})
        content_override = False
        embed_override = False
        container_override = False

        if isinstance(override, str):
            content_override = bool(override.strip())
        elif isinstance(override, dict):
            if override.get("tipo"):
                tipo = override.get("tipo")
            if override.get("content"):
                content_override = True
            embed_override = _dict_has_value(override.get("embed"))
            container_override = _dict_has_value(override.get("container"))
            if isinstance(override.get("button"), dict):
                button_cfg = _merge_dicts(button_cfg, override.get("button"))

        tipo_text = _format_mensagem_tipo(tipo)
        button_text = _format_button_mode(button_cfg.get("mode"))
        flags = []
        if content_override:
            flags.append("msg")
        if embed_override:
            flags.append("embed")
        if container_override:
            flags.append("container")
        flags_text = ", ".join(flags) if flags else "nenhum"
        lines.append(f"{channel_label} | tipo: {tipo_text} | botao: {button_text} | ajustes: {flags_text}")

    if total > limit:
        lines.append(f"... e mais {total - limit}")
    return "\n".join(lines)


def _resolve_mensagem_override(mensagens: dict, channel_id: str) -> dict:
    cfg = {"button": mensagens.get("button", {}), "content": mensagens.get("content", "")}
    overrides = mensagens.get("por_canal", {})
    channel_override = overrides.get(str(channel_id)) if isinstance(overrides, dict) else None
    if isinstance(channel_override, dict) and "button" in channel_override:
        override_button = channel_override.get("button")
        if isinstance(override_button, dict):
            merged = dict(cfg["button"] or {})
            merged.update(override_button)
            cfg["button"] = merged
    if isinstance(channel_override, str):
        cfg["content"] = channel_override
    if isinstance(channel_override, dict) and "content" in channel_override:
        cfg["content"] = channel_override.get("content", cfg["content"])
    return cfg


async def _handle_auto_mensagem_button(inter: disnake.MessageInteraction) -> None:
    db = ObterDatabase()
    mensagens = _ensure_mensagens(db)
    custom_id = inter.component.custom_id or ""
    channel_id = str(inter.channel.id) if inter.channel else ""
    if ":" in custom_id:
        channel_id = custom_id.split(":", 1)[1].strip() or channel_id

    cfg = _resolve_mensagem_override(mensagens, channel_id)
    button_cfg = cfg.get("button", mensagens.get("button", {}))
    response_cfg = button_cfg.get("response", {}) if isinstance(button_cfg, dict) else {}

    resp_type = _normalize_response_type(response_cfg.get("type") or "texto")
    content = str(response_cfg.get("content") or "").strip()
    url = str(response_cfg.get("url") or "").strip()

    if resp_type in ("audio", "musica", "video", "imagem"):
        if not url:
            embed = _build_media_embed(resp_type, content, "")
            await inter.response.send_message(content=f"{negativo} URL nao configurada.", embed=embed, ephemeral=True)
            return
        media = await _download_media(url, MAX_MEDIA_BYTES)
        if not media:
            embed = _build_media_embed(resp_type, content, url)
            await inter.response.send_message(content=f"{negativo} Nao foi possivel carregar a midia.", embed=embed, ephemeral=True)
            return
        payload, content_type = media
        ext = _url_extension(url)
        if content_type:
            ct = content_type.split(";", 1)[0].strip().lower()
            ext = CONTENT_TYPE_EXT.get(ct, ext)
        if ext not in MEDIA_EXTENSIONS.get(resp_type, set()):
            ext = DEFAULT_MEDIA_EXT.get(resp_type, ".bin")
        filename = f"resposta_{resp_type}{ext}"
        file = disnake.File(fp=io.BytesIO(payload), filename=filename)
        embed = _build_media_embed(resp_type, content, url)
        if resp_type == "imagem":
            embed.set_image(url=f"attachment://{filename}")
        await inter.response.send_message(embed=embed, file=file, ephemeral=True)
        return

    if not content:
        content = "Resposta nao configurada."

    await inter.response.send_message(content=content, ephemeral=True)


# modais para alterar
class Modals():
    class AlterarLimpezaModal(disnake.ui.Modal):
        def __init__(self):
            db = ObterDatabase()
            limpeza = db["limpeza"]

            components = [
                disnake.ui.TextInput(
                    label="IDs dos canais para limpar (linha)",
                    placeholder="Deixe em branco para desativar, serve para todos os campos.",
                    custom_id="idscanais",
                    style=TextInputStyle.long,
                    required=False,
                    value="\n".join(limpeza["canal"])
                ),
                disnake.ui.TextInput(
                    label="Delay da limpeza",
                    placeholder="Calculado em minutos",
                    custom_id="delay",
                    style=TextInputStyle.short,
                    required=False,
                    value=limpeza["delay"]
                ),
            ]
            super().__init__(title="Configurar Limpeza", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarLimpezaModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                canais = inter.text_values["idscanais"]
                delay = inter.text_values["delay"]
    
                try:
                    delay = int(delay)
                except:
                    components = Panels.ObterPainelLimpeza(inter)
                    await _v2_edit_original(inter, components)
                    await inter.followup.send(f"{negativo} Não foi possível transformar o delay em minutos.", ephemeral=True, delete_after=3)
                    return
                
                canais2 = []
                for canal in canais.split("\n"):
                    try:
                        canal = inter.guild.get_channel(int(canal))
                        if canal:
                            canais2.append(canal.id)
                        else: pass
                    except: pass
    
    
                db = ObterDatabase()
                db["limpeza"]["canal"] = canais2
                db["limpeza"]["delay"] = int(delay) if delay else None
    
                _save_db(db)
    
                components = Panels.ObterPainelLimpeza(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarMensagensModal(disnake.ui.Modal):
        def __init__(self):
            db = ObterDatabase()
            mensagens = _ensure_mensagens(db)
            components = [
                disnake.ui.TextInput(
                    label="IDs dos canais para mensagens (linha)",
                    placeholder="Deixe em branco para desativar, serve para todos os campos.",
                    custom_id="idscanais",
                    style=TextInputStyle.long,
                    required=False,
                    value="\n".join(mensagens.get("canal", [])) if mensagens.get("canal") else ""
                ),
                disnake.ui.TextInput(
                    label="Delay das mensagens",
                    placeholder="Calculado em minutos",
                    custom_id="delay",
                    style=TextInputStyle.short,
                    required=False,
                    value=str(mensagens.get("delay")) if mensagens.get("delay") else ""
                ),
            ]
            super().__init__(title="Configurar Mensagens", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarMensagensModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                canais = inter.text_values["idscanais"]
                delay = inter.text_values["delay"]
    
                try:
                    delay = int(delay) if delay else None
                except ValueError:
                    components = Panels.ObterPainelMensagensConfig(inter)
                    await _v2_edit_original(inter, components)
                    await inter.followup.send(f"{negativo} Não foi possível transformar o delay em minutos.", ephemeral=True, delete_after=3)
                    return
    
                canais = [item.strip() for item in canais.splitlines()] if canais else []
                canais = [item for item in canais if item]
    
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                mensagens["canal"] = canais
                mensagens["delay"] = delay
    
                _save_db(db)
    
                components = Panels.ObterPainelMensagensConfig(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarMensagensConteudoModal(disnake.ui.Modal):
        def __init__(self):
            db = ObterDatabase()
            mensagens = _ensure_mensagens(db)

            components = [
                disnake.ui.TextInput(
                    label="Conteudo da mensagem",
                    placeholder="Texto padrao para enviar",
                    custom_id="content",
                    style=TextInputStyle.long,
                    required=False,
                    value=mensagens.get("content", ""),
                ),
            ]
            super().__init__(title="Configurar Conteudo", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarMensagensConteudoModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                content = inter.text_values.get("content") or ""
    
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                mensagens["content"] = content
    
                _save_db(db)
    
                components = Panels.ObterPainelMensagensConfig(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarMensagensEmbedModal(disnake.ui.Modal):
        def __init__(self):
            db = ObterDatabase()
            mensagens = _ensure_mensagens(db)
            embed_cfg = mensagens.get("embed", {})

            components = [
                disnake.ui.TextInput(
                    label="Titulo do embed",
                    placeholder="Opcional",
                    custom_id="title",
                    style=TextInputStyle.short,
                    required=False,
                    value=embed_cfg.get("title", ""),
                ),
                disnake.ui.TextInput(
                    label="Descricao do embed",
                    placeholder="Texto principal do embed",
                    custom_id="description",
                    style=TextInputStyle.long,
                    required=False,
                    value=embed_cfg.get("description", ""),
                ),
                disnake.ui.TextInput(
                    label="Cor (hex)",
                    placeholder="#00ffcc",
                    custom_id="color",
                    style=TextInputStyle.short,
                    required=False,
                    value=str(embed_cfg.get("color", "") or ""),
                ),
                disnake.ui.TextInput(
                    label="Footer",
                    placeholder="Opcional",
                    custom_id="footer",
                    style=TextInputStyle.short,
                    required=False,
                    value=embed_cfg.get("footer", ""),
                ),
                disnake.ui.TextInput(
                    label="Imagem URL",
                    placeholder="https://",
                    custom_id="image",
                    style=TextInputStyle.short,
                    required=False,
                    value=embed_cfg.get("image", ""),
                ),
            ]
            super().__init__(title="Configurar Embed", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarMensagensEmbedModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                title = inter.text_values.get("title") or ""
                description = inter.text_values.get("description") or ""
                color = inter.text_values.get("color") or ""
                footer = inter.text_values.get("footer") or ""
                image = inter.text_values.get("image") or ""
    
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                mensagens["embed"] = {
                    "title": title,
                    "description": description,
                    "color": color,
                    "thumbnail": mensagens.get("embed", {}).get("thumbnail", ""),
                    "image": image,
                    "footer": footer,
                }
    
                _save_db(db)
    
                components = Panels.ObterPainelMensagensConfig(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarMensagensContainerModal(disnake.ui.Modal):
        def __init__(self):
            db = ObterDatabase()
            mensagens = _ensure_mensagens(db)
            container_cfg = mensagens.get("container", {})

            components = [
                disnake.ui.TextInput(
                    label="Titulo do container",
                    placeholder="Opcional",
                    custom_id="header",
                    style=TextInputStyle.short,
                    required=False,
                    value=container_cfg.get("header", ""),
                ),
                disnake.ui.TextInput(
                    label="Corpo do container",
                    placeholder="Texto principal",
                    custom_id="body",
                    style=TextInputStyle.long,
                    required=False,
                    value=container_cfg.get("body", ""),
                ),
                disnake.ui.TextInput(
                    label="Rodape do container",
                    placeholder="Opcional",
                    custom_id="footer",
                    style=TextInputStyle.short,
                    required=False,
                    value=container_cfg.get("footer", ""),
                ),
            ]
            super().__init__(title="Configurar Container", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarMensagensContainerModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                header = inter.text_values.get("header") or ""
                body = inter.text_values.get("body") or ""
                footer = inter.text_values.get("footer") or ""
    
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                mensagens["container"] = {
                    "header": header,
                    "body": body,
                    "footer": footer,
                }
    
                _save_db(db)
    
                components = Panels.ObterPainelMensagensConfig(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarMensagensBotaoModal(disnake.ui.Modal):
        def __init__(self):
            db = ObterDatabase()
            mensagens = _ensure_mensagens(db)
            button_cfg = mensagens.get("button", {})

            components = [
                disnake.ui.TextInput(
                    label="Modo do botao",
                    placeholder="none, disabled, interactive",
                    custom_id="mode",
                    style=TextInputStyle.short,
                    required=False,
                    value=str(button_cfg.get("mode", "disabled") or "disabled"),
                ),
                disnake.ui.TextInput(
                    label="Texto do botao",
                    placeholder="Mensagem do sistema",
                    custom_id="label",
                    style=TextInputStyle.short,
                    required=False,
                    value=button_cfg.get("label", "Mensagem do sistema"),
                ),
                disnake.ui.TextInput(
                    label="Estilo do botao",
                    placeholder="primary, secondary, success, danger",
                    custom_id="style",
                    style=TextInputStyle.short,
                    required=False,
                    value=str(button_cfg.get("style", "secondary") or "secondary"),
                ),
            ]
            super().__init__(title="Configurar Botao", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarMensagensBotaoModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                mode = _normalize_button_mode(inter.text_values.get("mode") or "disabled")
                label = (inter.text_values.get("label") or "Mensagem do sistema").strip()
                style = _normalize_button_style(inter.text_values.get("style") or "secondary")
    
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                mensagens.setdefault("button", {})
                mensagens["button"]["mode"] = mode
                mensagens["button"]["label"] = label
                mensagens["button"]["style"] = style
                mensagens["botao_label"] = label
    
                _save_db(db)
    
                components = Panels.ObterPainelMensagensBotao(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarMensagensBotaoLabelModal(disnake.ui.Modal):
        def __init__(self):
            db = ObterDatabase()
            mensagens = _ensure_mensagens(db)
            button_cfg = mensagens.get("button", {})
            label = button_cfg.get("label") or mensagens.get("botao_label", "Mensagem do sistema")

            components = [
                disnake.ui.TextInput(
                    label="Texto do botao",
                    placeholder="Mensagem do sistema",
                    custom_id="label",
                    style=TextInputStyle.short,
                    required=False,
                    value=label,
                ),
            ]
            super().__init__(title="Texto do Botao", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarMensagensBotaoLabelModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                label = (inter.text_values.get("label") or "Mensagem do sistema").strip()
    
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                mensagens.setdefault("button", {})
                mensagens["button"]["label"] = label
                mensagens["botao_label"] = label
    
                _save_db(db)
    
                components = Panels.ObterPainelMensagensBotao(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarMensagensBotaoRespostaModal(disnake.ui.Modal):
        def __init__(self):
            db = ObterDatabase()
            mensagens = _ensure_mensagens(db)
            button_cfg = mensagens.get("button", {})
            response_cfg = button_cfg.get("response", {})

            components = [
                disnake.ui.TextInput(
                    label="Tipo da resposta",
                    placeholder="texto, imagem, audio, musica, video",
                    custom_id="type",
                    style=TextInputStyle.short,
                    required=False,
                    value=str(response_cfg.get("type", "texto") or "texto"),
                ),
                disnake.ui.TextInput(
                    label="Conteudo da resposta",
                    placeholder="Texto enviado no botao",
                    custom_id="content",
                    style=TextInputStyle.long,
                    required=False,
                    value=response_cfg.get("content", ""),
                ),
                disnake.ui.TextInput(
                    label="URL da resposta",
                    placeholder="https://",
                    custom_id="url",
                    style=TextInputStyle.short,
                    required=False,
                    value=response_cfg.get("url", ""),
                ),
            ]
            super().__init__(title="Resposta do Botao", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarMensagensBotaoRespostaModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                resp_type = _normalize_response_type(inter.text_values.get("type") or "texto")
                content = inter.text_values.get("content") or ""
                url = inter.text_values.get("url") or ""
    
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                mensagens.setdefault("button", {})
                mensagens["button"].setdefault("response", {})
                mensagens["button"]["response"]["type"] = resp_type
                mensagens["button"]["response"]["content"] = content
                mensagens["button"]["response"]["url"] = url
    
                _save_db(db)
    
                components = Panels.ObterPainelMensagensBotao(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarMensagensPorCanalSimplesModal(disnake.ui.Modal):
        def __init__(self):
            components = [
                disnake.ui.TextInput(
                    label="Canal (ID ou mencao)",
                    placeholder="Ex: 123456 ou #canal",
                    custom_id="channel_id",
                    style=TextInputStyle.short,
                    required=True,
                ),
                disnake.ui.TextInput(
                    label="Conteudo da mensagem",
                    placeholder="Deixe vazio para remover o conteudo",
                    custom_id="content",
                    style=TextInputStyle.long,
                    required=False,
                ),
            ]
            super().__init__(title="Mensagem simples por canal", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarMensagensPorCanalSimplesModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                raw_channel = inter.text_values.get("channel_id") or ""
                channel_id = _parse_channel_id(raw_channel)
                channel = None
                if channel_id and inter.guild:
                    channel = inter.guild.get_channel(int(channel_id))
                if not channel:
                    components = Panels.ObterPainelMensagensPorCanal(inter)
                    await _v2_edit_original(inter, components)
                    await inter.followup.send(f"{negativo} Canal invalido.", ephemeral=True, delete_after=3)
                    return
    
                content = inter.text_values.get("content") or ""
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                entry = _ensure_por_canal_entry(mensagens, channel_id)
                entry["tipo"] = "simple"
                if content.strip():
                    entry["content"] = content
                else:
                    entry.pop("content", None)
    
                _save_db(db)
    
                components = Panels.ObterPainelMensagensPorCanal(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarMensagensPorCanalEmbedModal(disnake.ui.Modal):
        def __init__(self):
            components = [
                disnake.ui.TextInput(
                    label="Canal (ID ou mencao)",
                    placeholder="Ex: 123456 ou #canal",
                    custom_id="channel_id",
                    style=TextInputStyle.short,
                    required=True,
                ),
                disnake.ui.TextInput(
                    label="Titulo do embed",
                    placeholder="Opcional",
                    custom_id="title",
                    style=TextInputStyle.short,
                    required=False,
                ),
                disnake.ui.TextInput(
                    label="Descricao do embed",
                    placeholder="Texto principal",
                    custom_id="description",
                    style=TextInputStyle.long,
                    required=False,
                ),
                disnake.ui.TextInput(
                    label="Cor (hex)",
                    placeholder="#00ffcc",
                    custom_id="color",
                    style=TextInputStyle.short,
                    required=False,
                ),
                disnake.ui.TextInput(
                    label="Imagem URL",
                    placeholder="https://",
                    custom_id="image",
                    style=TextInputStyle.short,
                    required=False,
                ),
            ]
            super().__init__(title="Mensagem embed por canal", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarMensagensPorCanalEmbedModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                raw_channel = inter.text_values.get("channel_id") or ""
                channel_id = _parse_channel_id(raw_channel)
                channel = None
                if channel_id and inter.guild:
                    channel = inter.guild.get_channel(int(channel_id))
                if not channel:
                    components = Panels.ObterPainelMensagensPorCanal(inter)
                    await _v2_edit_original(inter, components)
                    await inter.followup.send(f"{negativo} Canal invalido.", ephemeral=True, delete_after=3)
                    return
    
                title = inter.text_values.get("title") or ""
                description = inter.text_values.get("description") or ""
                color = inter.text_values.get("color") or ""
                image = inter.text_values.get("image") or ""
    
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                entry = _ensure_por_canal_entry(mensagens, channel_id)
                entry["tipo"] = "embed"
                embed_override = entry.get("embed", {})
                if not isinstance(embed_override, dict):
                    embed_override = {}
                if title.strip():
                    embed_override["title"] = title
                if description.strip():
                    embed_override["description"] = description
                if color.strip():
                    embed_override["color"] = color
                if image.strip():
                    embed_override["image"] = image
                if embed_override:
                    entry["embed"] = embed_override
    
                _save_db(db)
    
                components = Panels.ObterPainelMensagensPorCanal(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarMensagensPorCanalContainerModal(disnake.ui.Modal):
        def __init__(self):
            components = [
                disnake.ui.TextInput(
                    label="Canal (ID ou mencao)",
                    placeholder="Ex: 123456 ou #canal",
                    custom_id="channel_id",
                    style=TextInputStyle.short,
                    required=True,
                ),
                disnake.ui.TextInput(
                    label="Titulo do container",
                    placeholder="Opcional",
                    custom_id="header",
                    style=TextInputStyle.short,
                    required=False,
                ),
                disnake.ui.TextInput(
                    label="Corpo do container",
                    placeholder="Texto principal",
                    custom_id="body",
                    style=TextInputStyle.long,
                    required=False,
                ),
                disnake.ui.TextInput(
                    label="Rodape do container",
                    placeholder="Opcional",
                    custom_id="footer",
                    style=TextInputStyle.short,
                    required=False,
                ),
            ]
            super().__init__(title="Mensagem container por canal", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarMensagensPorCanalContainerModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                raw_channel = inter.text_values.get("channel_id") or ""
                channel_id = _parse_channel_id(raw_channel)
                channel = None
                if channel_id and inter.guild:
                    channel = inter.guild.get_channel(int(channel_id))
                if not channel:
                    components = Panels.ObterPainelMensagensPorCanal(inter)
                    await _v2_edit_original(inter, components)
                    await inter.followup.send(f"{negativo} Canal invalido.", ephemeral=True, delete_after=3)
                    return
    
                header = inter.text_values.get("header") or ""
                body = inter.text_values.get("body") or ""
                footer = inter.text_values.get("footer") or ""
    
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                entry = _ensure_por_canal_entry(mensagens, channel_id)
                entry["tipo"] = "container"
                container_override = entry.get("container", {})
                if not isinstance(container_override, dict):
                    container_override = {}
                if header.strip():
                    container_override["header"] = header
                if body.strip():
                    container_override["body"] = body
                if footer.strip():
                    container_override["footer"] = footer
                if container_override:
                    entry["container"] = container_override
    
                _save_db(db)
    
                components = Panels.ObterPainelMensagensPorCanal(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarMensagensPorCanalBotaoModal(disnake.ui.Modal):
        def __init__(self):
            components = [
                disnake.ui.TextInput(
                    label="Canal (ID ou mencao)",
                    placeholder="Ex: 123456 ou #canal",
                    custom_id="channel_id",
                    style=TextInputStyle.short,
                    required=True,
                ),
                disnake.ui.TextInput(
                    label="Modo do botao",
                    placeholder="none, disabled, interactive",
                    custom_id="mode",
                    style=TextInputStyle.short,
                    required=False,
                ),
                disnake.ui.TextInput(
                    label="Texto do botao",
                    placeholder="Mensagem do sistema",
                    custom_id="label",
                    style=TextInputStyle.short,
                    required=False,
                ),
                disnake.ui.TextInput(
                    label="Estilo do botao",
                    placeholder="primary, secondary, success, danger",
                    custom_id="style",
                    style=TextInputStyle.short,
                    required=False,
                ),
            ]
            super().__init__(title="Botao por canal", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarMensagensPorCanalBotaoModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                raw_channel = inter.text_values.get("channel_id") or ""
                channel_id = _parse_channel_id(raw_channel)
                channel = None
                if channel_id and inter.guild:
                    channel = inter.guild.get_channel(int(channel_id))
                if not channel:
                    components = Panels.ObterPainelMensagensPorCanal(inter)
                    await _v2_edit_original(inter, components)
                    await inter.followup.send(f"{negativo} Canal invalido.", ephemeral=True, delete_after=3)
                    return
    
                mode = inter.text_values.get("mode") or ""
                label = (inter.text_values.get("label") or "").strip()
                style = inter.text_values.get("style") or ""
    
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                entry = _ensure_por_canal_entry(mensagens, channel_id)
                entry.setdefault("button", {})
                if mode.strip():
                    entry["button"]["mode"] = _normalize_button_mode(mode)
                if label:
                    entry["button"]["label"] = label
                if style.strip():
                    entry["button"]["style"] = _normalize_button_style(style)
    
                _save_db(db)
    
                components = Panels.ObterPainelMensagensPorCanal(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarMensagensPorCanalRespostaModal(disnake.ui.Modal):
        def __init__(self):
            components = [
                disnake.ui.TextInput(
                    label="Canal (ID ou mencao)",
                    placeholder="Ex: 123456 ou #canal",
                    custom_id="channel_id",
                    style=TextInputStyle.short,
                    required=True,
                ),
                disnake.ui.TextInput(
                    label="Tipo da resposta",
                    placeholder="texto, imagem, audio, musica, video",
                    custom_id="type",
                    style=TextInputStyle.short,
                    required=False,
                ),
                disnake.ui.TextInput(
                    label="Conteudo da resposta",
                    placeholder="Texto enviado no botao",
                    custom_id="content",
                    style=TextInputStyle.long,
                    required=False,
                ),
                disnake.ui.TextInput(
                    label="URL da resposta",
                    placeholder="https://",
                    custom_id="url",
                    style=TextInputStyle.short,
                    required=False,
                ),
            ]
            super().__init__(title="Resposta por canal", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarMensagensPorCanalRespostaModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                raw_channel = inter.text_values.get("channel_id") or ""
                channel_id = _parse_channel_id(raw_channel)
                channel = None
                if channel_id and inter.guild:
                    channel = inter.guild.get_channel(int(channel_id))
                if not channel:
                    components = Panels.ObterPainelMensagensPorCanal(inter)
                    await _v2_edit_original(inter, components)
                    await inter.followup.send(f"{negativo} Canal invalido.", ephemeral=True, delete_after=3)
                    return
    
                resp_type = inter.text_values.get("type") or ""
                content = inter.text_values.get("content") or ""
                url = inter.text_values.get("url") or ""
    
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                entry = _ensure_por_canal_entry(mensagens, channel_id)
                entry.setdefault("button", {})
                entry["button"].setdefault("response", {})
                if resp_type.strip():
                    entry["button"]["response"]["type"] = _normalize_response_type(resp_type)
                if content.strip():
                    entry["button"]["response"]["content"] = content
                if url.strip():
                    entry["button"]["response"]["url"] = url
    
                _save_db(db)
    
                components = Panels.ObterPainelMensagensPorCanal(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarMensagensPorCanalRemoverModal(disnake.ui.Modal):
        def __init__(self):
            components = [
                disnake.ui.TextInput(
                    label="Canais para remover (um por linha)",
                    placeholder="Ex: 123456 ou #canal",
                    custom_id="channels",
                    style=TextInputStyle.long,
                    required=True,
                ),
            ]
            super().__init__(title="Remover overrides por canal", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarMensagensPorCanalRemoverModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                raw = inter.text_values.get("channels") or ""
                channel_ids = _parse_channel_ids(raw)
                if not channel_ids:
                    components = Panels.ObterPainelMensagensPorCanal(inter)
                    await _v2_edit_original(inter, components)
                    await inter.followup.send(f"{negativo} Nenhum canal valido.", ephemeral=True, delete_after=3)
                    return
    
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                for channel_id in channel_ids:
                    _remove_por_canal_entry(mensagens, channel_id)
    
                _save_db(db)
    
                components = Panels.ObterPainelMensagensPorCanal(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarMensagensPorCanalLimparModal(disnake.ui.Modal):
        def __init__(self):
            components = [
                disnake.ui.TextInput(
                    label="Confirmacao",
                    placeholder="Digite CONFIRMAR para limpar tudo",
                    custom_id="confirm",
                    style=TextInputStyle.short,
                    required=True,
                ),
            ]
            super().__init__(title="Limpar overrides por canal", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarMensagensPorCanalLimparModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                confirm = (inter.text_values.get("confirm") or "").strip().upper()
                if confirm != "CONFIRMAR":
                    components = Panels.ObterPainelMensagensPorCanal(inter)
                    await _v2_edit_original(inter, components)
                    await inter.followup.send(f"{negativo} Confirmacao incorreta.", ephemeral=True, delete_after=3)
                    return
    
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                mensagens["por_canal"] = {}
    
                _save_db(db)
    
                components = Panels.ObterPainelMensagensPorCanal(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarMensagensPorCanalModal(disnake.ui.Modal):
        def __init__(self):
            db = ObterDatabase()
            mensagens = _ensure_mensagens(db)
            por_canal = mensagens.get("por_canal", {})
            linhas = []
            if isinstance(por_canal, dict):
                for channel_id, content in por_canal.items():
                    linhas.append(f"{channel_id} | {content}")
            value = "\n".join(linhas)

            components = [
                disnake.ui.TextInput(
                    label="Mensagens por canal",
                    placeholder="channel_id | conteudo",
                    custom_id="por_canal",
                    style=TextInputStyle.long,
                    required=False,
                    value=value,
                ),
            ]
            super().__init__(title="Mensagens por Canal", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarMensagensPorCanalModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                raw = inter.text_values.get("por_canal") or ""
                overrides = {}
                for line in raw.splitlines():
                    if not line.strip():
                        continue
                    if "|" not in line:
                        continue
                    channel_id, content = line.split("|", 1)
                    channel_id = channel_id.strip()
                    content = content.strip()
                    if not channel_id:
                        continue
                    overrides[channel_id] = content
    
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                mensagens["por_canal"] = overrides
    
                _save_db(db)
    
                components = Panels.ObterPainelMensagensConfig(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarFechamentoModal(disnake.ui.Modal):
        def __init__(self):
            db = ObterDatabase()
            fechamento = _ensure_fechamento(db)

            components = [
                disnake.ui.TextInput(
                    label="IDs dos canais para fechar (linha)",
                    placeholder="Ex: 123... um por linha",
                    custom_id="idscanais",
                    style=TextInputStyle.long,
                    required=False,
                    value="\n".join(fechamento.get("canais", [])),
                ),
                disnake.ui.TextInput(
                    label="Horario para fechar (HH:MM)",
                    placeholder="Ex: 23:00",
                    custom_id="hora_fechar",
                    style=TextInputStyle.short,
                    required=False,
                    value=fechamento.get("horario_fechar") or "",
                ),
                disnake.ui.TextInput(
                    label="Horario para reabrir (HH:MM)",
                    placeholder="Deixe vazio para manter fechado",
                    custom_id="hora_abrir",
                    style=TextInputStyle.short,
                    required=False,
                    value=fechamento.get("horario_abrir") or "",
                ),
                disnake.ui.TextInput(
                    label="Acao (fechar ou limpar)",
                    placeholder="fechar | limpar",
                    custom_id="acao",
                    style=TextInputStyle.short,
                    required=False,
                    value=fechamento.get("acao") or "fechar",
                ),
            ]
            super().__init__(title="Configurar Fechamento de Canais", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarFechamentoModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                canais_raw = inter.text_values["idscanais"]
                hora_fechar = (inter.text_values["hora_fechar"] or "").strip()
                hora_abrir = (inter.text_values["hora_abrir"] or "").strip()
                acao = (inter.text_values["acao"] or "").strip().lower()
    
                def parse_time(value: str) -> Optional[str]:
                    if not value:
                        return ""
                    parts = value.split(":")
                    if len(parts) != 2:
                        return None
                    try:
                        hour = int(parts[0])
                        minute = int(parts[1])
                    except ValueError:
                        return None
                    if hour < 0 or hour > 23 or minute < 0 or minute > 59:
                        return None
                    return f"{hour:02d}:{minute:02d}"
    
                close_time = parse_time(hora_fechar)
                open_time = parse_time(hora_abrir)
                if close_time is None or open_time is None:
                    components = Panels.ObterPainelFechamentoCanais(inter)
                    await _v2_edit_original(inter, components)
                    await inter.followup.send(
                        f"{negativo} Horario invalido. Use HH:MM.",
                        ephemeral=True,
                        delete_after=3,
                    )
                    return
    
                if acao not in ("fechar", "limpar", "nuke", "limpar_fechar"):
                    acao = "fechar"
                if acao in ("nuke", "limpar_fechar"):
                    acao = "limpar"
    
                canais_ids: List[str] = []
                if canais_raw:
                    for canal in canais_raw.split("\n"):
                        canal = canal.strip()
                        if not canal:
                            continue
                        try:
                            canal_id = int(canal)
                        except ValueError:
                            continue
                        channel = inter.guild.get_channel(canal_id) if inter.guild else None
                        if channel:
                            canais_ids.append(str(channel.id))
    
                db = ObterDatabase()
                fechamento = _ensure_fechamento(db)
                fechamento["canais"] = canais_ids
                fechamento["horario_fechar"] = close_time or ""
                fechamento["horario_abrir"] = open_time or ""
                fechamento["acao"] = acao
    
                _save_db(db)
    
                components = Panels.ObterPainelFechamentoCanais(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarFechamentoMensagensModal(disnake.ui.Modal):
        def __init__(self):
            db = ObterDatabase()
            fechamento = _ensure_fechamento(db)
            mensagens_cfg = fechamento.get("mensagens", {})

            components = [
                disnake.ui.TextInput(
                    label="Mensagem ao fechar",
                    placeholder="Use {canal}, {hora}, {data}, {servidor}",
                    custom_id="msg_fechar",
                    style=TextInputStyle.long,
                    required=False,
                    value=mensagens_cfg.get("fechar") or "",
                ),
                disnake.ui.TextInput(
                    label="Mensagem ao reabrir",
                    placeholder="Use {canal}, {hora}, {data}, {servidor}",
                    custom_id="msg_abrir",
                    style=TextInputStyle.long,
                    required=False,
                    value=mensagens_cfg.get("abrir") or "",
                ),
                disnake.ui.TextInput(
                    label="Mensagem ao limpar",
                    placeholder="Use {canal}, {hora}, {data}, {servidor}",
                    custom_id="msg_limpar",
                    style=TextInputStyle.long,
                    required=False,
                    value=mensagens_cfg.get("limpar") or "",
                ),
                disnake.ui.TextInput(
                    label="Texto do botao",
                    placeholder="Mensagem do sistema",
                    custom_id="botao_label",
                    style=TextInputStyle.short,
                    required=False,
                    value=fechamento.get("botao_label") or "Mensagem do sistema",
                ),
            ]
            super().__init__(title="Mensagens do Fechamento", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarFechamentoMensagensModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                msg_fechar = inter.text_values["msg_fechar"]
                msg_abrir = inter.text_values["msg_abrir"]
                msg_limpar = inter.text_values["msg_limpar"]
                botao_label = (inter.text_values["botao_label"] or "Mensagem do sistema").strip()
    
                db = ObterDatabase()
                fechamento = _ensure_fechamento(db)
                fechamento["mensagens"]["fechar"] = msg_fechar
                fechamento["mensagens"]["abrir"] = msg_abrir
                fechamento["mensagens"]["limpar"] = msg_limpar
                fechamento["botao_label"] = botao_label or "Mensagem do sistema"
    
                _save_db(db)
    
                components = Panels.ObterPainelFechamentoCanais(inter)
                await _v2_edit_original(inter, components)
    
    class AlterarReacaoModal(disnake.ui.Modal):
        def __init__(self):
            db = ObterDatabase()
            reacoes = db["reacoes"]

            components = [
                disnake.ui.TextInput(
                    label="IDs dos canais para reações (linha)",
                    placeholder="Deixe em branco para desativar, serve para todos os campos.",
                    custom_id="idscanais",
                    style=TextInputStyle.long,
                    required=False,
                    value="\n".join(reacoes["canal"])
                ),
                disnake.ui.TextInput(
                    label="Emoji da reação",
                    placeholder="🎈 ou <:emoji:123456789101112>",
                    custom_id="emoji",
                    style=TextInputStyle.short,
                    required=False,
                    value=reacoes["emoji"]
                ),
            ]
            super().__init__(title="Configurar Reações Automáticas", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AlterarReacaoModal"}):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                
                canais = inter.text_values["idscanais"]
                emoji = inter.text_values["emoji"]
    
                if canais:
                    canais = canais.split("\n")
                else:
                    canais = []
    
                if not emoji:
                    emoji = ""
    
                db = ObterDatabase()
                db["reacoes"]["canal"] = canais
                db["reacoes"]["emoji"] = emoji
    
                _save_db(db)
    
                components = Panels.ObterPainelReacoes(inter)
                await _v2_edit_original(inter, components)
    
    class AdicionarContadorModal(disnake.ui.Modal):
        def __init__(self):
            components = [
                disnake.ui.TextInput(
                    label="Prefixo do contador",
                    placeholder="Ex: Staff Online, Moderadores",
                    custom_id="prefixo",
                    style=TextInputStyle.short,
                    max_length=50,
                    required=True,
                )
            ]
            super().__init__(title="Adicionar contador de membros", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.acoes_auto", extra={"modal": "AdicionarContadorModal"}):
                prefixo_raw = (inter.text_values.get("prefixo") or "").strip()
                if not inter.guild:
                    return await inter.response.send_message(f"{negativo} Servidor invalido.", ephemeral=True)  # noqa: F403
                if not prefixo_raw:
                    return await inter.response.send_message(f"{negativo} Prefixo nao pode ficar vazio.", ephemeral=True)  # noqa: F403
    
                prefixo = _sanitize_cont_prefix(prefixo_raw)
                if not prefixo:
                    return await inter.response.send_message(
                        f"{negativo} Prefixo invalido. Use letras, numeros e espacos.",  # noqa: F403
                        ephemeral=True,
                    )
    
                _PENDING_CONT_MEMBERS[str(inter.user.id)] = {
                    "prefixo": prefixo,
                    "guild_id": inter.guild.id,
                }
    
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelContMembrosSelecionarCanal(inter, prefixo, str(inter.user.id))
                await _v2_edit_original(inter, components)
    
                if prefixo != prefixo_raw:
                    await inter.followup.send(
                        f"{positivo} Prefixo ajustado para `{prefixo}`.",  # noqa: F403
                        ephemeral=True,
                    )
    
# para facilitar o processo
def ObterDatabase():
    with open("Database/Server/acoesauto.json") as f:
        db = json.load(f)
    if not isinstance(db, dict):
        db = {}
    _ensure_fechamento(db)
    _ensure_mensagens(db)
    _ensure_cont_membros(db)
    return db


def _ensure_fechamento(db: dict) -> dict:
    fechamento = db.get("fechamento_canais")
    if not isinstance(fechamento, dict):
        fechamento = {}
    fechamento.setdefault("sistema", False)
    fechamento.setdefault("canais", [])
    fechamento.setdefault("horario_fechar", "")
    fechamento.setdefault("horario_abrir", "")
    fechamento.setdefault("acao", "fechar")
    fechamento.setdefault("botao_label", "Mensagem do sistema")
    fechamento.setdefault(
        "mensagens",
        {
            "fechar": "O canal {canal} foi fechado automaticamente as {hora}.",
            "abrir": "O canal {canal} foi reaberto automaticamente as {hora}.",
            "limpar": "O canal {canal} foi limpo e fechado automaticamente as {hora}.",
        },
    )
    fechamento.setdefault(
        "notificar",
        {
            "fechar": True,
            "abrir": True,
            "limpar": True,
        },
    )
    fechamento.setdefault(
        "estado",
        {
            "ultimo": {},
            "fechados": [],
            "perms": {},
        },
    )
    db["fechamento_canais"] = fechamento
    return fechamento


async def _cont_membros_update_guild(bot: commands.Bot, guild: Optional[disnake.Guild], cont_membros: dict) -> None:
    if not guild or not cont_membros:
        return
    contadores = _cont_membros_for_guild(cont_membros.get("contadores", []), guild.id)
    if not contadores:
        return
    estilo = cont_membros.get("estilo", 0)
    for contador in contadores:
        try:
            canal_id = contador.get("canal_id")
            cargo_id = contador.get("cargo_id")
            if canal_id is None or cargo_id is None:
                continue
            canal = guild.get_channel(int(canal_id))
            if not canal or not isinstance(canal, disnake.VoiceChannel):
                continue
            cargo = guild.get_role(int(cargo_id))
            if not cargo:
                continue
            membros_com_cargo = len(cargo.members)
            prefixo = str(contador.get("prefixo") or "Contador")
            novo_nome = _cont_membros_format_name(prefixo, membros_com_cargo, estilo)
            if canal.name != novo_nome:
                await canal.edit(name=novo_nome, reason="Atualizacao do contador de membros")
                await asyncio.sleep(1)
        except Exception:
            continue



def _acoes_scope(cid: str) -> Optional[str]:
    if not cid:
        return None
    if cid.startswith("AcoesAutoMsgBtn:"):
        return None
    if cid == "GerenciarAcoesAutomaticas":
        return "acoes_auto.panel"
    if cid.startswith("AcessarRepostagemAcoesAuto"):
        return "acoes_auto.repostagem"
    if cid.startswith("AcessarLimpezaAcoesAuto"):
        return "acoes_auto.limpeza"
    if cid.startswith("AcessarMensagensAcoesAuto") or cid.startswith("Mensagens") or cid.startswith("ConfigurarSistemaMensagens"):
        return "acoes_auto.mensagens"
    if cid.startswith("AcessarReacoesAcoesAuto") or cid.startswith("ConfigurarSistemaReacoes"):
        return "acoes_auto.reacoes"
    if cid.startswith("AcessarContMembrosAcoesAuto") or cid.startswith("ContMembros_"):
        return "acoes_auto.cont_membros"
    if cid.startswith("AcessarFechamentoAcoesAuto") or cid.startswith("ConfigurarSistemaFechamento") or cid.startswith("AlternarNotifFechamento"):
        return "acoes_auto.fechamento"
    if cid.startswith("AtivarDesativarSistemaAcoesAuto_"):
        sistema = cid.replace("AtivarDesativarSistemaAcoesAuto_", "")
        return {
            "repostagem": "acoes_auto.repostagem",
            "limpeza": "acoes_auto.limpeza",
            "mensagens": "acoes_auto.mensagens",
            "reacoes": "acoes_auto.reacoes",
            "cont_membros": "acoes_auto.cont_membros",
            "fechamento_canais": "acoes_auto.fechamento",
        }.get(sistema)
    if cid.startswith("ConfigurarSistemaLimpeza"):
        return "acoes_auto.limpeza"
    return None

class Panels():
    @staticmethod
    def ObterPainelInicial(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = ObterDatabase()
        repostagem = db.get("repostagem", {})
        limpeza = db.get("limpeza", {})
        mensagens = db.get("mensagens", {})
        reacoes = db.get("reacoes", {})
        cont_membros = _ensure_cont_membros(db)
        fechamento = _ensure_fechamento(db)

        enabled = 0
        for entry in (repostagem, limpeza, mensagens, reacoes, cont_membros, fechamento):
            if isinstance(entry, dict) and entry.get("sistema"):
                enabled += 1

        header = "**Acoes Automaticas**\n-# Configure automacoes do servidor e monitore os modulos ativos."
        summary = (
            f"{config2} **Sistemas ativos:** `{enabled}/6`\n"  # noqa: F403
            f"{rotas} **Repostagem:** {_status_text(bool(repostagem.get('sistema', False)))}\n"  # noqa: F403
            f"{apagar} **Limpeza:** {_status_text(bool(limpeza.get('sistema', False)))}\n"  # noqa: F403
            f"{mensagem} **Mensagens:** {_status_text(bool(mensagens.get('sistema', False)))}\n"  # noqa: F403
            f"{brilhinho} **Reacoes:** {_status_text(bool(reacoes.get('sistema', False)))}\n"  # noqa: F403
            f"{users} **Contadores:** {_status_text(bool(cont_membros.get('sistema', False)))}\n"  # noqa: F403
            f"{safety} **Fechamento:** {_status_text(bool(fechamento.get('sistema', False)))}"  # noqa: F403
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(summary),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(style=disnake.ButtonStyle.primary, label="Repostagem", emoji=rotas, custom_id="AcessarRepostagemAcoesAuto"),
                    ui.Button(style=disnake.ButtonStyle.primary, label="Limpeza", emoji=apagar, custom_id="AcessarLimpezaAcoesAuto"),
                    ui.Button(style=disnake.ButtonStyle.primary, label="Mensagens", emoji=mensagem, custom_id="AcessarMensagensAcoesAuto"),
                    ui.Button(style=disnake.ButtonStyle.primary, label="Reacoes", emoji=brilhinho, custom_id="AcessarReacoesAcoesAuto"),
                ),
                ui.ActionRow(
                    ui.Button(style=disnake.ButtonStyle.primary, label="Fechamento de canais", emoji=safety, custom_id="AcessarFechamentoAcoesAuto"),
                    ui.Button(style=disnake.ButtonStyle.primary, label="Contadores", emoji=users, custom_id="AcessarContMembrosAcoesAuto"),
                ),
                ui.ActionRow(
                    ui.Button(label="Voltar", emoji=voltar, custom_id="PainelInicial", style=disnake.ButtonStyle.secondary),
                ),
            )
        ]

    @staticmethod
    def ObterPainelRepostagem(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = ObterDatabase()
        repostagem = db.get("repostagem", {})
        sistema = bool(repostagem.get("sistema")) if isinstance(repostagem, dict) else False

        status = _status_text(sistema)
        button_label = "Desabilitar" if sistema else "Habilitar"
        button_style = disnake.ButtonStyle.danger if sistema else disnake.ButtonStyle.success

        header = "**Repostagem**\n-# Acoes Automaticas"
        desc = (
            "Seu bot vai repostar produtos periodicamente para manter a visibilidade.\n"
            "-# Intervalo base de 3 horas, ajustado automaticamente conforme o volume."
        )
        details = (
            f"{rotas} **Sistema:** {status}\n"  # noqa: F403
            f"{clock} **Intervalo base:** `3 horas`"  # noqa: F403
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(desc),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(label=button_label, style=button_style, emoji=rotas, custom_id="AtivarDesativarSistemaAcoesAuto_repostagem"),
                    ui.Button(label="Voltar", emoji=voltar, custom_id="GerenciarAcoesAutomaticas", style=disnake.ButtonStyle.secondary),
                ),
            )
        ]

    @staticmethod
    def ObterPainelLimpeza(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = ObterDatabase()
        limpeza = db.get("limpeza", {})
        sistema = bool(limpeza.get("sistema")) if isinstance(limpeza, dict) else False
        canais = limpeza.get("canal", []) if isinstance(limpeza, dict) else []
        delay = limpeza.get("delay") if isinstance(limpeza, dict) else None

        status = _status_text(sistema)
        delay_text = _format_delay(delay)
        canais_text = _format_channels(inter, canais)

        button_label = "Desabilitar" if sistema else "Habilitar"
        button_style = disnake.ButtonStyle.danger if sistema else disnake.ButtonStyle.success

        header = "**Limpeza**\n-# Acoes Automaticas"
        desc = "Limpeza automatica de mensagens nos canais definidos pela configuracao."
        details = (
            f"{apagar} **Sistema:** {status}\n"  # noqa: F403
            f"{clock} **Delay:** {delay_text}\n"  # noqa: F403
            f"{canal} **Canais:**\n{canais_text}"  # noqa: F403
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(desc),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(label=button_label, style=button_style, emoji=apagar, custom_id="AtivarDesativarSistemaAcoesAuto_limpeza"),
                    ui.Button(label="Configurar", style=disnake.ButtonStyle.primary, emoji=editar, custom_id="ConfigurarSistemaLimpeza"),
                    ui.Button(label="Voltar", emoji=voltar, custom_id="GerenciarAcoesAutomaticas", style=disnake.ButtonStyle.secondary),
                ),
            )
        ]

    @staticmethod
    def ObterPainelMensagens(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = ObterDatabase()
        mensagens = _ensure_mensagens(db)
        sistema = bool(mensagens.get("sistema"))
        canais = mensagens.get("canal", [])
        delay = mensagens.get("delay")
        content = mensagens.get("content", "")
        tipo = mensagens.get("tipo", "simple")
        button_cfg = mensagens.get("button", {})
        button_mode = button_cfg.get("mode", "disabled")
        botao_label = button_cfg.get("label") or mensagens.get("botao_label", "Mensagem do sistema")
        button_response = button_cfg.get("response", {})
        por_canal = mensagens.get("por_canal", {})
        por_canal_total = len(por_canal) if isinstance(por_canal, dict) else 0

        status = _status_text(sistema)
        delay_text = _format_delay(delay)
        canais_text = _format_channels(inter, canais)
        content_text = _format_content(content)
        tipo_text = _format_mensagem_tipo(tipo)
        button_text = _format_button_mode(button_mode)
        response_text = _format_button_response(button_response)

        button_label = "Desabilitar" if sistema else "Habilitar"
        button_style = disnake.ButtonStyle.danger if sistema else disnake.ButtonStyle.success

        header = "**Mensagens**\n-# Acoes Automaticas"
        desc = "Envio automatico de mensagens nos canais configurados."
        details = (
            f"{bot} **Sistema:** {status}\n"  # noqa: F403
            f"{clock} **Delay:** {delay_text}\n"  # noqa: F403
            f"{canal} **Canais:**\n{canais_text}\n"  # noqa: F403
            f"{mensagem} **Tipo:** `{tipo_text}`\n"  # noqa: F403
            f"{mensagem} **Conteudo:**\n{content_text}\n"  # noqa: F403
            f"{fields} **Botao:** `{button_text}` | `{botao_label}`\n"  # noqa: F403
            f"{fields} **Resposta:** {response_text}\n"  # noqa: F403
            f"{canal} **Por canal:** `{por_canal_total}`"  # noqa: F403
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(desc),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(label=button_label, style=button_style, emoji=bot, custom_id="AtivarDesativarSistemaAcoesAuto_mensagens"),
                    ui.Button(label="Personalizar", style=disnake.ButtonStyle.primary, emoji=editar, custom_id="ConfigurarSistemaMensagens"),
                    ui.Button(label="Voltar", emoji=voltar, custom_id="GerenciarAcoesAutomaticas", style=disnake.ButtonStyle.secondary),
                ),
            )
        ]

    @staticmethod
    def ObterPainelMensagensTipo(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = ObterDatabase()
        mensagens = _ensure_mensagens(db)
        tipo_text = _format_mensagem_tipo(mensagens.get("tipo", "simple"))

        header = "**Mensagens**\n-# Escolha o tipo"
        details = f"{mensagem} **Tipo atual:** `{tipo_text}`"  # noqa: F403
        notes = "-# Selecione o tipo para liberar a personalizacao."

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.TextDisplay(notes),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(label="Mensagem normal", style=disnake.ButtonStyle.success, emoji=mensagem, custom_id="MensagensTipo_simple"),  # noqa: F403
                    ui.Button(label="Mensagem embed", style=disnake.ButtonStyle.success, emoji=embedE, custom_id="MensagensTipo_embed"),  # noqa: F403
                    ui.Button(label="Mensagem container", style=disnake.ButtonStyle.success, emoji=preview, custom_id="MensagensTipo_container"),  # noqa: F403
                ),
                ui.ActionRow(
                    ui.Button(label="Voltar", emoji=voltar, custom_id="AcessarMensagensAcoesAuto", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
            )
        ]

    @staticmethod
    def ObterPainelMensagensConfig(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = ObterDatabase()
        mensagens = _ensure_mensagens(db)
        tipo_raw = str(mensagens.get("tipo") or "simple").strip().lower()
        if tipo_raw not in ("simple", "embed", "container"):
            tipo_raw = "simple"
        tipo_text = _format_mensagem_tipo(tipo_raw)
        button_cfg = mensagens.get("button", {})
        button_mode = _format_button_mode(button_cfg.get("mode"))
        button_label = button_cfg.get("label") or mensagens.get("botao_label", "Mensagem do sistema")
        response_text = _format_button_response(button_cfg.get("response", {}))
        button_mode_raw = str(button_cfg.get("mode") or "disabled").strip().lower()
        response_disabled = button_mode_raw != "interactive"
        por_canal = mensagens.get("por_canal", {})
        por_canal_total = len(por_canal) if isinstance(por_canal, dict) else 0

        header = f"**Mensagens**\n-# Personalizacao {tipo_text}"
        details = (
            f"{mensagem} **Tipo:** `{tipo_text}`\n"  # noqa: F403
            f"{fields} **Botao:** `{button_mode}` | `{button_label}`\n"  # noqa: F403
            f"{fields} **Resposta:** {response_text}\n"  # noqa: F403
            f"{canal} **Por canal:** `{por_canal_total}`"  # noqa: F403
        )
        notes = "-# Use os botoes abaixo para configurar conteudo, botao e overrides."

        config_buttons = [
            ui.Button(label="Basico", style=disnake.ButtonStyle.primary, emoji=config2, custom_id="MensagensBasico"),  # noqa: F403
        ]
        if tipo_raw == "embed":
            config_buttons.append(
                ui.Button(label="Embed", style=disnake.ButtonStyle.primary, emoji=embedE, custom_id="MensagensEmbed")  # noqa: F403
            )
        elif tipo_raw == "container":
            config_buttons.append(
                ui.Button(label="Container", style=disnake.ButtonStyle.primary, emoji=preview, custom_id="MensagensContainer")  # noqa: F403
            )
        else:
            config_buttons.append(
                ui.Button(label="Conteudo", style=disnake.ButtonStyle.primary, emoji=mensagem, custom_id="MensagensConteudo")  # noqa: F403
            )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.TextDisplay(notes),
                ui.Separator(),
                ui.ActionRow(*config_buttons),
                ui.ActionRow(
                    ui.Button(label="Botao", style=disnake.ButtonStyle.secondary, emoji=fields, custom_id="MensagensBotao"),  # noqa: F403
                    ui.Button(label="Por canal", style=disnake.ButtonStyle.secondary, emoji=canal, custom_id="MensagensPorCanal"),  # noqa: F403
                ),
                ui.ActionRow(
                    ui.Button(label="Trocar tipo", style=disnake.ButtonStyle.secondary, emoji=config2, custom_id="MensagensEscolherTipo"),  # noqa: F403
                    ui.Button(label="Voltar", emoji=voltar, custom_id="AcessarMensagensAcoesAuto", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
            )
        ]

    @staticmethod
    def ObterPainelMensagensBotao(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = ObterDatabase()
        mensagens = _ensure_mensagens(db)
        button_cfg = mensagens.get("button", {})
        mode = _normalize_button_mode(button_cfg.get("mode"))
        label = button_cfg.get("label") or mensagens.get("botao_label", "Mensagem do sistema")
        style = _normalize_button_style(button_cfg.get("style"))
        response_text = _format_button_response(button_cfg.get("response", {}))
        response_disabled = mode != "interactive"

        header = "**Mensagens**\n-# Configuracao do botao"
        details = (
            f"{fields} **Modo:** `{_format_button_mode(mode)}`\n"  # noqa: F403
            f"{fields} **Texto:** `{label}`\n"  # noqa: F403
            f"{fields} **Estilo:** `{_format_button_style(style)}`\n"  # noqa: F403
            f"{bot} **Resposta:** {response_text}"  # noqa: F403
        )
        notes = "-# Modo interativo libera resposta. Modo none remove o botao."

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.TextDisplay(notes),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(label="Sem botao", style=disnake.ButtonStyle.danger, emoji=apagar, custom_id="MensagensBotaoModo_none"),  # noqa: F403
                    ui.Button(label="Botao desativado", style=disnake.ButtonStyle.secondary, emoji=negativo, custom_id="MensagensBotaoModo_disabled"),  # noqa: F403
                    ui.Button(label="Botao interativo", style=disnake.ButtonStyle.success, emoji=positivo, custom_id="MensagensBotaoModo_interactive"),  # noqa: F403
                ),
                ui.ActionRow(
                    ui.Button(label="Texto do botao", style=disnake.ButtonStyle.primary, emoji=mensagem, custom_id="MensagensBotaoLabel"),  # noqa: F403
                    ui.Button(label="Primario", style=disnake.ButtonStyle.secondary, emoji=config2, custom_id="MensagensBotaoStyle_primary"),  # noqa: F403
                    ui.Button(label="Secundario", style=disnake.ButtonStyle.secondary, emoji=config2, custom_id="MensagensBotaoStyle_secondary"),  # noqa: F403
                    ui.Button(label="Sucesso", style=disnake.ButtonStyle.secondary, emoji=config2, custom_id="MensagensBotaoStyle_success"),  # noqa: F403
                    ui.Button(label="Perigo", style=disnake.ButtonStyle.secondary, emoji=config2, custom_id="MensagensBotaoStyle_danger"),  # noqa: F403
                ),
                ui.ActionRow(
                    ui.Button(label="Resposta do botao", style=disnake.ButtonStyle.primary, emoji=bot, custom_id="MensagensBotaoResposta", disabled=response_disabled),  # noqa: F403
                    ui.Button(label="Voltar", emoji=voltar, custom_id="MensagensConfigVoltar", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
            )
        ]

    @staticmethod
    def ObterPainelMensagensPorCanal(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = ObterDatabase()
        mensagens = _ensure_mensagens(db)
        por_canal = mensagens.get("por_canal", {})
        total = len(por_canal) if isinstance(por_canal, dict) else 0
        lista = _format_por_canal_list(inter, mensagens)

        header = "**Mensagens**\n-# Configuracao por canal"
        details = f"{canal} **Overrides ativos:** `{total}`\n{lista}"  # noqa: F403
        notes = "-# Resposta so funciona se o botao estiver interativo no canal."

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.TextDisplay(notes),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(label="Mensagem simples", style=disnake.ButtonStyle.primary, emoji=mensagem, custom_id="MensagensPorCanalSimples"),  # noqa: F403
                    ui.Button(label="Mensagem embed", style=disnake.ButtonStyle.primary, emoji=embedE, custom_id="MensagensPorCanalEmbed"),  # noqa: F403
                    ui.Button(label="Mensagem container", style=disnake.ButtonStyle.primary, emoji=preview, custom_id="MensagensPorCanalContainer"),  # noqa: F403
                ),
                ui.ActionRow(
                    ui.Button(label="Botao do canal", style=disnake.ButtonStyle.secondary, emoji=fields, custom_id="MensagensPorCanalBotao"),  # noqa: F403
                    ui.Button(label="Resposta do botao", style=disnake.ButtonStyle.secondary, emoji=bot, custom_id="MensagensPorCanalResposta"),  # noqa: F403
                    ui.Button(label="Remover canal", style=disnake.ButtonStyle.danger, emoji=apagar, custom_id="MensagensPorCanalRemover"),  # noqa: F403
                ),
                ui.ActionRow(
                    ui.Button(label="Limpar tudo", style=disnake.ButtonStyle.danger, emoji=apagar, custom_id="MensagensPorCanalLimpar"),  # noqa: F403
                    ui.Button(label="Voltar", emoji=voltar, custom_id="MensagensConfigVoltar", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
            )
        ]

    @staticmethod
    def ObterPainelFechamentoCanais(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = ObterDatabase()
        fechamento = _ensure_fechamento(db)

        sistema = bool(fechamento.get("sistema"))
        canais = fechamento.get("canais", [])
        hora_fechar = fechamento.get("horario_fechar", "")
        hora_abrir = fechamento.get("horario_abrir", "")
        acao = fechamento.get("acao", "fechar")
        botao_label = fechamento.get("botao_label", "Mensagem do sistema")

        notificar = fechamento.get("notificar", {})
        notificar_fechar = bool(notificar.get("fechar", True))
        notificar_abrir = bool(notificar.get("abrir", True))
        notificar_limpar = bool(notificar.get("limpar", True))

        mensagens_cfg = fechamento.get("mensagens", {})
        msg_fechar = _shorten_text(mensagens_cfg.get("fechar", ""))
        msg_abrir = _shorten_text(mensagens_cfg.get("abrir", ""))
        msg_limpar = _shorten_text(mensagens_cfg.get("limpar", ""))

        status = _status_text(sistema)
        canais_text = _format_channels(inter, canais)
        fechar_text = _format_time(hora_fechar)
        abrir_text = _format_time(hora_abrir)
        acao_text = _format_action(acao)

        button_label = "Desabilitar" if sistema else "Habilitar"
        button_style = disnake.ButtonStyle.danger if sistema else disnake.ButtonStyle.success

        header = "**Fechamento de canais**\n-# Acoes Automaticas"
        desc = "Feche, limpe e reabra canais automaticamente em horarios definidos."
        details = (
            f"{safety} **Sistema:** {status}\n"  # noqa: F403
            f"{clock} **Fechar:** {fechar_text}\n"  # noqa: F403
            f"{clock} **Reabrir:** {abrir_text}\n"  # noqa: F403
            f"{safety} **Acao:** {acao_text}\n"  # noqa: F403
            f"{canal} **Canais:**\n{canais_text}\n"  # noqa: F403
            f"{mensagem} **Botao:** `{botao_label}`"  # noqa: F403
        )
        notify_text = (
            f"{mensagem} **Avisos:**\n"
            f"- Fechar: {_format_bool(notificar_fechar)}\n"
            f"- Abrir: {_format_bool(notificar_abrir)}\n"
            f"- Limpar: {_format_bool(notificar_limpar)}"
        )
        messages_preview = (
            f"{mensagem} **Mensagens:**\n"  # noqa: F403
            f"- Fechar: `{msg_fechar or 'Nao definido'}`\n"
            f"- Abrir: `{msg_abrir or 'Nao definido'}`\n"
            f"- Limpar: `{msg_limpar or 'Nao definido'}`"
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(desc),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.TextDisplay(notify_text),
                ui.Separator(),
                ui.TextDisplay(messages_preview),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(label=button_label, style=button_style, emoji=safety, custom_id="AtivarDesativarSistemaAcoesAuto_fechamento_canais"),
                    ui.Button(label="Configurar horarios", style=disnake.ButtonStyle.primary, emoji=clock, custom_id="ConfigurarSistemaFechamento"),
                    ui.Button(label="Mensagens", style=disnake.ButtonStyle.primary, emoji=mensagem, custom_id="ConfigurarSistemaFechamentoMensagens"),
                ),
                ui.ActionRow(
                    ui.Button(
                        label="Aviso fechar",
                        style=disnake.ButtonStyle.success if notificar_fechar else disnake.ButtonStyle.secondary,
                        emoji=safety,  # noqa: F403
                        custom_id="AlternarNotifFechamento_fechar",
                    ),
                    ui.Button(
                        label="Aviso abrir",
                        style=disnake.ButtonStyle.success if notificar_abrir else disnake.ButtonStyle.secondary,
                        emoji=arrow,  # noqa: F403
                        custom_id="AlternarNotifFechamento_abrir",
                    ),
                    ui.Button(
                        label="Aviso limpar",
                        style=disnake.ButtonStyle.success if notificar_limpar else disnake.ButtonStyle.secondary,
                        emoji=apagar,  # noqa: F403
                        custom_id="AlternarNotifFechamento_limpar",
                    ),
                ),
                ui.ActionRow(
                    ui.Button(label="Voltar", emoji=voltar, custom_id="GerenciarAcoesAutomaticas", style=disnake.ButtonStyle.secondary),
                ),
            )
        ]

    @staticmethod
    def ObterPainelReacoes(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = ObterDatabase()
        reacoes = db.get("reacoes", {})
        sistema = bool(reacoes.get("sistema")) if isinstance(reacoes, dict) else False
        canais = reacoes.get("canal", []) if isinstance(reacoes, dict) else []
        emoji = reacoes.get("emoji", "") if isinstance(reacoes, dict) else ""

        status = _status_text(sistema)
        canais_text = _format_channels(inter, canais)
        emoji_text = _format_emoji(emoji)

        button_label = "Desabilitar" if sistema else "Habilitar"
        button_style = disnake.ButtonStyle.danger if sistema else disnake.ButtonStyle.success

        header = "**Reacoes**\n-# Acoes Automaticas"
        desc = "Reaja automaticamente as novas mensagens nos canais selecionados."
        details = (
            f"{brilhinho} **Sistema:** {status}\n"  # noqa: F403
            f"{mensagem} **Emoji:** {emoji_text}\n"  # noqa: F403
            f"{canal} **Canais:**\n{canais_text}"  # noqa: F403
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(desc),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(label=button_label, style=button_style, emoji=brilhinho, custom_id="AtivarDesativarSistemaAcoesAuto_reacoes"),
                    ui.Button(label="Configurar", style=disnake.ButtonStyle.primary, emoji=editar, custom_id="ConfigurarSistemaReacoes"),
                    ui.Button(label="Voltar", emoji=voltar, custom_id="GerenciarAcoesAutomaticas", style=disnake.ButtonStyle.secondary),
                ),
            )
        ]

    @staticmethod
    def ObterPainelContMembros(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = ObterDatabase()
        cont_membros = _ensure_cont_membros(db)
        contadores = _cont_membros_for_guild(cont_membros.get("contadores", []), inter.guild.id if inter.guild else None)
        sistema = bool(cont_membros.get("sistema"))
        estilo = cont_membros.get("estilo", 0)

        status = _status_text(sistema)
        estilo_text = _cont_membros_style_label(estilo)
        total = len(contadores)
        lista = _format_cont_membros_lista(inter, contadores)

        button_label = "Desabilitar" if sistema else "Habilitar"
        button_style = disnake.ButtonStyle.danger if sistema else disnake.ButtonStyle.success
        remover_disabled = not contadores or not sistema
        atualizar_disabled = not contadores or not sistema
        estilo_disabled = not contadores or not sistema

        header = "**Contador de membros**\n-# Acoes Automaticas"
        desc = "Crie contadores de membros por cargo em canais de voz."
        details = (
            f"{users} **Sistema:** {status}\n"  # noqa: F403
            f"{config2} **Total:** `{total}`\n"  # noqa: F403
            f"{editar} **Estilo:** `{estilo_text}`"  # noqa: F403
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(desc),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.TextDisplay(lista),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(label=button_label, style=button_style, emoji=users, custom_id="ContMembros_ToggleSistema"),
                    ui.Button(label="Adicionar", style=disnake.ButtonStyle.success, emoji=mais2, custom_id="ContMembros_Adicionar", disabled=not sistema),
                    ui.Button(label="Remover", style=disnake.ButtonStyle.danger, emoji=menos2, custom_id="ContMembros_Remover", disabled=remover_disabled),
                    ui.Button(label="Atualizar", style=disnake.ButtonStyle.primary, emoji=reload, custom_id="ContMembros_AtualizarAgora", disabled=atualizar_disabled),
                ),
                ui.ActionRow(
                    ui.Button(label="Trocar estilo", style=disnake.ButtonStyle.secondary, emoji=editar, custom_id="ContMembros_TrocarEstilo", disabled=estilo_disabled),
                    ui.Button(label="Voltar", emoji=voltar, custom_id="GerenciarAcoesAutomaticas", style=disnake.ButtonStyle.secondary),
                ),
            )
        ]

    @staticmethod
    def ObterPainelContMembrosRemover(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = ObterDatabase()
        cont_membros = _ensure_cont_membros(db)
        contadores_raw = cont_membros.get("contadores", [])
        contadores = _cont_membros_for_guild(contadores_raw, inter.guild.id if inter.guild else None)

        if not contadores:
            return Panels.ObterPainelContMembros(inter)

        options: List[disnake.SelectOption] = []
        for idx, contador in enumerate(contadores_raw):
            if not isinstance(contador, dict):
                continue
            entry_gid = contador.get("guild_id")
            if inter.guild and entry_gid is not None:
                try:
                    if int(entry_gid) != int(inter.guild.id):
                        continue
                except Exception:
                    continue
            prefixo = str(contador.get("prefixo") or "Contador")
            canal_id = contador.get("canal_id")
            cargo_id = contador.get("cargo_id")
            canal = inter.guild.get_channel(int(canal_id)) if inter.guild and canal_id else None
            role = inter.guild.get_role(int(cargo_id)) if inter.guild and cargo_id else None
            canal_label = canal.name if canal else str(canal_id)
            cargo_label = role.name if role else str(cargo_id)
            descricao = f"Canal: {canal_label} | Cargo: {cargo_label}"
            options.append(
                disnake.SelectOption(
                    label=prefixo[:100],
                    value=str(idx),
                    description=descricao[:100],
                    emoji=cargo,
                )
            )
        if not options:
            return Panels.ObterPainelContMembros(inter)

        header = "**Contador de membros**\n-# Remover contador"
        desc = "Selecione um contador para remover."

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(desc),
                ui.Separator(),
                ui.ActionRow(
                    ui.StringSelect(
                        placeholder="Selecionar contador",
                        options=options[:25],
                        custom_id="ContMembros_SelectContador",
                        min_values=1,
                        max_values=1,
                    )
                ),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(label="Voltar", emoji=voltar, custom_id="ContMembros_VoltarGerenciar", style=disnake.ButtonStyle.secondary),
                ),
            )
        ]

    @staticmethod
    def ObterPainelContMembrosSelecionarCanal(
        inter: disnake.MessageInteraction, prefixo: str, user_id: str
    ) -> List[ui.UIComponent]:
        header = "**Contador de membros**\n-# Adicionar contador"
        desc = (
            f"{mensagem} **Prefixo:** `{prefixo}`\n"  # noqa: F403
            f"{canal} Selecione o canal de voz do contador."  # noqa: F403
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(desc),
                ui.Separator(),
                ui.ActionRow(
                    ui.ChannelSelect(
                        placeholder="Selecione um canal de voz",
                        custom_id=f"ContMembros_SelecionarCanal:{user_id}",
                        min_values=1,
                        max_values=1,
                        channel_types=[disnake.ChannelType.voice],
                    )
                ),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(label="Cancelar", emoji=voltar, custom_id="ContMembros_VoltarGerenciar", style=disnake.ButtonStyle.secondary),
                ),
            )
        ]

    @staticmethod
    def ObterPainelContMembrosSelecionarCargo(
        inter: disnake.MessageInteraction, prefixo: str, canal_id: str, user_id: str
    ) -> List[ui.UIComponent]:
        header = "**Contador de membros**\n-# Selecionar cargo"
        desc = (
            f"{mensagem} **Prefixo:** `{prefixo}`\n"  # noqa: F403
            f"{canal} **Canal:** <#{canal_id}>\n"  # noqa: F403
            f"{cargo} Selecione o cargo a ser contado."  # noqa: F403
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(desc),
                ui.Separator(),
                ui.ActionRow(
                    ui.RoleSelect(
                        placeholder="Selecione um cargo",
                        custom_id=f"ContMembros_SelecionarCargo:{user_id}",
                        min_values=1,
                        max_values=1,
                    )
                ),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(
                        label="Voltar",
                        emoji=voltar,
                        custom_id=f"ContMembros_VoltarSelecionarCanal:{user_id}",
                        style=disnake.ButtonStyle.secondary,
                    ),
                ),
            )
        ]

class AcoesAutoCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener("on_button_click")
    async def AcoesAutoButtonListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        if cid.startswith("AcoesAutoMsgBtn:"):
            await _handle_auto_mensagem_button(inter)
            return

        with audit_context(inter=inter, source="panel.acoes_auto", extra={"custom_id": cid}):
            scope = _acoes_scope(cid)
            if scope:
                ok, reason = avaliar_permissao(inter.user.id, scope)
                if not ok:
                    return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403
    
            if cid == "GerenciarAcoesAutomaticas":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelInicial(inter)
                await _v2_edit_original(inter, components)
    
            elif cid == "AcessarRepostagemAcoesAuto":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelRepostagem(inter)
                await _v2_edit_original(inter, components)
    
            elif cid == "AcessarLimpezaAcoesAuto":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelLimpeza(inter)
                await _v2_edit_original(inter, components)
    
            elif cid == "AcessarMensagensAcoesAuto":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelMensagens(inter)
                await _v2_edit_original(inter, components)
    
            elif cid == "AcessarReacoesAcoesAuto":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelReacoes(inter)
                await _v2_edit_original(inter, components)
    
            elif cid == "AcessarContMembrosAcoesAuto":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelContMembros(inter)
                await _v2_edit_original(inter, components)
    
            elif cid == "AcessarFechamentoAcoesAuto":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelFechamentoCanais(inter)
                await _v2_edit_original(inter, components)
    
            elif cid.startswith("AtivarDesativarSistemaAcoesAuto_"):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                sistema = cid.replace("AtivarDesativarSistemaAcoesAuto_", "")
    
                db = ObterDatabase()
                if sistema == "fechamento_canais":
                    _ensure_fechamento(db)
                db[sistema]["sistema"] = not db[sistema]["sistema"]
    
                _save_db(db)
                
                if sistema == "repostagem":
                    components = Panels.ObterPainelRepostagem(inter)
                    await _v2_edit_original(inter, components)
                elif sistema == "limpeza":
                    components = Panels.ObterPainelLimpeza(inter)
                    await _v2_edit_original(inter, components)
                elif sistema == "mensagens":
                    components = Panels.ObterPainelMensagens(inter)
                    await _v2_edit_original(inter, components)
                elif sistema == "reacoes":
                    components = Panels.ObterPainelReacoes(inter)
                    await _v2_edit_original(inter, components)
                elif sistema == "cont_membros":
                    components = Panels.ObterPainelContMembros(inter)
                    await _v2_edit_original(inter, components)
                    if db.get("cont_membros", {}).get("sistema"):
                        try:
                            asyncio.create_task(_cont_membros_update_guild(self.bot, inter.guild, db.get("cont_membros", {})))
                        except Exception:
                            pass
                elif sistema == "fechamento_canais":
                    components = Panels.ObterPainelFechamentoCanais(inter)
                    await _v2_edit_original(inter, components)
    
    
            elif cid == "ConfigurarSistemaLimpeza":
                await inter.response.send_modal(Modals.AlterarLimpezaModal())
            elif cid == "ConfigurarSistemaMensagens":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelMensagensTipo(inter)
                await _v2_edit_original(inter, components)
            elif cid == "ConfigurarSistemaReacoes":
                await inter.response.send_modal(Modals.AlterarReacaoModal())
            elif cid == "ContMembros_ToggleSistema":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                db = ObterDatabase()
                cont_membros = _ensure_cont_membros(db)
                cont_membros["sistema"] = not bool(cont_membros.get("sistema"))
                _save_db(db)
                components = Panels.ObterPainelContMembros(inter)
                await _v2_edit_original(inter, components)
                if cont_membros.get("sistema"):
                    try:
                        asyncio.create_task(_cont_membros_update_guild(self.bot, inter.guild, cont_membros))
                    except Exception:
                        pass
            elif cid == "ContMembros_Adicionar":
                await inter.response.send_modal(Modals.AdicionarContadorModal())
            elif cid == "ContMembros_Remover":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelContMembrosRemover(inter)
                await _v2_edit_original(inter, components)
            elif cid == "ContMembros_AtualizarAgora":
                await _v2_edit_response(inter, _loading_components(inter, "Atualizando contadores..."))
                db = ObterDatabase()
                cont_membros = _ensure_cont_membros(db)
                if cont_membros.get("sistema"):
                    try:
                        asyncio.create_task(_cont_membros_update_guild(self.bot, inter.guild, cont_membros))
                    except Exception:
                        pass
                components = Panels.ObterPainelContMembros(inter)
                await _v2_edit_original(inter, components)
            elif cid == "ContMembros_TrocarEstilo":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                db = ObterDatabase()
                cont_membros = _ensure_cont_membros(db)
                estilo_atual = cont_membros.get("estilo", 0)
                try:
                    estilo_atual = int(estilo_atual)
                except Exception:
                    estilo_atual = 0
                cont_membros["estilo"] = (estilo_atual + 1) % 4
                _save_db(db)
                components = Panels.ObterPainelContMembros(inter)
                await _v2_edit_original(inter, components)
                if cont_membros.get("sistema"):
                    try:
                        asyncio.create_task(_cont_membros_update_guild(self.bot, inter.guild, cont_membros))
                    except Exception:
                        pass
            elif cid == "ContMembros_VoltarGerenciar":
                _PENDING_CONT_MEMBERS.pop(str(inter.user.id), None)
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelContMembros(inter)
                await _v2_edit_original(inter, components)
            elif cid.startswith("ContMembros_VoltarSelecionarCanal:"):
                user_id = cid.split(":", 1)[1]
                pending = _PENDING_CONT_MEMBERS.get(user_id)
                prefixo = pending.get("prefixo") if isinstance(pending, dict) else None
                if not prefixo:
                    _PENDING_CONT_MEMBERS.pop(user_id, None)
                    await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                    components = Panels.ObterPainelContMembros(inter)
                    await _v2_edit_original(inter, components)
                else:
                    await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                    components = Panels.ObterPainelContMembrosSelecionarCanal(inter, prefixo, user_id)
                    await _v2_edit_original(inter, components)
            elif cid == "ConfigurarSistemaFechamento":
                await inter.response.send_modal(Modals.AlterarFechamentoModal())
            elif cid == "ConfigurarSistemaFechamentoMensagens":
                await inter.response.send_modal(Modals.AlterarFechamentoMensagensModal())
            elif cid == "MensagensBasico":
                await inter.response.send_modal(Modals.AlterarMensagensModal())
            elif cid == "MensagensConteudo":
                await inter.response.send_modal(Modals.AlterarMensagensConteudoModal())
            elif cid == "MensagensEmbed":
                await inter.response.send_modal(Modals.AlterarMensagensEmbedModal())
            elif cid == "MensagensContainer":
                await inter.response.send_modal(Modals.AlterarMensagensContainerModal())
            elif cid == "MensagensBotao":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelMensagensBotao(inter)
                await _v2_edit_original(inter, components)
            elif cid == "MensagensBotaoLabel":
                await inter.response.send_modal(Modals.AlterarMensagensBotaoLabelModal())
            elif cid == "MensagensBotaoResposta":
                await inter.response.send_modal(Modals.AlterarMensagensBotaoRespostaModal())
            elif cid.startswith("MensagensBotaoModo_"):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                mode = cid.replace("MensagensBotaoModo_", "").strip()
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                mensagens.setdefault("button", {})
                mensagens["button"]["mode"] = _normalize_button_mode(mode)
                _save_db(db)
                components = Panels.ObterPainelMensagensBotao(inter)
                await _v2_edit_original(inter, components)
            elif cid.startswith("MensagensBotaoStyle_"):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                style = cid.replace("MensagensBotaoStyle_", "").strip()
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                mensagens.setdefault("button", {})
                mensagens["button"]["style"] = _normalize_button_style(style)
                _save_db(db)
                components = Panels.ObterPainelMensagensBotao(inter)
                await _v2_edit_original(inter, components)
            elif cid == "MensagensPorCanal":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelMensagensPorCanal(inter)
                await _v2_edit_original(inter, components)
            elif cid == "MensagensPorCanalSimples":
                await inter.response.send_modal(Modals.AlterarMensagensPorCanalSimplesModal())
            elif cid == "MensagensPorCanalEmbed":
                await inter.response.send_modal(Modals.AlterarMensagensPorCanalEmbedModal())
            elif cid == "MensagensPorCanalContainer":
                await inter.response.send_modal(Modals.AlterarMensagensPorCanalContainerModal())
            elif cid == "MensagensPorCanalBotao":
                await inter.response.send_modal(Modals.AlterarMensagensPorCanalBotaoModal())
            elif cid == "MensagensPorCanalResposta":
                await inter.response.send_modal(Modals.AlterarMensagensPorCanalRespostaModal())
            elif cid == "MensagensPorCanalRemover":
                await inter.response.send_modal(Modals.AlterarMensagensPorCanalRemoverModal())
            elif cid == "MensagensPorCanalLimpar":
                await inter.response.send_modal(Modals.AlterarMensagensPorCanalLimparModal())
            elif cid == "MensagensConfigVoltar":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelMensagensConfig(inter)
                await _v2_edit_original(inter, components)
            elif cid == "MensagensEscolherTipo":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelMensagensTipo(inter)
                await _v2_edit_original(inter, components)
            elif cid.startswith("MensagensTipo_"):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                tipo = cid.replace("MensagensTipo_", "").strip()
                db = ObterDatabase()
                mensagens = _ensure_mensagens(db)
                if tipo not in ("simple", "embed", "container"):
                    tipo = "simple"
                mensagens["tipo"] = tipo or "simple"
                _save_db(db)
                components = Panels.ObterPainelMensagensConfig(inter)
                await _v2_edit_original(inter, components)
            elif cid.startswith("AlternarNotifFechamento_"):
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                tipo = cid.replace("AlternarNotifFechamento_", "")
                db = ObterDatabase()
                fechamento = _ensure_fechamento(db)
                notificar = fechamento.get("notificar", {})
                if tipo in notificar:
                    notificar[tipo] = not notificar.get(tipo, True)
                fechamento["notificar"] = notificar
                _save_db(db)
                components = Panels.ObterPainelFechamentoCanais(inter)
                await _v2_edit_original(inter, components)
    
    @commands.Cog.listener("on_dropdown")
    async def AcoesAutoDropdownListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        with audit_context(inter=inter, source="panel.acoes_auto", extra={"custom_id": cid}):
            scope = _acoes_scope(cid)
            if scope:
                ok, reason = avaliar_permissao(inter.user.id, scope)
                if not ok:
                    return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403

            if cid == "ContMembros_SelectContador":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                db = ObterDatabase()
                cont_membros = _ensure_cont_membros(db)
                contadores = cont_membros.get("contadores", [])
                try:
                    idx = int(inter.values[0])
                except Exception:
                    idx = -1
                if isinstance(contadores, list) and 0 <= idx < len(contadores):
                    contadores.pop(idx)
                    cont_membros["contadores"] = contadores
                    _save_db(db)
                components = Panels.ObterPainelContMembros(inter)
                await _v2_edit_original(inter, components)
                return
    
            if cid.startswith("ContMembros_SelecionarCanal:"):
                user_id = cid.split(":", 1)[1]
                if user_id != str(inter.user.id):
                    return await inter.response.send_message(f"{negativo} Selecao invalida.", ephemeral=True)  # noqa: F403
                pending = _PENDING_CONT_MEMBERS.get(user_id)
                if not isinstance(pending, dict):
                    await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                    components = Panels.ObterPainelContMembros(inter)
                    await _v2_edit_original(inter, components)
                    return
                if pending.get("guild_id") and inter.guild and int(pending["guild_id"]) != int(inter.guild.id):
                    _PENDING_CONT_MEMBERS.pop(user_id, None)
                    await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                    components = Panels.ObterPainelContMembros(inter)
                    await _v2_edit_original(inter, components)
                    return
    
                canal_id = inter.values[0]
                canal = inter.guild.get_channel(int(canal_id)) if inter.guild else None
                if not isinstance(canal, disnake.VoiceChannel):
                    return await inter.response.send_message(
                        f"{negativo} Selecione um canal de voz.",  # noqa: F403
                        ephemeral=True,
                    )
                pending["canal_id"] = int(canal_id)
                prefixo = pending.get("prefixo") or "Contador"
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelContMembrosSelecionarCargo(inter, str(prefixo), str(canal_id), user_id)
                await _v2_edit_original(inter, components)
                return
    
            if cid.startswith("ContMembros_SelecionarCargo:"):
                user_id = cid.split(":", 1)[1]
                if user_id != str(inter.user.id):
                    return await inter.response.send_message(f"{negativo} Selecao invalida.", ephemeral=True)  # noqa: F403
                pending = _PENDING_CONT_MEMBERS.get(user_id)
                if not isinstance(pending, dict):
                    await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                    components = Panels.ObterPainelContMembros(inter)
                    await _v2_edit_original(inter, components)
                    return
                canal_id = pending.get("canal_id")
                prefixo = pending.get("prefixo")
                if not canal_id or not prefixo:
                    _PENDING_CONT_MEMBERS.pop(user_id, None)
                    await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                    components = Panels.ObterPainelContMembros(inter)
                    await _v2_edit_original(inter, components)
                    return
    
                try:
                    cargo_id = int(inter.values[0])
                except Exception:
                    return await inter.response.send_message(f"{negativo} Cargo invalido.", ephemeral=True)  # noqa: F403
    
                canal = inter.guild.get_channel(int(canal_id)) if inter.guild else None
                cargo = inter.guild.get_role(int(cargo_id)) if inter.guild else None
                if not canal or not isinstance(canal, disnake.VoiceChannel) or not cargo:
                    return await inter.response.send_message(
                        f"{negativo} Nao foi possivel validar canal/cargo.",  # noqa: F403
                        ephemeral=True,
                    )
    
                db = ObterDatabase()
                cont_membros = _ensure_cont_membros(db)
                contadores = cont_membros.get("contadores", [])
                if not isinstance(contadores, list):
                    contadores = []
                novo_contadores: List[dict] = []
                for entry in contadores:
                    if not isinstance(entry, dict):
                        continue
                    entry_gid = entry.get("guild_id")
                    entry_canal = entry.get("canal_id")
                    if inter.guild and entry_gid is not None:
                        try:
                            if int(entry_gid) != int(inter.guild.id):
                                novo_contadores.append(entry)
                                continue
                        except Exception:
                            continue
                    if entry_canal is not None:
                        try:
                            if int(entry_canal) == int(canal_id):
                                continue
                        except Exception:
                            pass
                    novo_contadores.append(entry)
    
                novo_contadores.append(
                    {
                        "guild_id": inter.guild.id if inter.guild else None,
                        "canal_id": int(canal_id),
                        "cargo_id": int(cargo_id),
                        "prefixo": str(prefixo),
                    }
                )
                cont_membros["contadores"] = novo_contadores
    
                _save_db(db)
    
                _PENDING_CONT_MEMBERS.pop(user_id, None)
    
                if cont_membros.get("sistema"):
                    try:
                        asyncio.create_task(_cont_membros_update_guild(self.bot, inter.guild, cont_membros))
                    except Exception:
                        pass
    
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = Panels.ObterPainelContMembros(inter)
                await _v2_edit_original(inter, components)
                return
    
def setup(bot: commands.Bot):
    bot.add_cog(AcoesAutoCommand(bot))
