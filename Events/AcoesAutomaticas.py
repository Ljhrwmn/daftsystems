import disnake
from disnake.ext import commands
from disnake import *
import asyncio
import json
from datetime import datetime, timedelta, timezone
try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None
from Functions.Config.Repostagem.Vendas import *

# O auto-react ficou em Events/OnMessage, 
# para aproveitar o Cog feito especialmente para esse tipo de sistema
# De resto, todas as ações automáticas ficam aqui

def ObterDatabase():
    with open("Database/Server/acoesauto.json", "r") as f:
        db = json.load(f)
    if not isinstance(db, dict):
        db = {}
    _ensure_fechamento(db)
    _ensure_mensagens(db)
    _ensure_cont_membros(db)
    return db

def _parse_delay_minutes(value):
    if isinstance(value, str):
        value = value.strip().replace(",", ".")
    try:
        minutes = float(value)
    except (TypeError, ValueError):
        return 0
    if minutes <= 0:
        return 0
    return minutes

def _normalize_ids(value):
    if not value:
        return []
    if isinstance(value, list):
        items = value
    else:
        items = [value]
    normalized = []
    for item in items:
        if item is None:
            continue
        if isinstance(item, str) and not item.strip():
            continue
        normalized.append(item)
    return normalized


def _parse_time(value):
    if not value:
        return None
    if isinstance(value, str):
        value = value.strip()
    if not value:
        return None
    parts = str(value).split(":")
    if len(parts) != 2:
        return None
    try:
        hour = int(parts[0])
        minute = int(parts[1])
    except (TypeError, ValueError):
        return None
    if hour < 0 or hour > 23 or minute < 0 or minute > 59:
        return None
    return f"{hour:02d}:{minute:02d}"


def _ensure_fechamento(db):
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


def _ensure_mensagens(db):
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


def _ensure_cont_membros(db):
    cont_membros = db.get("cont_membros")
    if not isinstance(cont_membros, dict):
        cont_membros = {}
    cont_membros.setdefault("sistema", False)
    cont_membros.setdefault("contadores", [])
    cont_membros.setdefault("estilo", 0)
    db["cont_membros"] = cont_membros
    return cont_membros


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


def _parse_color(value):
    if value is None:
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip().lower()
    if not text:
        return None
    if text.startswith("#"):
        text = text[1:]
    if text.startswith("0x"):
        text = text[2:]
    try:
        return int(text, 16)
    except ValueError:
        return None


def _merge_dicts(base, override):
    if not isinstance(base, dict):
        base = {}
    if not isinstance(override, dict):
        return base
    merged = dict(base)
    merged.update(override)
    return merged


def _resolve_mensagem_cfg(mensagens, channel_id):
    cfg = {
        "tipo": mensagens.get("tipo", "simple"),
        "content": mensagens.get("content", ""),
        "embed": mensagens.get("embed", {}),
        "container": mensagens.get("container", {}),
        "button": mensagens.get("button", {}),
    }
    overrides = mensagens.get("por_canal", {})
    channel_override = overrides.get(str(channel_id)) if isinstance(overrides, dict) else None
    if isinstance(channel_override, dict):
        if "tipo" in channel_override:
            cfg["tipo"] = channel_override.get("tipo", cfg["tipo"])
        if "content" in channel_override:
            cfg["content"] = channel_override.get("content", cfg["content"])
        if "embed" in channel_override:
            cfg["embed"] = _merge_dicts(cfg["embed"], channel_override.get("embed"))
        if "container" in channel_override:
            cfg["container"] = _merge_dicts(cfg["container"], channel_override.get("container"))
        if "button" in channel_override:
            cfg["button"] = _merge_dicts(cfg["button"], channel_override.get("button"))
    elif isinstance(channel_override, str):
        cfg["content"] = channel_override
    return cfg


def _parse_button_style(value):
    style = str(value or "").strip().lower()
    if style == "primary":
        return disnake.ButtonStyle.primary
    if style == "success":
        return disnake.ButtonStyle.success
    if style == "danger":
        return disnake.ButtonStyle.danger
    return disnake.ButtonStyle.secondary


