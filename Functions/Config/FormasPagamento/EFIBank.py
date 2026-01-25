import disnake
from disnake import *
from disnake import ui
from disnake.ext import commands
from datetime import datetime
import requests
import base64
import os
import json
import asyncio
from typing import Any, List, Optional
from cryptography.hazmat.primitives.serialization import Encoding, PrivateFormat, NoEncryption
from cryptography.hazmat.primitives.serialization.pkcs12 import load_key_and_certificates
from Functions.CarregarEmojis import *
from Functions.Config.FormasPagamentos import *
from Functions.Auditoria import log_audit_event

def _thumb_url(inter_or_guild: Any) -> str:
    if isinstance(inter_or_guild, disnake.Guild):
        guild = inter_or_guild
        if guild.icon:
            return guild.icon.url
        return ""
    guild = getattr(inter_or_guild, "guild", None)
    if guild and getattr(guild, "icon", None):
        return guild.icon.url
    bot_ref = getattr(inter_or_guild, "bot", None) or getattr(inter_or_guild, "client", None)
    if bot_ref and getattr(bot_ref, "user", None):
        return bot_ref.user.display_avatar.url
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


def _message_components(inter_or_guild: Any, text: str, back_custom_id: Optional[str] = None) -> List[ui.UIComponent]:
    children: List[ui.UIComponent] = [ui.TextDisplay(text)]
    if back_custom_id:
        children.append(ui.Separator())
        children.append(
            ui.ActionRow(
                ui.Button(label="Voltar", emoji=voltar, custom_id=back_custom_id, style=disnake.ButtonStyle.secondary)  # noqa: F403
            )
        )
    return [ui.Container(*children)]


async def _v2_edit_response(inter: Any, components: List[ui.UIComponent]) -> None:
    await inter.response.edit_message(embeds=[], components=components)


async def _v2_edit_original(inter: Any, components: List[ui.UIComponent]) -> None:
    await inter.edit_original_message(embeds=[], components=components)


def _payment_status(enabled: bool, configured: bool) -> str:
    enabled_text = f"{positivo} Habilitado" if enabled else f"{negativo} Desabilitado"  # noqa: F403
    config_text = f"{positivo} Configurado" if configured else f"{negativo} Nao configurado"  # noqa: F403
    return f"{enabled_text} / {config_text}"

diretorio_atual = os.getcwd()
caminho_p12 = os.path.join(diretorio_atual, "Database", "Vendas", "certificado.p12")
caminho_pem = os.path.join(diretorio_atual, "Database", "Vendas", "certificado.pem")

def converter_p12_para_pem(caminho_p12, caminho_pem, senha=None):
    try:
        with open(caminho_p12, "rb") as arquivo_p12:
            p12_data = arquivo_p12.read()

        chave_privada, certificado, cadeias_certificados = load_key_and_certificates(
            p12_data, senha.encode() if senha else None
        )

        pem_chave_privada = chave_privada.private_bytes(
            Encoding.PEM,
            PrivateFormat.TraditionalOpenSSL,
            NoEncryption()
        )
        pem_certificado = certificado.public_bytes(Encoding.PEM)

        with open(caminho_pem, "wb") as arquivo_pem:
            arquivo_pem.write(pem_chave_privada)
            arquivo_pem.write(pem_certificado)

        return True
    except Exception as e:
        print(f"Erro durante a conversão: {e}")
        return False

