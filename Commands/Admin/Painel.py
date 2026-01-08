import disnake
from disnake import ui
from disnake.ext import commands
from datetime import datetime, timedelta
try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None
from typing import List

from Functions.CarregarEmojis import *  # noqa: F403
from Functions.VerificarPerms import *  # noqa: F403

_PANEL_IMAGE_URL = "https://cdn.discordapp.com/attachments/1456387615820484709/1456604654392709120/prompt_create_2k_202601020806.jpg?ex=6958f84c&is=6957a6cc&hm=1d436d821119c0e4892b4ff32a4a21ba67b0e01ef21c2a8798775bbcb477b2f8"

_PANEL_MODULE_SCOPES = [
    "vendas.panel",
    "ticket.panel",
    "ecloud.panel",
    "boasvindas.panel",
    "acoes_auto.panel",
    "personalizacao.panel",
    "rendimentos.panel",
    "definicoes.panel",
    "giveaways.panel",
    "protecao.panel",
]


def _has_panel_module_access(inter: disnake.MessageInteraction) -> bool:
    for scope in _PANEL_MODULE_SCOPES:
        ok, _ = avaliar_permissao(inter.user.id, scope)
        if ok:
            return True
    return False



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


def _safe_emoji(value):
    if not value:
        return None
    if isinstance(value, (disnake.Emoji, disnake.PartialEmoji)):
        if isinstance(value, disnake.PartialEmoji) and value.id is None:
            name = value.name or ""
            if not name or name.isascii():
                return None
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = disnake.PartialEmoji.from_str(text)
    except Exception:
        return None
    if parsed.id is None:
        name = parsed.name or ""
        if not name or name.isascii():
            return None
    return parsed


def _loading_components(inter_or_guild: object, text: str) -> List[ui.UIComponent]:
    return [ui.TextDisplay(f"{carregarAnimado} **{text}**")]  # noqa: F403


def _module_blocked(inter: disnake.MessageInteraction, scope: str) -> bool:
    ok, _ = avaliar_permissao(inter.user.id, scope)
    return not ok


def _now_sao_paulo() -> datetime:
    if ZoneInfo:
        try:
            return datetime.now(ZoneInfo("America/Sao_Paulo"))
        except Exception:
            pass
    return datetime.utcnow() - timedelta(hours=3)


def _greeting_label() -> str:
    now = _now_sao_paulo()
    hour = now.hour
    if 5 <= hour < 12:
        return "bom dia"
    if 12 <= hour < 18:
        return "boa tarde"
    return "boa noite"


def ObterPainelInicial(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    vendas_blocked = _module_blocked(inter, "vendas.panel")
    ticket_blocked = _module_blocked(inter, "ticket.panel")
    ecloud_blocked = _module_blocked(inter, "ecloud.panel")
    boasvindas_blocked = _module_blocked(inter, "boasvindas.panel")
    acoes_blocked = _module_blocked(inter, "acoes_auto.panel")
    personalizacao_blocked = _module_blocked(inter, "personalizacao.panel")
    rendimentos_blocked = _module_blocked(inter, "rendimentos.panel")
    definicoes_blocked = _module_blocked(inter, "definicoes.panel")
    giveaways_blocked = _module_blocked(inter, "giveaways.panel")
    protecao_blocked = _module_blocked(inter, "protecao.panel")
    user_name = inter.user.display_name if inter.user else "Usuario"
    header = (
        f"{cloud} **Olá {user_name}, {_greeting_label()}!**\n"  # noqa: F403
        "-# Aqui você pode configurar e personalizar as funcionalidades do seu bot."
    )

    return [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Gerenciar Loja",
                    emoji=_safe_emoji(carrinho),  # noqa: F403
                    custom_id="GerenciarPainelVendas",
                    disabled=vendas_blocked,
                ),
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Gerenciar Ticket",
                    emoji=_safe_emoji(ticket),  # noqa: F403
                    custom_id="GerenciarPainelTicket",
                    disabled=ticket_blocked,
                ),
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="daftCloud",
                    emoji=_safe_emoji(cloud),  # noqa: F403
                    custom_id="GerenciarPainelECloud",
                    disabled=ecloud_blocked,
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.success,
                    label="Ver Rendimento",
                    emoji=_safe_emoji(carteira),  # noqa: F403
                    custom_id="GerenciarPainelRendimento",
                    disabled=rendimentos_blocked,
                ),
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Personalização",
                    emoji=_safe_emoji(wand),  # noqa: F403
                    custom_id="GerenciarPainelPersonalizar",
                    disabled=personalizacao_blocked,
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Automações",
                    emoji=_safe_emoji(reload),  # noqa: F403
                    custom_id="GerenciarAcoesAutomaticas",
                    disabled=acoes_blocked,
                ),
            ),
            ui.ActionRow(
                ui.Button(
                    style=disnake.ButtonStyle.primary,
                    label="Boas-vindas",
                    emoji=_safe_emoji(sino),  # noqa: F403
                    custom_id="GerenciarPainelBoasVindas",
                    disabled=boasvindas_blocked,
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Definições",
                    emoji=_safe_emoji(config2),  # noqa: F403
                    custom_id="GerenciarPainelConfigurar",
                    disabled=definicoes_blocked,
                ),
                ui.Button(
                    style=disnake.ButtonStyle.secondary,
                    label="Proteção",
                    emoji=_safe_emoji("<:protection:1358876611595993158>"),
                    custom_id="GerenciarProtecaoServidor",
                    disabled=protecao_blocked,
                ),
                ui.Button(
                    style=disnake.ButtonStyle.success,
                    label="Giveaways",
                    emoji=_safe_emoji("<:giveaway:1358865686813741147>"),
                    custom_id="GerenciarPainelGiveaways",
                    disabled=giveaways_blocked,
                ),
            ),
        ),
    ]

class ConfigurarCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.slash_command()
    async def panel(self, inter: disnake.ApplicationCommandInteraction):
        """
        Use to manage my features
        """

        if not _has_panel_module_access(inter):
            await inter.response.send_message(
                f"{negativo} Faltam permissoes para executar essa acao",  # noqa: F403
                ephemeral=True,
                delete_after=3,
            )
            return

        await inter.response.defer(ephemeral=True)
        await inter.followup.send(components=ObterPainelInicial(inter), ephemeral=True)

    @commands.Cog.listener("on_button_click")
    async def PainelListener(self, inter: disnake.MessageInteraction):
        if inter.component.custom_id == "PainelInicial":
            if not _has_panel_module_access(inter):
                await inter.response.send_message(
                    f"{negativo} Faltam permissoes para executar essa acao",  # noqa: F403
                    ephemeral=True,
                    delete_after=3,
                )
                return
            await inter.response.edit_message(
                components=_loading_components(inter, "Carregando painel..."),
            )
            await inter.edit_original_message(components=ObterPainelInicial(inter))


def setup(bot: commands.Bot):
    bot.add_cog(ConfigurarCommand(bot))