def _build_embed(embed_cfg, channel, now_dt, content_fallback):
    if not isinstance(embed_cfg, dict):
        embed_cfg = {}
    title = _render_template(embed_cfg.get("title", ""), channel, now_dt, "mensagens").strip()
    description_raw = embed_cfg.get("description", "") or content_fallback
    description = _render_template(description_raw, channel, now_dt, "mensagens").strip()
    color = _parse_color(embed_cfg.get("color"))
    if not title and not description:
        return None
    embed = disnake.Embed(title=title or None, description=description or None, color=color)
    thumb = str(embed_cfg.get("thumbnail", "") or "").strip()
    image = str(embed_cfg.get("image", "") or "").strip()
    footer = str(embed_cfg.get("footer", "") or "").strip()
    if thumb:
        embed.set_thumbnail(url=thumb)
    if image:
        embed.set_image(url=image)
    if footer:
        embed.set_footer(text=footer)
    return embed


def _build_container(container_cfg, channel, now_dt, content_fallback):
    if not isinstance(container_cfg, dict):
        container_cfg = {}
    header = _render_template(container_cfg.get("header", ""), channel, now_dt, "mensagens").strip()
    body_raw = container_cfg.get("body", "") or content_fallback
    body = _render_template(body_raw, channel, now_dt, "mensagens").strip()
    footer = _render_template(container_cfg.get("footer", ""), channel, now_dt, "mensagens").strip()
    parts = []
    if header:
        parts.append(disnake.ui.TextDisplay(header))
    if header and body:
        parts.append(disnake.ui.Separator())
    if body:
        parts.append(disnake.ui.TextDisplay(body))
    if footer:
        parts.append(disnake.ui.Separator())
        parts.append(disnake.ui.TextDisplay(footer))
    if not parts:
        return None
    return disnake.ui.Container(*parts)


def _build_button_row(button_cfg, channel_id, fallback_label):
    if not isinstance(button_cfg, dict):
        button_cfg = {}
    mode = str(button_cfg.get("mode") or "disabled").strip().lower()
    label = str(button_cfg.get("label") or fallback_label or "Mensagem do sistema").strip()
    if mode == "none" or not label:
        return None
    if mode == "disabled":
        button = disnake.ui.Button(label=label, disabled=True)
        return disnake.ui.ActionRow(button)
    if mode == "interactive":
        style = _parse_button_style(button_cfg.get("style"))
        custom_id = f"AcoesAutoMsgBtn:{channel_id}"
        button = disnake.ui.Button(label=label, style=style, custom_id=custom_id)
        return disnake.ui.ActionRow(button)
    return None


def _render_template(text, channel, now_dt, action_label):
    if not text:
        return ""
    guild = channel.guild
    return (
        str(text)
        .replace("{canal}", channel.mention)
        .replace("{hora}", now_dt.strftime("%H:%M"))
        .replace("{data}", now_dt.strftime("%d/%m/%Y"))
        .replace("{servidor}", guild.name if guild else "-")
        .replace("{acao}", action_label)
    )


def _now_brasilia() -> datetime:
    if ZoneInfo:
        try:
            return datetime.now(ZoneInfo("America/Sao_Paulo"))
        except Exception:
            pass
    return datetime.now(timezone(timedelta(hours=-3)))

async def acao_repostagem(bot):
    while True:
        try:
            db = ObterDatabase()
            repostagem = db.get("repostagem", {})
            if repostagem.get("sistema", False):
                await RepostagemTodasMensagensVendas(bot)
            await asyncio.sleep(5 * 60 * 60)
        except Exception as e:
            print(f"Erro em acao_repostagem: {e}")
            await asyncio.sleep(10)

