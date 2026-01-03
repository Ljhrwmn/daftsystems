import disnake
from disnake import ui
import re
import requests
from disnake import *
from disnake.ext import commands
from datetime import *
from Functions.CarregarEmojis import *
from Functions.VerificarPerms import *
import asyncio
from typing import Any, Dict, List, Optional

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


def _success_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{positivo} **{text}**", inter_or_guild),  # noqa: F403
        )
    ]


def _error_components(inter_or_guild: Any, text: str) -> List[ui.UIComponent]:
    return [
        ui.Container(
            _section_with_thumb(f"{negativo} **{text}**", inter_or_guild),  # noqa: F403
        )
    ]


async def _v2_edit_response(inter: Any, components: List[ui.UIComponent]) -> None:
    await inter.response.edit_message(embeds=[], components=components)


async def _v2_edit_original(inter: Any, components: List[ui.UIComponent]) -> None:
    await inter.edit_original_message(embeds=[], components=components)

def ObterDatabase():
    with open("Database/Auth/oauth.json") as f:
        return json.load(f)

def ObterPainelPrincipal(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    db = ObterDatabase()
    url_base = str(db.get("url") or "").strip()
    auth = str(db.get("authorization") or "").strip()
    verificada = False
    members: Any = "-"

    if url_base and auth:
        if not url_base.endswith("/"):
            url_base = url_base + "/"
        try:
            response = requests.get(url=f"{url_base}verifyKey", headers={"authorization": auth}, timeout=6)
            verificada = response.status_code == 200
        except Exception:
            verificada = False

        try:
            response = requests.get(url=f"{url_base}members", headers={"authorization": auth}, timeout=6)
            if response.status_code == 200:
                members = response.json().get("message", "-")
            else:
                members = "-"
        except Exception:
            members = "-"

    display_url = url_base.rstrip("/")
    status_text = f"{positivo} `Configurado`" if verificada else f"{negativo} `Nao configurado`"
    url_text = f"{positivo} `{display_url}`" if display_url else f"{negativo} `Nao configurado`"

    try:
        with open("Database/Server/cargos.json") as f:
            cargos = json.load(f)
    except Exception:
        cargos = {}

    cargo_id = cargos.get("verificado") if isinstance(cargos, dict) else None
    cargo_text = f"<@&{cargo_id}>" if cargo_id else f"{negativo} `Nao configurado`"

    if isinstance(members, list):
        members = len(members)
    members_text = f"`{members}`"

    config_ok = bool(db.get("clientSecret") and display_url and auth and cargo_id)
    config_text = f"{positivo} `Completo`" if config_ok else f"{negativo} `Incompleto`"

    header = "**Meu eCloud Drive**\n-# Gerencie OAuth2 e sincronizacao de membros."
    details = (
        f"{cloud} **OAuth2:** {status_text}\n"  # noqa: F403
        f"{users} **Membros OAuth2:** {members_text}\n"  # noqa: F403
        f"{cargo} **Cargo verificado:** {cargo_text}\n"  # noqa: F403
        f"{rotas} **URL configurada:** {url_text}\n"  # noqa: F403
        f"{config2} **Dados basicos:** {config_text}"  # noqa: F403
    )
    notes = (
        "-# Voce precisa de um DaftShore Auth Website para o OAuth2 funcionar.\n"
        "-# Use o tutorial para concluir a configuracao do painel."
    )

    return [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(details),
            ui.Separator(),
            ui.TextDisplay(notes),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.primary, label="Personalizar mensagem", custom_id="CustomizarMensagemOAuth2", emoji=mensagem),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.primary, label="Configurar OAuth2", custom_id="ConfigurarOAuth2", emoji=editar),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.danger, label="Recuperar membros", custom_id="RecuperarMembrosOAuth2", emoji=reload),  # noqa: F403
            ),
            ui.ActionRow(
                ui.Button(style=disnake.ButtonStyle.primary, label="Enviar mensagem", custom_id="EnviarMensagemOAuth2", emoji=arrow),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.secondary, label="Configurar permissoes", custom_id="ConfigurarSistemaOAuth2", emoji=config3),  # noqa: F403
            ),
            ui.ActionRow(
                ui.Button(label="Tutorial", emoji=attach, url="https://www.youtube.com/watch?v=7nWN0BWWucQ"),  # noqa: F403
                ui.Button(label="Repositorio", emoji=diretorio, url="https://github.com/gozeinasuacara/api"),  # noqa: F403
                ui.Button(label="Voltar", emoji=voltar, custom_id="PainelInicial", style=disnake.ButtonStyle.secondary),  # noqa: F403
            ),
        )
    ]


