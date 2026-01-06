import disnake
from disnake import *
from disnake.ext import commands

import os
import asyncio
import time

from Functions.Bootstrap import ensure_initial_setup
from connect import runtime
from connect import server as connect_server

ensure_initial_setup()

from Events.OnBotStart import *
from Events.AcoesAutomaticas import executar_acoes
from Functions.AutoEmojiSync import sync_emojis


def _parse_server_id(config):
    try:
        return int(str(config.get("server", "")).strip())
    except Exception:
        return None


def _build_bot(server_id):
    return commands.Bot(
        command_prefix=commands.when_mentioned,
        intents=disnake.Intents.all(),
        test_guilds=[server_id],
    )




def _get_server_id_from_config():
    return _parse_server_id(runtime.load_config())


async def _sync_slash_commands(bot: commands.Bot, guild_id: int) -> bool:
    if not bot.get_guild(guild_id):
        print(f"[slash] Bot nao esta no servidor {guild_id}.")
        return False
    try:
        await bot.sync_commands(guild_ids=[guild_id])
        print(f"[slash] Comandos sincronizados no servidor {guild_id}.")
        return True
    except Exception as exc:
        print(f"[slash] Falha ao sincronizar comandos em {guild_id}: {exc}")
        return False


async def _watch_server_id(bot: commands.Bot) -> None:
    last_success = getattr(bot, "_slash_sync_guild_id", None)
    last_attempt_id = None
    last_attempt_at = 0.0
    while True:
        await asyncio.sleep(5)
        if bot.is_closed():
            return
        server_id = _get_server_id_from_config()
        if not server_id:
            continue
        if server_id == last_success:
            continue
        now = time.monotonic()
        if server_id == last_attempt_id and (now - last_attempt_at) < 30:
            continue
        last_attempt_id = server_id
        last_attempt_at = now
        ok = await _sync_slash_commands(bot, server_id)
        if ok:
            last_success = server_id
            bot._slash_sync_guild_id = server_id


async def _sync_and_store(bot: commands.Bot, guild_id: int) -> None:
    ok = await _sync_slash_commands(bot, guild_id)
    if ok:
        bot._slash_sync_guild_id = guild_id

def _register_events(bot):
    @bot.event
    async def on_ready():
        os.system("cls") if os.name == "nt" else os.system("clear")
        print()
        print(banner)
        print()
        print(f"    Conectado em {bot.user.name} | {bot.user.id}")
        print(f"    Servidores: {len(bot.guilds)}")
        print(f"    Latencia: {round(bot.latency * 1000)}ms")

        type, activity = obter_status()
        await bot.change_presence(status=type, activity=activity)
        alterar_descricao_bot(bot)
        await startBotlogs(bot)
        if not getattr(bot, "_emoji_sync_started", False):
            bot._emoji_sync_started = True
            bot.loop.create_task(sync_emojis(bot))
        bot.loop.create_task(executar_acoes(bot))
        runtime.mark_ready()
        if not getattr(bot, "_slash_sync_started", False):
            bot._slash_sync_started = True
            current_server_id = _get_server_id_from_config()
            if current_server_id:
                bot.loop.create_task(_sync_and_store(bot, current_server_id))
            bot.loop.create_task(_watch_server_id(bot))


def _load_extensions(bot):
    bot.load_extension("Commands.Admin.Perms")
    bot.load_extension("Commands.Admin.Painel")

    bot.load_extension("Commands.Admin.Plugins.BoasVindas")
    bot.load_extension("Commands.Admin.Plugins.Ticket")
    bot.load_extension("Commands.Admin.Plugins.Definicoes")
    bot.load_extension("Commands.Admin.Plugins.Personalizacao")
    bot.load_extension("Commands.Admin.Plugins.AcoesAutomaticas")
    bot.load_extension("Commands.Admin.Plugins.Vendas")
    bot.load_extension("Commands.Admin.Plugins.Saldo")
    bot.load_extension("Commands.Admin.Plugins.Carrinho")
    bot.load_extension("Commands.Admin.Plugins.ECloud")
    bot.load_extension("Commands.Admin.Plugins.Giveaways")
    bot.load_extension("Commands.Admin.Plugins.Protection")
    bot.load_extension("Commands.Admin.Rendimentos")

    bot.load_extension("Functions.Config.FormasPagamento.EFIBank")
    bot.load_extension("Functions.Config.FormasPagamento.MercadoPago")
    bot.load_extension("Functions.Config.FormasPagamento.SemiAuto")

    bot.load_extension("Events.OnMemberJoin")
    bot.load_extension("Events.OnRegister")
    bot.load_extension("Events.OnMessage")
    bot.load_extension("Events.Protection")

    bot.load_extension("Commands.Mod.Ban")
    bot.load_extension("Commands.Mod.Kick")
    bot.load_extension("Commands.Mod.Lock")
    bot.load_extension("Commands.Mod.Unlock")
    bot.load_extension("Commands.Mod.Nuke")
    bot.load_extension("Commands.Mod.Cls")
    bot.load_extension("Commands.Mod.ClsDM")
    bot.load_extension("Commands.Mod.BotInfo")
    bot.load_extension("Commands.Mod.Product")
    bot.load_extension("Commands.Mod.CreateEmojis")


if __name__ == "__main__":
    status = runtime.get_status()
    runtime.mark_boot(status.get("pending", False))
    if status.get("pending"):
        missing = status.get("missing", [])
        perms_ready = status.get("perms", {}).get("configured", False)
        pendencias = list(missing)
        if not perms_ready:
            pendencias.append("perms")
        pendencias_text = ", ".join(pendencias) if pendencias else "config"
        print(f"Configuracao pendente ({pendencias_text}). API connect ativa aguardando dados.")
        connect_server.serve_forever(pending_mode=True)
        raise SystemExit(0)

    config = runtime.load_config()
    token = config.get("token")
    owner = config.get("owner")
    server = _parse_server_id(config)
    if not token or not owner or not server:
        print("Configuracao incompleta. Aguardando via API connect.")
        connect_server.serve_forever(pending_mode=True)
        raise SystemExit(0)

    connect_server.start_server(pending_mode=False)
    bot = _build_bot(server)
    _register_events(bot)
    _load_extensions(bot)
    try:
        bot.run(token)
    except KeyboardInterrupt:
        raise SystemExit(0)
