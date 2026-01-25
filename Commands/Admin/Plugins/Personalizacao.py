import disnake
from disnake import ui
from disnake.ext import commands
from datetime import *
import json
import requests
import base64
from typing import Any, Dict, List, Optional

from Functions.CarregarEmojis import *
from Functions.VerificarPerms import *
from Events.OnBotStart import *
from Functions.Auditoria import audit_write_json, audit_context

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


def _read_config() -> Dict[str, Any]:
    try:
        with open("config.json", "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _status_label(status_type: str) -> str:
    mapping = {
        "online": "Online",
        "idle": "Ausente",
        "dnd": "Nao perturbar",
        "streaming": "Transmitindo",
    }
    return mapping.get(str(status_type or "").lower(), "Online")

def _personalizacao_scope(cid: str) -> Optional[str]:
    if not cid:
        return None
    if cid == "GerenciarPainelPersonalizar":
        return "personalizacao.panel"
    if cid == "AlterarInfoBot":
        return "personalizacao.info"
    if cid in {"AlterarStatusBot", "AlterarNomeStatus", "EditarStatusBotDropdown"}:
        return "personalizacao.status"
    return None

def obterPainel(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    cfg = _read_config()
    bot = getattr(inter, "bot", None) or getattr(inter, "client", None)
    bot_user = getattr(bot, "user", None)

    bot_name = bot_user.name if bot_user else "Bot"
    bot_id = str(bot_user.id) if bot_user else "Nao definido"
    status_cfg = cfg.get("status", {}) if isinstance(cfg.get("status"), dict) else {}
    status_type = _status_label(status_cfg.get("type", "online"))
    status_name = str(status_cfg.get("name") or "Nao definido")

    header = "**Personalizacao**\n-# Ajuste informacoes e status do bot."
    details = (
        f"{editar} **Nome atual:** `{bot_name}`\n"  # noqa: F403
        f"{config2} **ID:** `{bot_id}`\n"  # noqa: F403
        f"{clock} **Status:** `{status_type}` | `{status_name}`"  # noqa: F403
    )

    return [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(details),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.primary, label="Alterar informacoes do bot", emoji=editar, custom_id="AlterarInfoBot"),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.primary, label="Alterar status do bot", emoji=editar, custom_id="AlterarStatusBot"),  # noqa: F403
            ),
            ui.ActionRow(
                ui.Button(label="Voltar", emoji=voltar, custom_id="PainelInicial", style=disnake.ButtonStyle.secondary),  # noqa: F403
            ),
        )
    ]

def obter_token():
    with open("config.json") as config_file:
        config_db = json.load(config_file)
    return config_db["token"]