def ObterPainelEnviarMensagem(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    select = ui.ChannelSelect(
        placeholder="Selecione o canal desejado",
        custom_id="EnviarDropdownMensagemOAuth2",
        channel_types=[disnake.ChannelType.text],
        min_values=1,
        max_values=1,
    )

    header = "**Enviar mensagem OAuth2**\n-# Selecione o canal onde a mensagem sera enviada."
    return [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.ActionRow(select),
            ui.ActionRow(
                ui.Button(label="Voltar", emoji=voltar, custom_id="GerenciarPainelECloud", style=disnake.ButtonStyle.secondary),  # noqa: F403
            ),
        )
    ]

def ObterMensagemOAuth(inter: disnake.MessageInteraction):
    db = ObterDatabase()
    with open("Database/Server/cargos.json", "r", encoding="utf-8") as f:
        cargos = json.load(f)

    if not db.get("clientSecret") and not db.get("url") and not db.get("authorization") and not cargos.get("verificado"):
        return False

    content = db.get("mensagem", {}).get("content")
    if content == "":
        content = None

    embed_config = db.get("mensagem", {}).get("embed", {})

    title = embed_config.get("title") or None
    if not title:
        title = None

    description = embed_config.get("desc") if embed_config.get("desc") != "" else None

    color_str = embed_config.get("color")
    if color_str and color_str != "":
        try:
            if color_str.startswith("0x"):
                color_value = int(color_str, 16)
            elif color_str.startswith("#"):
                color_value = int(color_str[1:], 16)
            else:
                color_value = int(color_str)
        except Exception:
            color_value = 0x00FFFF
    else:
        color_value = 0x00FFFF

    if title and description and color_value:
        embed = disnake.Embed(
            title=title,
            description=description,
            color=color_value,
            timestamp=datetime.now()
        )

        iconURL = embed_config.get("iconURL")
        if iconURL == "":
            iconURL = None
        if iconURL:
            embed.set_thumbnail(url=iconURL)

        bannerURL = embed_config.get("bannerURL")
        if bannerURL == "":
            bannerURL = None
        if bannerURL:
            embed.set_image(url=bannerURL)
    else: embed = None
    return content, embed

def puxar_membros(id):
    db = ObterDatabase()
    response = requests.post(
        url=f"{db['url']}/pullmembers/1",
        headers={"Authorization": db['authorization']},
        json={"guildID": id}
    )

