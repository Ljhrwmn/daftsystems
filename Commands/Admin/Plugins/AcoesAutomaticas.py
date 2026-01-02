import disnake
import json
from disnake.ext import commands
from disnake import *
from disnake import ui
from typing import Any, List, Optional
from Functions.CarregarEmojis import *
from datetime import datetime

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


def _format_emoji(emoji: str) -> str:
    emoji = (emoji or "").strip()
    return f"{negativo} `Nao definido`" if not emoji else emoji  # noqa: F403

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
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            canais = inter.text_values["idscanais"]
            delay = inter.text_values["delay"]

            try:
                delay = int(delay)
            except:
                components = Panels.ObterPainelMensagens(inter)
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

            with open("Database/Server/acoesauto.json", "w") as f:
                json.dump(db, f, indent=4)

            components = Panels.ObterPainelLimpeza(inter)
            await _v2_edit_original(inter, components)

    class AlterarMensagensModal(disnake.ui.Modal):
        def __init__(self):
            db = ObterDatabase()
            mensagens = db["mensagens"]

            components = [
                disnake.ui.TextInput(
                    label="IDs dos canais para mensagens (linha)",
                    placeholder="Deixe em branco para desativar, serve para todos os campos.",
                    custom_id="idscanais",
                    style=TextInputStyle.long,
                    required=False,
                    value="\n".join(mensagens["canal"]) if mensagens["canal"] else ""
                ),
                disnake.ui.TextInput(
                    label="Delay das mensagens",
                    placeholder="Calculado em minutos",
                    custom_id="delay",
                    style=TextInputStyle.short,
                    required=False,
                    value=str(mensagens["delay"]) if mensagens["delay"] else ""
                ),
                disnake.ui.TextInput(
                    label="Conteúdo da mensagem",
                    placeholder="Conteúdo da mensagem automática",
                    custom_id="content",
                    style=TextInputStyle.long,
                    required=False,
                    value=mensagens["content"]
                ),
            ]
            super().__init__(title="Configurar Mensagens Automáticas", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            canais = inter.text_values["idscanais"]
            delay = inter.text_values["delay"]
            content = inter.text_values["content"]

            try:
                delay = int(delay) if delay else None
            except ValueError:
                components = Panels.ObterPainelMensagens(inter)
                await _v2_edit_original(inter, components)
                await inter.followup.send(f"{negativo} Não foi possível transformar o delay em minutos.", ephemeral=True, delete_after=3)
                return

            canais = canais.split("\n") if canais else []

            db = ObterDatabase()
            db["mensagens"]["canal"] = canais
            db["mensagens"]["delay"] = delay
            db["mensagens"]["content"] = content

            with open("Database/Server/acoesauto.json", "w") as f:
                json.dump(db, f, indent=4)

            components = Panels.ObterPainelMensagens(inter)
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

            with open("Database/Server/acoesauto.json", "w") as f:
                json.dump(db, f, indent=4)

            components = Panels.ObterPainelReacoes(inter)
            await _v2_edit_original(inter, components)

# para facilitar o processo
def ObterDatabase():
    with open("Database/Server/acoesauto.json") as f:
        db = json.load(f)
    return db

class Panels():
    @staticmethod
    def ObterPainelInicial(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = ObterDatabase()
        repostagem = db.get("repostagem", {})
        limpeza = db.get("limpeza", {})
        mensagens = db.get("mensagens", {})
        reacoes = db.get("reacoes", {})

        enabled = 0
        for entry in (repostagem, limpeza, mensagens, reacoes):
            if isinstance(entry, dict) and entry.get("sistema"):
                enabled += 1

        header = "**Acoes Automaticas**\n-# Configure automacoes do servidor e monitore os modulos ativos."
        summary = (
            f"{config2} **Sistemas ativos:** `{enabled}/4`\n"  # noqa: F403
            f"{reload} **Repostagem:** {_status_text(bool(repostagem.get('sistema', False)))}\n"  # noqa: F403
            f"{apagar} **Limpeza:** {_status_text(bool(limpeza.get('sistema', False)))}\n"  # noqa: F403
            f"{mensagem} **Mensagens:** {_status_text(bool(mensagens.get('sistema', False)))}\n"  # noqa: F403
            f"{cloud} **Reacoes:** {_status_text(bool(reacoes.get('sistema', False)))}"  # noqa: F403
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(summary),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(style=disnake.ButtonStyle.primary, label="Repostagem", emoji=reload, custom_id="AcessarRepostagemAcoesAuto"),
                    ui.Button(style=disnake.ButtonStyle.primary, label="Limpeza", emoji=apagar, custom_id="AcessarLimpezaAcoesAuto"),
                    ui.Button(style=disnake.ButtonStyle.primary, label="Mensagens", emoji=mensagem, custom_id="AcessarMensagensAcoesAuto"),
                    ui.Button(style=disnake.ButtonStyle.primary, label="Reacoes", emoji=cloud, custom_id="AcessarReacoesAcoesAuto"),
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
            f"{reload} **Sistema:** {status}\n"  # noqa: F403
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
                    ui.Button(label=button_label, style=button_style, emoji=reload, custom_id="AtivarDesativarSistemaAcoesAuto_repostagem"),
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
            f"{reload} **Sistema:** {status}\n"  # noqa: F403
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
                    ui.Button(label=button_label, style=button_style, emoji=reload, custom_id="AtivarDesativarSistemaAcoesAuto_limpeza"),
                    ui.Button(label="Configurar", style=disnake.ButtonStyle.primary, emoji=editar, custom_id="ConfigurarSistemaLimpeza"),
                    ui.Button(label="Voltar", emoji=voltar, custom_id="GerenciarAcoesAutomaticas", style=disnake.ButtonStyle.secondary),
                ),
            )
        ]

    @staticmethod
    def ObterPainelMensagens(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = ObterDatabase()
        mensagens = db.get("mensagens", {})
        sistema = bool(mensagens.get("sistema")) if isinstance(mensagens, dict) else False
        canais = mensagens.get("canal", []) if isinstance(mensagens, dict) else []
        delay = mensagens.get("delay") if isinstance(mensagens, dict) else None
        content = mensagens.get("content", "") if isinstance(mensagens, dict) else ""

        status = _status_text(sistema)
        delay_text = _format_delay(delay)
        canais_text = _format_channels(inter, canais)
        content_text = _format_content(content)

        button_label = "Desabilitar" if sistema else "Habilitar"
        button_style = disnake.ButtonStyle.danger if sistema else disnake.ButtonStyle.success

        header = "**Mensagens**\n-# Acoes Automaticas"
        desc = "Envio automatico de mensagens nos canais configurados."
        details = (
            f"{reload} **Sistema:** {status}\n"  # noqa: F403
            f"{clock} **Delay:** {delay_text}\n"  # noqa: F403
            f"{canal} **Canais:**\n{canais_text}\n"  # noqa: F403
            f"{mensagem} **Conteudo:**\n{content_text}"  # noqa: F403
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
                    ui.Button(label=button_label, style=button_style, emoji=reload, custom_id="AtivarDesativarSistemaAcoesAuto_mensagens"),
                    ui.Button(label="Configurar", style=disnake.ButtonStyle.primary, emoji=editar, custom_id="ConfigurarSistemaMensagens"),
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
            f"{reload} **Sistema:** {status}\n"  # noqa: F403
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
                    ui.Button(label=button_label, style=button_style, emoji=reload, custom_id="AtivarDesativarSistemaAcoesAuto_reacoes"),
                    ui.Button(label="Configurar", style=disnake.ButtonStyle.primary, emoji=editar, custom_id="ConfigurarSistemaReacoes"),
                    ui.Button(label="Voltar", emoji=voltar, custom_id="GerenciarAcoesAutomaticas", style=disnake.ButtonStyle.secondary),
                ),
            )
        ]

class AcoesAutoCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener("on_button_click")
    async def AcoesAutoButtonListener(self, inter: disnake.MessageInteraction):
        if inter.component.custom_id == "GerenciarAcoesAutomaticas":
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            components = Panels.ObterPainelInicial(inter)
            await _v2_edit_original(inter, components)

        elif inter.component.custom_id == "AcessarRepostagemAcoesAuto":
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            components = Panels.ObterPainelRepostagem(inter)
            await _v2_edit_original(inter, components)

        elif inter.component.custom_id == "AcessarLimpezaAcoesAuto":
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            components = Panels.ObterPainelLimpeza(inter)
            await _v2_edit_original(inter, components)

        elif inter.component.custom_id == "AcessarMensagensAcoesAuto":
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            components = Panels.ObterPainelMensagens(inter)
            await _v2_edit_original(inter, components)

        elif inter.component.custom_id == "AcessarReacoesAcoesAuto":
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            components = Panels.ObterPainelReacoes(inter)
            await _v2_edit_original(inter, components)

        elif inter.component.custom_id.startswith("AtivarDesativarSistemaAcoesAuto_"):
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            sistema = inter.component.custom_id.replace("AtivarDesativarSistemaAcoesAuto_", "")

            db = ObterDatabase()
            db[sistema]["sistema"] = not db[sistema]["sistema"]

            with open("Database/Server/acoesauto.json", "w") as newf:
                newdb = json.dump(db, newf, indent=4)
            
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


        elif inter.component.custom_id == "ConfigurarSistemaLimpeza": await inter.response.send_modal(Modals.AlterarLimpezaModal())
        elif inter.component.custom_id == "ConfigurarSistemaMensagens": await inter.response.send_modal(Modals.AlterarMensagensModal())
        elif inter.component.custom_id == "ConfigurarSistemaReacoes": await inter.response.send_modal(Modals.AlterarReacaoModal())

def setup(bot: commands.Bot):
    bot.add_cog(AcoesAutoCommand(bot))