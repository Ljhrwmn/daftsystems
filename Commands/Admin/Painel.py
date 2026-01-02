import disnake
from disnake import ui
from disnake.ext import commands
from typing import List

from Functions.CarregarEmojis import *  # noqa: F403
from Functions.VerificarPerms import *  # noqa: F403


def _panel_accent() -> disnake.Colour:
    return disnake.Colour(0x5865F2)


def _thumb_url(inter_or_guild: object) -> str:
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


def _section_with_thumb(text: str, inter_or_guild: object) -> ui.UIComponent:
    url = _thumb_url(inter_or_guild)
    if url:
        return ui.Section(ui.TextDisplay(text), accessory=ui.Thumbnail(url))
    return ui.TextDisplay(text)


def _loading_components(inter_or_guild: object, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{carregarAnimado} **{text}**", inter_or_guild),  # noqa: F403
            accent_colour=_panel_accent(),
        )
    ]


def ObterPainelInicial(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    guild_name = inter.guild.name if inter.guild else "Servidor"

    header = (
        "**Painel Administrativo**\n"
        f"-# Bem-vindo, **{inter.user.name}**.\n"
        "-# Selecione um módulo para gerenciar as funcionalidades."
    )
    stats = (
        f"{config2} **Status:** `Online`\n"  # noqa: F403
        f"{canal} **Servidor:** `{guild_name}`"  # noqa: F403
    )

    return [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(stats),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Sua Loja",
                    emoji=casa,  # noqa: F403
                    custom_id="GerenciarPainelVendas",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Ticket",
                    emoji=ticket,  # noqa: F403
                    custom_id="GerenciarPainelTicket",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Boas Vindas",
                    emoji=sino,  # noqa: F403
                    custom_id="GerenciarPainelBoasVindas",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Ações Automáticas",
                    emoji=reload,  # noqa: F403
                    custom_id="GerenciarAcoesAutomaticas",
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Personalização",
                    emoji=wand,  # noqa: F403
                    custom_id="GerenciarPainelPersonalizar",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Meu eCloud",
                    emoji=cloud,  # noqa: F403
                    custom_id="GerenciarPainelECloud",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.success,
                    label="Rendimento",
                    emoji=carteira,  # noqa: F403
                    custom_id="GerenciarPainelRendimento",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Definições",
                    emoji=config2,  # noqa: F403
                    custom_id="GerenciarPainelConfigurar",
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Estatísticas gerais do servidor",
                    emoji=canal,  # noqa: F403
                    custom_id="GerenciarPainelEstatisticas",
                    disabled=True,
                ),
                ui.Button(
                    style=disnake.ButtonStyle.success,
                    label="Sistema de Giveaways",
                    emoji="<:giveaway:1358865686813741147>",
                    custom_id="GerenciarPainelGiveaways",
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Proteção",
                    emoji="<:protection:1358876611595993158>",
                    custom_id="GerenciarProtecaoServidor",
                    disabled=True,
                ),
            ),
            accent_colour=_panel_accent(),
        )
    ]

class ConfigurarCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.slash_command()
    async def panel(self, inter: disnake.ApplicationCommandInteraction):
        """
        Use to manage my features
        """
        
        await inter.response.defer(ephemeral=True)
        if verificar_permissao(inter.user.id):
            await inter.followup.send(components=ObterPainelInicial(inter), ephemeral=True)
        else:
            await inter.followup.send(f"{negativo} Faltam permissões para executar essa ação", ephemeral=True, delete_after=3)  # noqa: F403
    
    @commands.Cog.listener("on_button_click")
    async def PainelListener(self, inter: disnake.MessageInteraction):
        if inter.component.custom_id == "PainelInicial":
            await inter.response.edit_message(
                content="",
                embed=None,
                components=_loading_components(inter, "Carregando painel..."),
            )
            await inter.edit_original_message(content="", embed=None, components=ObterPainelInicial(inter))


def setup(bot: commands.Bot):
    bot.add_cog(ConfigurarCommand(bot))