class EditarInformacoesBotModal(disnake.ui.Modal):
    def __init__(self):
        token = obter_token()
        url = "https://discord.com/api/v9/users/@me"
        headers = {"Authorization": f"Bot {token}"}
        response = requests.get(url, headers=headers)

        bot_nome = "Bot"
        if response.status_code == 200:
            bot_nome = response.json().get("username", "Bot")

        components = [
            disnake.ui.TextInput(
                label="Nome do Bot (Opcional)",
                placeholder="Digite o novo nome do bot",
                value=bot_nome,
                custom_id="nome_bot",
                style=disnake.TextInputStyle.short,
                required=False,
            ),
            disnake.ui.TextInput(
                label="URL do Avatar do Bot (Opcional)",
                placeholder="Digite a URL do novo avatar do bot",
                custom_id="avatar_bot",
                style=disnake.TextInputStyle.short,
                required=False,
            ),
            disnake.ui.TextInput(
                label="URL do Banner do Bot (Opcional)",
                placeholder="Digite a URL do novo banner do bot",
                custom_id="banner_bot",
                style=disnake.TextInputStyle.short,
                required=False,
            ),
        ]
        super().__init__(title="Editar Informações do Bot", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        nome_bot = inter.text_values.get("nome_bot")
        avatar_url = inter.text_values.get("avatar_bot")
        banner_url = inter.text_values.get("banner_bot")

        await inter.response.defer(ephemeral=True)

        token = obter_token()
        url = "https://discord.com/api/v9/users/@me"
        headers = {"Authorization": f"Bot {token}"}

        payload = {}
        if nome_bot:
            payload["username"] = nome_bot
        if avatar_url:
            avatar_data = requests.get(avatar_url).content
            payload["avatar"] = f"data:image/png;base64,{base64.b64encode(avatar_data).decode()}"
        if banner_url:
            banner_data = requests.get(banner_url).content
            payload["banner"] = f"data:image/png;base64,{base64.b64encode(banner_data).decode()}"

        response = requests.patch(url, headers=headers, json=payload)

        if response.status_code == 200:
            await inter.followup.send(f"{positivo} As alterações foram salvas com sucesso.", ephemeral=True)
        else:
            await inter.followup.send(
                f"`❌` Não foi possível atualizar as informações do bot: {response.status_code}\n{response.text}"
            )

class Status():
    class AlterarStatusModal(disnake.ui.Modal):
        def __init__(self, bot):
            self.bot = bot
            components = [
                disnake.ui.TextInput(
                    label="Novo Status do Bot",
                    placeholder="Digite o novo status",
                    custom_id="novo_status",
                    style=disnake.TextInputStyle.short,
                    required=True,
                )
            ]
            super().__init__(title="Alterar Status do Bot", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.personalizacao", extra={"modal": "AlterarStatus"}):
                novo_status = inter.text_values.get("novo_status")

                with open("config.json", "r") as f:
                    config = json.load(f)

                config["status"]["name"] = novo_status

                audit_write_json("config.json", config)

            type, activity = obter_status()
            await self.bot.change_presence(
                status=type,
                activity=activity
            )
            
            await inter.response.send_message(f"{positivo} As alterações foram salvas com sucesso.", ephemeral=True)

    @staticmethod
    def GerenciarStatus(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        cfg = _read_config()
        status_cfg = cfg.get("status", {}) if isinstance(cfg.get("status"), dict) else {}
        status_type = _status_label(status_cfg.get("type", "online"))
        status_name = str(status_cfg.get("name") or "Nao definido")

        header = "**Status do bot**\n-# Defina o tipo e o texto do status."
        summary = (
            f"{config2} **Tipo atual:** `{status_type}`\n"  # noqa: F403
            f"{mensagem} **Texto atual:** `{status_name}`"  # noqa: F403
        )

        select = ui.StringSelect(
            placeholder="Selecione um status para definir",
            custom_id="EditarStatusBotDropdown",
            options=[
                disnake.SelectOption(
                    label="Online",
                    emoji="<:icons_online:1358597311663702118>",
                    value="online",
                ),
                disnake.SelectOption(
                    label="Ausente",
                    emoji="<:icons_idle:1358597307179991062>",
                    value="idle",
                ),
                disnake.SelectOption(
                    label="Nao perturbar",
                    emoji="<:icons_busy:1358597308807119018>",
                    value="dnd",
                ),
                disnake.SelectOption(
                    label="Transmitindo",
                    emoji="<:icons_stream:1358597309700509729>",
                    value="streaming",
                ),
            ],
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(summary),
                ui.Separator(),
                ui.ActionRow(select),
                ui.ActionRow(
                    ui.Button(
                        style=disnake.ButtonStyle.primary,
                        label="Editar nome do status",
                        custom_id="AlterarNomeStatus",
                        emoji=editar,  # noqa: F403
                    ),
                    ui.Button(
                        label="Voltar",
                        emoji=voltar,  # noqa: F403
                        custom_id="GerenciarPainelPersonalizar",
                        style=disnake.ButtonStyle.secondary,
                    ),
                ),
            )
        ]

class PersonalizaçãoCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener("on_button_click")
    async def PersonalizaçãoButtonListener(self, inter: disnake.MessageInteraction):
        scope = _personalizacao_scope(inter.component.custom_id)
        if scope:
            ok, reason = avaliar_permissao(inter.user.id, scope)
            if not ok:
                return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403
        if inter.component.custom_id == "GerenciarPainelPersonalizar":
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            components = obterPainel(inter)
            await _v2_edit_original(inter, components)
        elif inter.component.custom_id == "AlterarInfoBot":
            await inter.response.send_modal(EditarInformacoesBotModal())
        
        elif inter.component.custom_id == "AlterarStatusBot":
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            components = Status.GerenciarStatus(inter)
            await _v2_edit_original(inter, components)
        elif inter.component.custom_id == "AlterarNomeStatus":
            await inter.response.send_modal(Status.AlterarStatusModal(self.bot))
        
    @commands.Cog.listener("on_dropdown")
    async def PersonalizaçãoDropdownListener(self, inter: disnake.MessageInteraction):
        scope = _personalizacao_scope(inter.component.custom_id)
        if scope:
            ok, reason = avaliar_permissao(inter.user.id, scope)
            if not ok:
                return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403
        if inter.component.custom_id == "EditarStatusBotDropdown":
            with audit_context(inter=inter, source="panel.personalizacao", extra={"custom_id": "EditarStatusBotDropdown"}):
                await _v2_edit_response(inter, _loading_components(inter, "Salvando..."))
                with open("config.json") as f:
                    config = json.load(f)
                config["status"]["type"] = inter.values[0]
                audit_write_json("config.json", config)
            type, activity = obter_status()
            await self.bot.change_presence(
                status=type,
                activity=activity
            )
            components = Status.GerenciarStatus(inter)
            await _v2_edit_original(inter, components)
            await inter.followup.send(f"{positivo} As alteracoes foram salvas com sucesso.", ephemeral=True, delete_after=3)

def setup(bot: commands.Bot):
    bot.add_cog(PersonalizaçãoCommand(bot))
