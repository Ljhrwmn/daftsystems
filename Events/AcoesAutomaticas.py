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
        return json.load(f)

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
            mensagens = db.get("mensagens", {})
            if not isinstance(mensagens, dict):
                mensagens = {}
                db["mensagens"] = mensagens
            if mensagens.get("sistema", False):
                canais = _normalize_ids(mensagens.get("canal", []))
                content = mensagens.get("content", "")
                if not isinstance(content, str):
                    content = str(content)
                delay = _parse_delay_minutes(mensagens.get("delay", 0))

                lastMSG = _normalize_ids(mensagens.get("lastMSG", []))
                if lastMSG and canais:
                    for message_id in lastMSG:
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

                if content and canais:
                    botao_label = mensagens.get("botao_label") or "Mensagem do sistema"
                    new_message_ids = []
                    for canal in canais:
                        try:
                            channel = bot.get_channel(int(canal))
                        except (TypeError, ValueError):
                            continue
                        if not channel:
                            print(f"Canal invalido para mensagens automaticas: {canal}")
                            continue
                        try:
                            components = [disnake.ui.Button(label=botao_label, disabled=True)]
                            newmsg = await channel.send(content=content, components=components)
                            new_message_ids.append(str(newmsg.id))
                        except Exception as e:
                            print(f"Erro ao enviar mensagem no canal {canal}: {e}")

                    mensagens["lastMSG"] = new_message_ids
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
        acao_fechamento_canais(bot),
    )
