import disnake
from disnake import *
from disnake import ui
from disnake.ext import commands
import json
import requests
import mercadopago
from datetime import *
from typing import Any, List, Optional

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


async def _v2_edit_response(inter: Any, components: List[ui.UIComponent]) -> None:
    await inter.response.edit_message(embeds=[], components=components)


async def _v2_edit_original(inter: Any, components: List[ui.UIComponent]) -> None:
    await inter.edit_original_message(embeds=[], components=components)


def _payment_status(enabled: bool, configured: bool) -> str:
    enabled_text = f"{positivo} Habilitado" if enabled else f"{negativo} Desabilitado"  # noqa: F403
    config_text = f"{positivo} Configurado" if configured else f"{negativo} Nao configurado"  # noqa: F403
    return f"{enabled_text} / {config_text}"


def _mask_key(access_key: Optional[str]) -> str:
    if not access_key:
        return f"{negativo} `Nao definido`"  # noqa: F403
    visible_start = access_key[:6]
    visible_end = access_key[-6:]
    hidden = "*" * 12
    return f"`{visible_start}{hidden}{visible_end}`"

class ConfigurarMercadoPagoModal(disnake.ui.Modal):
    def __init__(self):
        components = [
            disnake.ui.TextInput(
                label="Chave SDK da API (Mercado Pago)",
                placeholder="APP_USR-000000000000000-XXXXXXX-XXXXXXXXX",
                custom_id="accesskey",
                style=TextInputStyle.short,
            ),
        ]
        super().__init__(title="Credenciais Mercado Pago", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))

        accessKey = inter.text_values["accesskey"]
        status = verificarMercadoPago(accessKey)

        if status == True:
            before = ObterFormasPagamento().get("mercadopago", {})
            salvarMP(access_key=accessKey)
            await GerenciarMercadoPago(inter)
            await inter.followup.send(f"{positivo} Chave salva com sucesso.", ephemeral=True, delete_after=2)
            after = ObterFormasPagamento().get("mercadopago", {})
            await log_audit_event(
                inter=inter,
                action="pagamento.mercadopago.configurar",
                category="pagamentos",
                label="Configurar Mercado Pago",
                target={"type": "pagamento", "name": "Mercado Pago"},
                before=before,
                after=after,
            )
        else:
            await GerenciarMercadoPago(inter)
            msg = f"""
{negativo} Access Token invalida! Caso precise de ajuda, olhe o tutorial abaixo de como obter.
1. Acesse o [painel de desenvolvedores do Mercado Pago](https://www.mercadopago.com.br/developers/pt)
2. Acesse **Suas Interacoes** no canto superior direito
3. Selecione uma aplicacao ou crie uma com a opcao **Checkout Transparente**
4. Acesse **Credenciais de producao**
5. Copie o Access Key mostrado e registre no Bot novamente
            """
            components = [
                ui.Button(label="Painel de desenvolvedores", url="https://www.mercadopago.com.br/developers/pt"),
            ]
            await inter.followup.send(content=msg, components=components, ephemeral=True)

def verificarMercadoPago(accesskey: str) -> bool:
    headers = {
        "Authorization": f"Bearer {accesskey}"
    }
    verificar = requests.get(url="https://api.mercadopago.com/users/me", headers=headers)
    if verificar.status_code == 200:
        return True
    else:
        return False

def salvarMP(access_key):
    try:
        caminho_arquivo = "Database/Vendas/pagamentos.json" # quiser alterar so mexer aq
        
        with open(caminho_arquivo, "r") as f:
            db = json.load(f)
        
        db["mercadopago"] = {
            "habilitado": db["mercadopago"]["habilitado"],
            "configurado": True,
            "access_key": access_key
        }

        with open(caminho_arquivo, "w") as f:
            json.dump(db, f, indent=4)

        return True
    except Exception as e:
        print(f"Erro ao salvar as credenciais: {e}")
        return False

async def GerenciarMercadoPago(inter: disnake.MessageInteraction):
    FormasPagamento = ObterFormasPagamento()
    MercadoPago = FormasPagamento["mercadopago"]
    access_key = MercadoPago["access_key"]

    button_label = "Desabilitar" if MercadoPago["habilitado"] else "Habilitar"
    button_style = disnake.ButtonStyle.danger if MercadoPago["habilitado"] else disnake.ButtonStyle.success

    header = "**Mercado Pago**\n-# Configure as credenciais e o sistema."
    details = (
        f"{dollar} **Sistema:** {_payment_status(bool(MercadoPago.get('habilitado')), bool(MercadoPago.get('configurado')))}\n"  # noqa: F403
        f"{attach} **Access Key:** {_mask_key(access_key)}"  # noqa: F403
    )

    components = [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(details),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(label="Configurar credenciais", style=disnake.ButtonStyle.primary, custom_id="ConfigurarSistemaMP", emoji=attach),  # noqa: F403
                ui.Button(label=button_label, style=button_style, custom_id="HabilitarDesabilitarSistemaPagamento_MP", emoji=reload),  # noqa: F403
                ui.Button(label="Voltar", emoji=voltar, custom_id="PainelConfigurar_FormasPagamento", style=disnake.ButtonStyle.secondary),  # noqa: F403
            ),
        )
    ]

    await _v2_edit_original(inter, components)

class MPPagamentosPlugin(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener("on_button_click")
    async def MPExtensionButtonListener(self, inter: disnake.MessageInteraction):
        if inter.component.custom_id == "GerenciarDefinicoesFormasPagamento_MercadoPago":
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            await GerenciarMercadoPago(inter)
    
        elif inter.component.custom_id == "HabilitarDesabilitarSistemaPagamento_MP":
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            with open("Database/Vendas/pagamentos.json") as f:
                db = json.load(f)

            if db["mercadopago"]["configurado"] == True:
                before_enabled = bool(db["mercadopago"].get("habilitado"))
                db["mercadopago"]["habilitado"] = not db["mercadopago"]["habilitado"]
                
                with open("Database/Vendas/pagamentos.json", "w") as f:
                    json.dump(db, f, indent=4)

                await log_audit_event(
                    inter=inter,
                    action="pagamento.mercadopago.toggle",
                    category="pagamentos",
                    label="Alterar Mercado Pago",
                    target={"type": "pagamento", "name": "Mercado Pago"},
                    before={"habilitado": before_enabled},
                    after={"habilitado": bool(db["mercadopago"].get("habilitado"))},
                )

                if db["mercadopago"]["habilitado"]:
                    await GerenciarMercadoPago(inter)
                    await inter.followup.send(f"{positivo} O sistema de pagamento Mercado Pago foi habilitado.", ephemeral=True, delete_after=2)
                else:
                    await GerenciarMercadoPago(inter)
                    await inter.followup.send(f"{positivo} O sistema de pagamento Mercado Pago foi desabilitado.", ephemeral=True, delete_after=2)
            else:
                await GerenciarMercadoPago(inter)
                await inter.followup.send(f"{negativo} As credenciais nao estao configuradas.", ephemeral=True, delete_after=3)

        elif inter.component.custom_id == "ConfigurarSistemaMP":
            await inter.response.send_modal(ConfigurarMercadoPagoModal())

def setup(bot: commands.Bot):
    bot.add_cog(MPPagamentosPlugin(bot))
