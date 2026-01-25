import disnake
from disnake import *
from disnake import ui
from disnake.ext import commands
import json
import re
from datetime import *
from typing import Any, List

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

def salvarSemi(tipo_chave, chavePIX):
    try:
        caminho_arquivo = "Database/Vendas/pagamentos.json" # quiser alterar so mexer aq
        
        with open(caminho_arquivo, "r") as f:
            db = json.load(f)
        
        db["semiauto"] = {
            "habilitado": db["semiauto"]["habilitado"],
            "configurado": True,
            "chavePix": chavePIX,
            "tipoPix": tipo_chave
        }

        with open(caminho_arquivo, "w") as f:
            json.dump(db, f, indent=4)

        return True
    except Exception as e:
        print(f"Erro ao salvar as credenciais: {e}")
        return False

class AlterarChaveDeAcessoSemiModal(disnake.ui.Modal):
    def __init__(self):
        components = [
            disnake.ui.TextInput(
                label="Chave Pix",
                placeholder="E-Mail/Telefone/CPF/Chave Aleatória",
                custom_id="chavepix",
                style=TextInputStyle.short,
            ),
        ]
        super().__init__(title="Editar Chave PIX", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
        chave_pix = inter.text_values.get("chavepix")

        # tmj aq chat gpt fortaleceu
        def identificar_tipo_chave(chave):
            if re.match(r"^[\w\.-]+@[\w\.-]+\.\w+$", chave):  # E-mail
                return "E-Mail"
            elif re.match(r"^\+?[1-9]\d{1,14}$", chave):  # Telefone (E.164)
                return "Telefone"
            elif re.match(r"^\d{11}$", chave):  # CPF (11 dígitos)
                return "CPF"
            elif re.match(r"^[a-fA-F0-9]{32}$", chave):  # Chave Aleatória (32 caracteres hexadecimais)
                return "Chave Aleatória"
            else:
                return "Formato Inválido"

        tipo_chave = identificar_tipo_chave(chave_pix)

        if tipo_chave == "Formato Inválido":
            await GerenciarSemiAuto(inter)
            await inter.followup.send(
                f"{negativo} A chave PIX informada e invalida. Insira um formato valido (E-Mail, Telefone, CPF ou Chave Aleatoria).",
                ephemeral=True,
                delete_after=7
            )
            return
        
        before = ObterFormasPagamento().get("semiauto", {})
        salvarSemi(tipo_chave=tipo_chave, chavePIX=chave_pix)
        await GerenciarSemiAuto(inter)
        after = ObterFormasPagamento().get("semiauto", {})
        await log_audit_event(
            inter=inter,
            action="pagamento.semiauto.configurar",
            category="pagamentos",
            label="Configurar Semi Auto",
            target={"type": "pagamento", "name": "Semi Auto"},
            before=before,
            after=after,
        )

async def GerenciarSemiAuto(inter: disnake.MessageInteraction):
    FormasPagamento = ObterFormasPagamento()
    SemiAuto = FormasPagamento["semiauto"]

    pix_value = SemiAuto.get("chavePix") or ""
    tipo_value = SemiAuto.get("tipoPix") or ""
    pix_text = f"`{pix_value}`" if pix_value else f"{negativo} `Nao definido`"  # noqa: F403
    tipo_text = f"`{tipo_value}`" if tipo_value else f"{negativo} `Nao definido`"  # noqa: F403

    button_label = "Desabilitar" if SemiAuto["habilitado"] else "Habilitar"
    button_style = disnake.ButtonStyle.danger if SemiAuto["habilitado"] else disnake.ButtonStyle.success

    header = "**Semi Auto**\n-# Configure chave Pix e mensagens de entrega."
    description = (
        "O bot gera um QR Code com o valor exato do carrinho.\n"
        "-# Confirmacao manual e necessaria para liberar a entrega."
    )
    details = (
        f"{dollar} **Sistema:** {_payment_status(bool(SemiAuto.get('habilitado')), bool(SemiAuto.get('configurado')))}\n"  # noqa: F403
        f"{pix} **Chave PIX:** {pix_text}\n"  # noqa: F403
        f"{fields} **Tipo chave:** {tipo_text}\n"  # noqa: F403
        f"{mensagem} **Mensagem base:** `Envie o comprovante aqui`"  # noqa: F403
    )

    components = [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(description),
            ui.Separator(),
            ui.TextDisplay(details),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(label="Configurar credenciais", style=disnake.ButtonStyle.primary, custom_id="ConfigurarSistemaSemiAuto", emoji=attach),  # noqa: F403
                ui.Button(label=button_label, style=button_style, custom_id="HabilitarDesabilitarSistemaPagamento_SemiAuto", emoji=reload),  # noqa: F403
                ui.Button(label="Voltar", emoji=voltar, custom_id="PainelConfigurar_FormasPagamento", style=disnake.ButtonStyle.secondary),  # noqa: F403
            ),
        )
    ]

    await _v2_edit_original(inter, components)

class SemiAutoPagamentosPlugin(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener("on_button_click")
    async def SemiAutoButtonListener(self, inter: disnake.MessageInteraction):
        if inter.component.custom_id == "GerenciarDefinicoesFormasPagamento_SemiAuto":
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            await GerenciarSemiAuto(inter)
        
        elif inter.component.custom_id == "HabilitarDesabilitarSistemaPagamento_SemiAuto":
            await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
            with open("Database/Vendas/pagamentos.json") as f:
                db = json.load(f)

            if db["semiauto"]["configurado"] == True:
                before_enabled = bool(db["semiauto"].get("habilitado"))
                db["semiauto"]["habilitado"] = not db["semiauto"]["habilitado"]
                
                with open("Database/Vendas/pagamentos.json", "w") as f:
                    json.dump(db, f, indent=4)

                await log_audit_event(
                    inter=inter,
                    action="pagamento.semiauto.toggle",
                    category="pagamentos",
                    label="Alterar Semi Auto",
                    target={"type": "pagamento", "name": "Semi Auto"},
                    before={"habilitado": before_enabled},
                    after={"habilitado": bool(db["semiauto"].get("habilitado"))},
                )

                if db["semiauto"]["habilitado"]:
                    await GerenciarSemiAuto(inter)
                    await inter.followup.send(f"{positivo} O sistema de pagamento Semi Auto foi habilitado.", ephemeral=True, delete_after=5)
                else:
                    await GerenciarSemiAuto(inter)
                    await inter.followup.send(f"{positivo} O sistema de pagamento Semi Auto foi desabilitado.", ephemeral=True, delete_after=5)
            else:
                await GerenciarSemiAuto(inter)
                await inter.followup.send(f"{negativo} As credenciais nao estao configuradas.", ephemeral=True, delete_after=3)

        elif inter.component.custom_id == "ConfigurarSistemaSemiAuto":
            await inter.response.send_modal(AlterarChaveDeAcessoSemiModal())


def setup(bot: commands.Bot):
    bot.add_cog(SemiAutoPagamentosPlugin(bot))