class Personalizar():
    class PersonalizarEmbed(disnake.ui.Modal):
        def __init__(self):
            with open("Database/Auth/oauth.json") as f:
                oauth = json.load(f)
                name = oauth["mensagem"]["embed"]["title"]
                desc = oauth["mensagem"]["embed"]["desc"]
                color = oauth["mensagem"]["embed"]["color"]
                iconURL = oauth["mensagem"]["embed"]["iconURL"]
                bannerURL = oauth["mensagem"]["embed"]["bannerURL"]

            components = [
                disnake.ui.TextInput(
                    label="Título da Embed",
                    custom_id="title",
                    value=name,
                    style=TextInputStyle.short,
                    required=False
                ),
                disnake.ui.TextInput(
                    label="Descrição da Embed",
                    custom_id="desc",
                    required=False,
                    style=TextInputStyle.long,
                    value=desc
                ),
                disnake.ui.TextInput(
                    label="Cor da Embed (HEX COM #)",
                    custom_id="color",
                    required=False,
                    max_length=7,
                    style=TextInputStyle.short,
                    value=color
                ),
                disnake.ui.TextInput(
                    label="URL da Imagem",
                    custom_id="image",
                    required=False,
                    style=TextInputStyle.short,
                    value=iconURL
                ),
                disnake.ui.TextInput(
                    label="URL do Banner",
                    custom_id="banner",
                    required=False,
                    style=TextInputStyle.short,
                    value=bannerURL
                ),
            ]
            super().__init__(title="Personalizar OAuth2", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            db = ObterDatabase()
            hex = inter.text_values["color"] or None
            title = inter.text_values["title"] or None
            desc = inter.text_values["desc"] or None
            image = inter.text_values["image"] or None
            banner = inter.text_values["banner"] or None

            def verificar_hex(cor: str) -> str | None:
                if not re.fullmatch(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$", cor):
                    return None
                return "#" + cor[1:].upper()

            if hex:
                hex_formatado = verificar_hex(hex)
                if not hex_formatado:
                    await inter.response.send_message(
                        f"{negativo} O código hexadecimal fornecido é inválido. Use um formato como `#RRGGBB` ou `#RGB`.",
                        ephemeral=True
                    )
                    return
                hex = hex_formatado
            
            db["mensagem"]["embed"]["title"] = title
            db["mensagem"]["embed"]["color"] = hex
            db["mensagem"]["embed"]["desc"] = desc
            db["mensagem"]["embed"]["image"] = image
            db["mensagem"]["embed"]["banner"] = banner

            with open("Database/Auth/oauth.json", "w") as f:
                json.dump(db, f, indent=4)

            await _v2_edit_response(inter, _success_components(inter, "Informacoes alteradas com sucesso!"))
    
    class PersonalizarMensagem(disnake.ui.Modal):
        def __init__(self):
            components = [
                disnake.ui.TextInput(
                    label="Conteúdo da mensagem",
                    custom_id="name",
                    style=TextInputStyle.long,
                    required=False
                ),
            ]
            super().__init__(title="Personalizar OAuth2", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            db = ObterDatabase()
            db["mensagem"]["content"] = inter.text_values["name"]

            with open("Database/Auth/oauth.json", "w") as f:
                json.dump(db, f, indent=4)
            
            await _v2_edit_response(inter, _success_components(inter, "Informacoes alteradas com sucesso!"))

    def ObterComponentsPersonalizar(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        header = "**Personalizar OAuth2**\n-# Ajuste o conteudo e o embed da mensagem."
        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(
                        style=disnake.ButtonStyle.primary,
                        label="Personalizar mensagem",
                        custom_id="PersonalizarOAuth2_Mensagem",
                        emoji=mensagem,  # noqa: F403
                    ),
                    ui.Button(
                        style=disnake.ButtonStyle.primary,
                        label="Personalizar embed",
                        custom_id="PersonalizarOAuth2_Embed",
                        emoji=embedE,  # noqa: F403
                    ),
                ),
            )
        ]

class Configurar():
    def VerificarWebsite(url: str, authorization: str):
        try:
            headers = {
                "authorization": authorization
            }

            response1 = requests.get(url=url, headers=headers)
            if not response1.status_code == 200 and not response1.json()["message"] == "DaftShoreAPI_Website":
                return False
            
            response2 = requests.get(url=f"{url}/verifyKey", headers=headers)
            if not response2.status_code == 200:
                return False
            
            return True
        except: return False

    def RegistrarCallback(url: str, token: str):
            
            headers = { "Authorization": f"Bot {token}" }
            response = requests.get("https://discord.com/api/v10/users/@me", headers=headers)
            if response.status_code != 200: return False
            data = response.json()
            bot_id = data["id"]

            response2 = requests.get(f"https://discord.com/api/v9/applications/{bot_id}", headers=headers)
            if response2.status_code != 200: 
                return False

            redirect_urls = response2.json()["redirect_uris"] # ["url1", "url2", ...]
            redirect_urls.append(f"{url}auth/callback") # https://seuurl.squareweb.app/auth/callback

            response3 = requests.patch(f"https://discord.com/api/v9/applications/{bot_id}", headers=headers, json={
                "redirect_uris": redirect_urls,
                "flags": 19439872,
                "rpc_origins": []
            })
            if response3.status_code != 200: return False

            return True

    class PuxarMembrosModal(disnake.ui.Modal):
        def __init__(self):
            components = [
                disnake.ui.TextInput(
                    label="ID do Servidor",
                    custom_id="id",
                    style=TextInputStyle.short,
                ),
            ]
            super().__init__(title="Personalizar OAuth2", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            id = inter.text_values["id"]
            add_url = f"https://discord.com/api/oauth2/authorize?client_id={inter.bot.id}&permissions=8&scope=bot"
            add_components = [
                ui.Container(
                    _section_with_thumb(f"{negativo} O bot nao esta no servidor.", inter),  # noqa: F403
                    ui.Separator(),
                    ui.ActionRow(ui.Button(label="Adicionar", url=add_url)),
                )
            ]
            try:
              int(id)
            except:
                return await inter.response.send_message(components=add_components, ephemeral=True)
              
            if not inter.bot.get_guild(int(id)):
                return await inter.response.send_message(components=add_components, ephemeral=True)

            await inter.response.send_message(
                components=_loading_components(inter, "Aguarde um momento..."),
                ephemeral=True,
            )
            db = ObterDatabase()
            with open("Database/Server/cargos.json") as f:
                cargos = json.load(f)
            if db["clientSecret"] == "" or db["url"] == "" or db["authorization"] == "" or cargos["verificado"] == "":
                return await _v2_edit_original(
                    inter,
                    _error_components(inter, "Voce precisa configurar seu eAuth primeiro."),
                )
            
            await _v2_edit_original(
                inter,
                _loading_components(inter, "Puxando membros. Isso pode levar algum tempo."),
            )

            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, puxar_membros, id)

            await _v2_edit_original(inter, _success_components(inter, "Membros puxados com sucesso!"))

    class ConfigurarAuthModal(disnake.ui.Modal):
        def __init__(self):
            db = ObterDatabase()
            components = [
                disnake.ui.TextInput(
                    label="Client Secret",
                    custom_id="secret",
                    value=f"{db["clientSecret"]}",
                    style=TextInputStyle.short,
                ),
                disnake.ui.TextInput(
                    label="URL da API",
                    placeholder="https://",
                    value=f"{db["url"]}",
                    custom_id="url",
                    style=TextInputStyle.short,
                ),
                disnake.ui.TextInput(
                    label="Autorização",
                    value=f"{db["authorization"]}",
                    custom_id="authorization",
                    style=TextInputStyle.paragraph,
                ),
            ]
            super().__init__(title="Configurar OAuth2", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            secret = inter.text_values["secret"]
            url = inter.text_values["url"]
            if not url.endswith("/"): url = url+"/"
            authorization = inter.text_values["authorization"]
            
            status = Configurar.VerificarWebsite(url, authorization)

            if not status:
                components = ObterPainelPrincipal(inter)
                await _v2_edit_original(inter, components)
                return await inter.followup.send(f"{negativo} Os dados informados estão errados", ephemeral=True)

            with open("Database/Server/cargos.json") as f:
                cargos = json.load(f)

            if not cargos["verificado"]:
                components = ObterPainelPrincipal(inter)
                await _v2_edit_original(inter, components)
                return await inter.followup.send(f"{negativo} Você precisa configurar o cargo de verificado primeiro.", ephemeral=True)

            with open("config.json") as f:
                config = json.load(f)

            headers = { "authorization": authorization }
            payload = {
                "clientid": f"{inter.bot.user.id}",
                "secret": secret,
                "url": url,
                "guild_id": f"{inter.guild.id}",
                "role": cargos["verificado"],
                "token": config["token"]
            }
            response = requests.post(url=f"{url}/config", headers=headers, json=payload)
            if not response.status_code == 200:
                components = ObterPainelPrincipal(inter)
                await _v2_edit_original(inter, components)
                return await inter.followup.send(f"{negativo} Não foi possível salvar as informações na API", ephemeral=True)

            Configurar.RegistrarCallback(url, config["token"]) # não funcionando!!!

            db = ObterDatabase()
            db["clientSecret"] = secret
            db["url"] = url
            db["authorization"] = authorization

            with open("Database/Auth/oauth.json", "w") as f:
                json.dump(db, f, indent=4)
            
            components = ObterPainelPrincipal(inter)
            await _v2_edit_original(inter, components)

class ECloudCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener("on_button_click")
    async def ECloudButtonListener(self, inter: disnake.MessageInteraction):
        if inter.component.custom_id == "GerenciarPainelECloud":
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            components = ObterPainelPrincipal(inter)
            await _v2_edit_original(inter, components)

        elif inter.component.custom_id == "CustomizarMensagemOAuth2":
            await inter.response.send_message(components=Personalizar.ObterComponentsPersonalizar(inter), ephemeral=True)

        elif inter.component.custom_id == "ConfigurarOAuth2":
            await inter.response.send_modal(Configurar.ConfigurarAuthModal())
        
        elif inter.component.custom_id == "PersonalizarOAuth2_Mensagem":
            await inter.response.send_modal(Personalizar.PersonalizarMensagem())
        
        elif inter.component.custom_id == "PersonalizarOAuth2_Embed":
            await inter.response.send_modal(Personalizar.PersonalizarEmbed())

        elif inter.component.custom_id == "VerificarOAuth2":
            await inter.response.send_message(components=_loading_components(inter, "Carregando informacoes..."), ephemeral=True)
            db = ObterDatabase()
            url_base = str(db.get("url") or "").strip()
            if url_base and not url_base.endswith("/"):
                url_base = url_base + "/"
            try:
                response = requests.get(url=f"{url_base}login", timeout=6)
                auth_url = response.json().get("authUrl") if response.status_code == 200 else None
                if not auth_url:
                    return await _v2_edit_original(inter, _error_components(inter, "O site nao esta configurado corretamente."))
                components = [
                    ui.Container(
                        _section_with_thumb("**Verificacao OAuth2**\n-# Clique no botao para concluir a verificacao.", inter),
                        ui.Separator(),
                        ui.ActionRow(ui.Button(label="Verificar", url=auth_url)),
                    )
                ]
                await _v2_edit_original(inter, components)
            except Exception:
                return await _v2_edit_original(inter, _error_components(inter, "O site nao esta configurado corretamente."))

        elif inter.component.custom_id == "EnviarMensagemOAuth2":
            components = ObterPainelEnviarMensagem(inter)
            await inter.response.send_message(components=components, ephemeral=True)

        elif inter.component.custom_id == "RecuperarMembrosOAuth2":
            await inter.response.send_modal(Configurar.PuxarMembrosModal())


    @commands.Cog.listener("on_dropdown")
    async def ECloudDropdownListener(self, inter: disnake.MessageInteraction):
        if inter.component.custom_id == "EnviarDropdownMensagemOAuth2":
            await _v2_edit_response(inter, _loading_components(inter, "Aguarde um momento..."))
            db = ObterDatabase()
            try:
                with open("Database/Server/cargos.json") as f:
                    cargos = json.load(f)
            except Exception:
                cargos = {}
            if db.get("clientSecret") == "" or db.get("url") == "" or db.get("authorization") == "" or not cargos.get("verificado"):
                return await _v2_edit_original(inter, _error_components(inter, "Voce precisa configurar seu eAuth primeiro."))

            try:
                channel = inter.guild.get_channel(int(inter.values[0])) if inter.guild else None
                if not channel:
                    return await _v2_edit_original(inter, _error_components(inter, "Canal invalido."))
                resultado = ObterMensagemOAuth(inter)
                if not resultado:
                    return await _v2_edit_original(inter, _error_components(inter, "Configuracoes invalidas para gerar a mensagem OAuth."))

                content, embed = resultado
                components = [
                    ui.ActionRow(
                        ui.Button(
                            label="Verificar",
                            emoji="<:check:1362202428174368938>",
                            custom_id="VerificarOAuth2",
                            style=disnake.ButtonStyle.primary,
                        )
                    )
                ]

                msg = await channel.send(content=content, embed=embed, components=components)
                await _v2_edit_original(inter, _success_components(inter, f"Mensagem enviada: {msg.jump_url}"))
            except Exception as e:
                return await _v2_edit_original(inter, _error_components(inter, f"Erro ao enviar: {e}"))

def setup(bot: commands.Bot):
    bot.add_cog(ECloudCommand(bot))