async def acao_limpeza(bot: commands.Bot):
    while True:
        try:
            db = ObterDatabase()
            limpeza = db.get("limpeza", {})
            if limpeza.get("sistema", False):
                canais = _normalize_ids(limpeza.get("canal", []))
                delay = _parse_delay_minutes(limpeza.get("delay", 0))
                if not canais or delay <= 0:
                    await asyncio.sleep(10)
                    continue
                for canal in canais:
                    try:
                        channel = bot.get_channel(int(canal))
                    except (TypeError, ValueError):
                        continue
                    if not channel:
                        continue
                    try:
                        await channel.purge(limit=None)
                    except Exception as e:
                        print(f"Erro ao limpar canal {canal}: {e}")
                await asyncio.sleep(delay * 60)
            else:
                await asyncio.sleep(10)
        except Exception as e:
            print(f"Erro em acao_limpeza: {e}")
            await asyncio.sleep(10)

async def acao_mensagens(bot: commands.Bot):
    while True:
        try:
            db = ObterDatabase()
            mensagens = _ensure_mensagens(db)
            if mensagens.get("sistema", False):
                canais = _normalize_ids(mensagens.get("canal", []))
                delay = _parse_delay_minutes(mensagens.get("delay", 0))
                now = _now_brasilia()

                lastMSG = mensagens.get("lastMSG", {})
                if canais and lastMSG:
                    if isinstance(lastMSG, dict):
                        for channel_id, message_id in lastMSG.items():
                            try:
                                channel = bot.get_channel(int(channel_id))
                            except (TypeError, ValueError):
                                continue
                            if not channel:
                                continue
                            try:
                                msg = await channel.fetch_message(int(message_id))
                                await msg.delete()
                            except disnake.NotFound:
                                continue
                            except Exception as e:
                                print(f"Erro ao tentar apagar as mensagens anteriores: {e}")
                    elif isinstance(lastMSG, list):
                        for message_id in _normalize_ids(lastMSG):
                            for canal in canais:
                                try:
                                    channel = bot.get_channel(int(canal))
                                except (TypeError, ValueError):
                                    continue
                                if not channel:
                                    continue
                                try:
                                    msg = await channel.fetch_message(int(message_id))
                                    await msg.delete()
                                    break
                                except disnake.NotFound:
                                    continue
                                except Exception as e:
                                    print(f"Erro ao tentar apagar as mensagens anteriores: {e}")
                                    break

                if canais:
                    new_message_map = {}
                    for canal in canais:
                        try:
                            channel = bot.get_channel(int(canal))
                        except (TypeError, ValueError):
                            continue
                        if not channel:
                            print(f"Canal invalido para mensagens automaticas: {canal}")
                            continue

                        cfg = _resolve_mensagem_cfg(mensagens, channel.id)
                        tipo = str(cfg.get("tipo") or "simple").strip().lower()
                        content_raw = cfg.get("content", "")
                        if not isinstance(content_raw, str):
                            content_raw = str(content_raw)
                        content = _render_template(content_raw, channel, now, "mensagens")

                        embed = None
                        components = []

                        if tipo == "embed":
                            embed = _build_embed(cfg.get("embed", {}), channel, now, content)
                        elif tipo == "container":
                            container = _build_container(cfg.get("container", {}), channel, now, content)
                            if container:
                                components.append(container)

                        button_row = _build_button_row(cfg.get("button", {}), channel.id, mensagens.get("botao_label"))
                        if button_row:
                            components.append(button_row)

                        send_kwargs = {}
                        if embed:
                            send_kwargs["embed"] = embed
                            if not embed.description and content:
                                send_kwargs["content"] = content
                        elif tipo != "container":
                            if content:
                                send_kwargs["content"] = content
                        else:
                            if not components and content:
                                send_kwargs["content"] = content

                        if components:
                            send_kwargs["components"] = components

                        if not send_kwargs:
                            continue

                        try:
                            newmsg = await channel.send(**send_kwargs)
                            new_message_map[str(channel.id)] = str(newmsg.id)
                        except Exception as e:
                            print(f"Erro ao enviar mensagem no canal {canal}: {e}")

                    mensagens["lastMSG"] = new_message_map
                    with open("Database/Server/acoesauto.json", "w") as f:
                        json.dump(db, f, indent=4)

                if delay > 0:
                    await asyncio.sleep(delay * 60)
                else:
                    await asyncio.sleep(300)
            else:
                await asyncio.sleep(10)
        except Exception as e:
            print(f"Erro em acao_mensagens: {e}")
            await asyncio.sleep(10)