def salvarEfi(client_id, client_secret):
    try:
        caminho_arquivo = "Database/Vendas/pagamentos.json"
        a = ObterFormasPagamento()
        db = a["efi"]

        def ObterAccessToken():
            credentials = {
                "client_id": client_id,
                "client_secret": client_secret,
            }
            certificado = caminho_pem
            auth = base64.b64encode(f"{credentials['client_id']}:{credentials['client_secret']}".encode()).decode()
            url = "https://pix.api.efipay.com.br/oauth/token"
            payload = "{\r\n    \"grant_type\": \"client_credentials\"\r\n}"
            headers = {
                'Authorization': f"Basic {auth}",
                'Content-Type': 'application/json'
            }
            response = requests.request("POST", url, headers=headers, data=payload, cert=certificado)
            return response.json()["access_token"]

        def CriarChavePix():
            pix_url = 'https://pix.api.efipay.com.br/v2/gn/evp'
            access_token = ObterAccessToken()
            headers = {
                'Authorization': f'Bearer {access_token}',
                "certificate": caminho_pem
            }
            response = requests.post(pix_url, headers=headers)
            return response.json().get("chave")

        chavePix = CriarChavePix()

        with open(caminho_arquivo, "r") as f:
            db = json.load(f)
        
        db["efi"] = {
            "habilitado": db["efi"]["habilitado"],
            "configurado": True,
            "clientID": client_id,
            "clientSecret": client_secret,
            "chavePix": chavePix
        }

        with open(caminho_arquivo, "w") as f:
            json.dump(db, f, indent=4)

        return True
    except Exception as e:
        print(f"Erro ao salvar as credenciais: {e}")
        return False

async def GerenciarEfi(inter: disnake.MessageInteraction):
    FormasPagamento = ObterFormasPagamento()
    Efi = FormasPagamento["efi"]

    button_label = "Desabilitar" if Efi["habilitado"] else "Habilitar"
    button_style = disnake.ButtonStyle.danger if Efi["habilitado"] else disnake.ButtonStyle.success

    chave_pix = Efi.get("chavePix")
    chave_text = f"`{chave_pix}`" if chave_pix else f"{negativo} Nao configurada"  # noqa: F403

    header = "**Efi Bank**\n-# Configure as credenciais e o sistema."
    details = (
        f"{dollar} **Sistema:** {_payment_status(bool(Efi.get('habilitado')), bool(Efi.get('configurado')))}\n"  # noqa: F403
        f"{pix} **Chave PIX:** {chave_text}"  # noqa: F403
    )

    components = [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(details),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(label="Configurar credenciais", style=disnake.ButtonStyle.primary, custom_id="ConfigurarSistemaEFI", emoji=attach),  # noqa: F403
                ui.Button(label=button_label, style=button_style, custom_id="HabilitarDesabilitarSistemaPagamento_Efi", emoji=reload),  # noqa: F403
            ),
            ui.ActionRow(
                ui.Button(label="Conferir tutorial", url="https://www.youtube.com/watch?v=DKyFF65McYQ"),
                ui.Button(label="Voltar", emoji=voltar, custom_id="PainelConfigurar_FormasPagamento", style=disnake.ButtonStyle.secondary),  # noqa: F403
            ),
        )
    ]

    await _v2_edit_original(inter, components)

