import disnake
from disnake import *
from disnake.ext import commands

import os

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


def _build_bot():
    bot_cls = getattr(commands, "InteractionBot", commands.Bot)
    kwargs = {"intents": disnake.Intents.all()}
    if bot_cls is commands.Bot:
        kwargs["command_prefix"] = commands.when_mentioned
    return bot_cls(**kwargs)


async def _sync_global_commands(bot: commands.Bot) -> bool:
    sync_methods = ("sync_commands", "sync_all_commands", "_sync_application_commands")
    for name in sync_methods:
        method = getattr(bot, name, None)
        if not callable(method):
            continue
        try:
            await method()
            print(f"[slash] Comandos globais sincronizados ({name}).")
            return True
        except TypeError as exc:
            print(f"[slash] Sync global nao suportado via {name}: {exc}")
            continue
        except Exception as exc:
            print(f"[slash] Falha ao sincronizar comandos globais ({name}): {exc}")
            return False
    print("[slash] Sync global nao suportado nesta versao do disnake.")
    return False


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
        if not getattr(bot, "_slash_sync_done", False):
            bot._slash_sync_done = True
            await _sync_global_commands(bot)


def _load_extensions(bot):
    bot.load_extension("Commands.Admin.Auditoria")
    bot.load_extension("Commands.Admin.Perms")
    bot.load_extension("Commands.Admin.Painel")

    bot.load_extension("Commands.Admin.Plugins.BoasVindas")
    bot.load_extension("Commands.Admin.Plugins.Ticket")
    bot.load_extension("Commands.Admin.Plugins.TicketExtras")
    bot.load_extension("Commands.Admin.Plugins.TicketCompras")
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
    bot.load_extension("Events.TicketAI")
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
    bot = _build_bot()
    _register_events(bot)
    _load_extensions(bot)
    try:
        bot.run(token)
    except KeyboardInterrupt:
        raise SystemExit(0)