async def acao_cont_membros(bot: commands.Bot):
    while True:
        try:
            db = ObterDatabase()
            cont_membros = _ensure_cont_membros(db)
            if not cont_membros.get("sistema", False):
                await asyncio.sleep(10)
                continue

            contadores = cont_membros.get("contadores", [])
            if not isinstance(contadores, list) or not contadores:
                await asyncio.sleep(30)
                continue

            estilo = cont_membros.get("estilo", 0)
            for contador in contadores:
                try:
                    if not isinstance(contador, dict):
                        continue
                    canal_id = contador.get("canal_id")
                    cargo_id = contador.get("cargo_id")
                    if canal_id is None or cargo_id is None:
                        continue
                    canal = bot.get_channel(int(canal_id))
                    if not canal or not isinstance(canal, disnake.VoiceChannel):
                        continue
                    guild = canal.guild
                    if not guild:
                        continue
                    entry_gid = contador.get("guild_id")
                    if entry_gid is not None:
                        try:
                            if int(entry_gid) != int(guild.id):
                                continue
                        except Exception:
                            continue
                    cargo = guild.get_role(int(cargo_id))
                    if not cargo:
                        continue
                    membros_com_cargo = len(cargo.members)
                    prefixo = str(contador.get("prefixo") or "Contador")
                    novo_nome = _cont_membros_format_name(prefixo, membros_com_cargo, estilo)
                    if canal.name != novo_nome:
                        await canal.edit(name=novo_nome, reason="Atualizacao automatica de contador de membros")
                        await asyncio.sleep(1)
                except Exception as e:
                    print(f"Erro ao atualizar contador de membros: {e}")

            await asyncio.sleep(300)
        except Exception as e:
            print(f"Erro em acao_cont_membros: {e}")
            await asyncio.sleep(10)

async def _send_notice(channel, content, botao_label):
    if not content:
        return
    try:
        button = disnake.ui.Button(label=botao_label or "Mensagem do sistema", disabled=True)
        await channel.send(content=content, components=[button])
    except Exception as e:
        print(f"Erro ao enviar aviso no canal {channel.id}: {e}")


async def _close_channel(channel, estado_perms):
    guild = channel.guild
    if not guild:
        return
    default_role = guild.default_role
    try:
        overwrite = channel.overwrites_for(default_role)
        estado_perms["send_messages"] = overwrite.send_messages
        estado_perms["view_channel"] = overwrite.view_channel
        await channel.set_permissions(default_role, send_messages=False)
    except Exception as e:
        print(f"Erro ao fechar canal {channel.id}: {e}")


async def _open_channel(channel, estado_perms):
    guild = channel.guild
    if not guild:
        return
    default_role = guild.default_role
    try:
        send_messages = estado_perms.get("send_messages")
        view_channel = estado_perms.get("view_channel")
        if send_messages is None and view_channel is None:
            await channel.set_permissions(default_role, overwrite=None)
        else:
            overwrite = disnake.PermissionOverwrite(send_messages=send_messages, view_channel=view_channel)
            await channel.set_permissions(default_role, overwrite=overwrite)
    except Exception as e:
        print(f"Erro ao reabrir canal {channel.id}: {e}")


async def _nuke_channel(channel):
    guild = channel.guild
    if not guild:
        return None
    try:
        new_channel = await guild.create_text_channel(
            name=channel.name,
            category=channel.category,
            overwrites=channel.overwrites,
            position=channel.position,
            topic=channel.topic,
            slowmode_delay=channel.slowmode_delay,
            nsfw=channel.nsfw,
            reason="Limpeza automatica (nuke)",
        )
        await channel.delete(reason="Limpeza automatica (nuke)")
        return new_channel
    except Exception as e:
        print(f"Erro ao nukar canal {channel.id}: {e}")
        return None


