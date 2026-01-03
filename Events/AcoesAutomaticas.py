import disnake
from disnake.ext import commands
from disnake import *
import asyncio
import json
from datetime import datetime, timedelta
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
                            components = [disnake.ui.Button(label="Mensagem do sistema", disabled=True)]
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

async def executar_acoes(bot):
    await asyncio.gather(
        acao_repostagem(bot),
        acao_limpeza(bot),
        acao_mensagens(bot)
    )