class ConfigurarEfiBankModal(disnake.ui.Modal):
    def __init__(self):
        components = [
            disnake.ui.TextInput(
                label="Client ID",
                placeholder="Client_Id_XxxXxXx",
                custom_id="clientID",
                style=disnake.TextInputStyle.short,
            ),
            disnake.ui.TextInput(
                label="Client Secret",
                placeholder="Client_Secret_XxxXxXx",
                custom_id="clientSecret",
                style=disnake.TextInputStyle.short,
            ),
        ]
        super().__init__(title="Credenciais Efi Bank", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        clientID = inter.text_values["clientID"]
        clientSecret = inter.text_values["clientSecret"]

        def valida_chave(chave):
            partes = chave.split("_")
            return len(partes) == 3 and all(partes)

        if not valida_chave(clientID) or not valida_chave(clientSecret):
            components = _message_components(
                inter,
                f"{negativo} Nao foi possivel verificar suas chaves.\nVeja o formato e tente novamente:\n``Client_Id_XxxXxXx``\n``Client_Secret_XxxXxXx``",  # noqa: F403
                back_custom_id="GerenciarDefinicoesFormasPagamento_Efi",
            )
            await _v2_edit_response(inter, components)
            return

        await _v2_edit_response(
            inter,
            _message_components(inter, "Envie o arquivo `.p12` (certificado EFI) dentro de 1 minuto."),
        )

        def check(message):
            return message.author == inter.author and isinstance(message, disnake.Message) and message.attachments

        try:
            msg = await inter.bot.wait_for("message", check=check, timeout=60.0)
            for attachment in msg.attachments:
                if attachment.filename.endswith(".p12"):
                    await _v2_edit_original(inter, _loading_components(inter, "Aguarde um momento..."))
                    await attachment.save(caminho_p12)
                    await msg.delete()

                    if converter_p12_para_pem(caminho_p12, caminho_pem):
                        os.remove(caminho_p12)
                        before = ObterFormasPagamento().get("efi", {})
                        ok = salvarEfi(client_id=clientID, client_secret=clientSecret)
                        await GerenciarEfi(inter)
                        if ok:
                            after = ObterFormasPagamento().get("efi", {})
                            await log_audit_event(
                                inter=inter,
                                action="pagamento.efi.configurar",
                                category="pagamentos",
                                label="Configurar EFI Bank",
                                target={"type": "pagamento", "name": "EFI Bank"},
                                before=before,
                                after=after,
                            )

                    else:
                        await _v2_edit_original(
                            inter,
                            _message_components(
                                inter,
                                f"{negativo} Ocorreu um erro ao converter o certificado. Tente novamente.",  # noqa: F403
                                back_custom_id="GerenciarDefinicoesFormasPagamento_Efi",
                            ),
                        )
                    return

            await _v2_edit_original(
                inter,
                _message_components(
                    inter,
                    f"{negativo} O arquivo enviado nao e valido. Envie um arquivo com a extensao .p12.",  # noqa: F403
                    back_custom_id="GerenciarDefinicoesFormasPagamento_Efi",
                ),
            )
        except asyncio.TimeoutError:
            await _v2_edit_original(
                inter,
                _message_components(
                    inter,
                    f"{negativo} O tempo para enviar o arquivo expirou. Tente novamente.",  # noqa: F403
                    back_custom_id="GerenciarDefinicoesFormasPagamento_Efi",
                ),
            )

class EfiPagamentosPlugin(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener("on_button_click")
    async def EFIExtensionButtonListener(self, inter: disnake.MessageInteraction):
        if inter.component.custom_id == "GerenciarDefinicoesFormasPagamento_Efi":
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            await GerenciarEfi(inter)
        elif inter.component.custom_id == "HabilitarDesabilitarSistemaPagamento_Efi":
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            with open("Database/Vendas/pagamentos.json") as f:
                db = json.load(f)
            if db["efi"]["configurado"] == True:
                before_enabled = bool(db["efi"].get("habilitado"))
                db["efi"]["habilitado"] = not db["efi"]["habilitado"]
                with open("Database/Vendas/pagamentos.json", "w") as f:
                    json.dump(db, f, indent=4)
                await log_audit_event(
                    inter=inter,
                    action="pagamento.efi.toggle",
                    category="pagamentos",
                    label="Alterar EFI Bank",
                    target={"type": "pagamento", "name": "EFI Bank"},
                    before={"habilitado": before_enabled},
                    after={"habilitado": bool(db["efi"].get("habilitado"))},
                )
                if db["efi"]["habilitado"]:
                    await GerenciarEfi(inter)
                    await inter.followup.send(f"{positivo} O sistema de pagamento EFI foi habilitado.", ephemeral=True, delete_after=5)
                else:
                    await GerenciarEfi(inter)
                    await inter.followup.send(f"{positivo} O sistema de pagamento EFI foi desabilitado.", ephemeral=True, delete_after=5)
            else:
                await GerenciarEfi(inter)
                await inter.followup.send(f"{negativo} As credenciais nao estao configuradas.", ephemeral=True, delete_after=3)
        elif inter.component.custom_id == "ConfigurarSistemaEFI":
            await inter.response.send_modal(ConfigurarEfiBankModal())

def setup(bot: commands.Bot):
    bot.add_cog(EfiPagamentosPlugin(bot))