async def acao_fechamento_canais(bot: commands.Bot):
    while True:
        try:
            db = ObterDatabase()
            fechamento = _ensure_fechamento(db)
            if not fechamento.get("sistema", False):
                await asyncio.sleep(10)
                continue

            canais = _normalize_ids(fechamento.get("canais", []))
            hora_fechar = _parse_time(fechamento.get("horario_fechar"))
            hora_abrir = _parse_time(fechamento.get("horario_abrir"))
            acao = (fechamento.get("acao") or "fechar").strip().lower()
            botao_label = fechamento.get("botao_label") or "Mensagem do sistema"

            mensagens_cfg = fechamento.get("mensagens", {})
            notificar = fechamento.get("notificar", {})
            estado = fechamento.get("estado", {})
            ultimo = estado.setdefault("ultimo", {})
            perms = estado.setdefault("perms", {})
            fechados = estado.setdefault("fechados", [])

            now = _now_brasilia()
            now_time = now.strftime("%H:%M")
            today = now.strftime("%Y-%m-%d")

            updated = False
            for idx, raw_id in enumerate(canais):
                try:
                    channel_id = str(int(raw_id))
                except (TypeError, ValueError):
                    continue
                channel = bot.get_channel(int(channel_id))
                if not channel:
                    continue

                channel_state = ultimo.setdefault(channel_id, {})
                channel_perms = perms.setdefault(channel_id, {})

                if hora_fechar and now_time == hora_fechar and channel_state.get("fechar") != today:
                    action_label = "limpar" if acao in ("limpar", "nuke", "limpar_fechar") else "fechar"
                    if action_label == "limpar":
                        new_channel = await _nuke_channel(channel)
                        if new_channel:
                            channel = new_channel
                            new_id = str(new_channel.id)
                            canais[idx] = new_id
                            ultimo[new_id] = channel_state
                            perms[new_id] = channel_perms
                            if new_id != channel_id:
                                ultimo.pop(channel_id, None)
                                perms.pop(channel_id, None)
                                if channel_id in fechados:
                                    fechados = [cid for cid in fechados if cid != channel_id]
                                    fechados.append(new_id)
                                channel_id = new_id
                                updated = True

                    await _close_channel(channel, channel_perms)
                    if channel_id not in fechados:
                        fechados.append(channel_id)

                    if action_label == "limpar" and notificar.get("limpar", True):
                        content = _render_template(mensagens_cfg.get("limpar", ""), channel, now, "limpar")
                        await _send_notice(channel, content, botao_label)
                    elif action_label == "fechar" and notificar.get("fechar", True):
                        content = _render_template(mensagens_cfg.get("fechar", ""), channel, now, "fechar")
                        await _send_notice(channel, content, botao_label)

                    channel_state["fechar"] = today
                    updated = True

                if hora_abrir and channel_id in fechados and now_time == hora_abrir and channel_state.get("abrir") != today:
                    await _open_channel(channel, channel_perms)
                    if notificar.get("abrir", True):
                        content = _render_template(mensagens_cfg.get("abrir", ""), channel, now, "abrir")
                        await _send_notice(channel, content, botao_label)
                    channel_state["abrir"] = today
                    if channel_id in fechados:
                        fechados = [cid for cid in fechados if cid != channel_id]
                    updated = True

            if updated:
                fechamento["canais"] = canais
                fechamento["estado"]["fechados"] = fechados
                db["fechamento_canais"] = fechamento
                with open("Database/Server/acoesauto.json", "w") as f:
                    json.dump(db, f, indent=4)

            await asyncio.sleep(30)
        except Exception as e:
            print(f"Erro em acao_fechamento_canais: {e}")
            await asyncio.sleep(10)

async def executar_acoes(bot):
    await asyncio.gather(
        acao_repostagem(bot),
        acao_limpeza(bot),
        acao_mensagens(bot),
        acao_cont_membros(bot),
        acao_fechamento_canais(bot),
    )
