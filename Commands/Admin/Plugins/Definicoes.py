import disnake
from disnake import ui
from disnake.ext import commands
from datetime import *
import json
from typing import Any, List, Optional

from Functions.CarregarEmojis import *  # noqa: F403
from Functions.VerificarPerms import *  # noqa: F403
from Functions.GerenciarCargosCanais import *  # noqa: F403
from Functions.Config.FormasPagamentos import *  # noqa: F403
from Functions.Auditoria import audit_write_json, audit_context

_CANAL_LABELS = {
    "logs": "Logs gerais",
    "vendas": "Vendas",
    "boasvindas": "Boas vindas",
    "sistema": "Logs do sistema",
    "registroauditoria": "Registro de auditoria",
    "antifake": "Logs do Anti Fake",
    "tickets": "Logs de tickets",
    "feedbacks": "Feedbacks",
}

_CARGO_LABELS = {
    "administrador": "Administrador",
    "suporte": "Suporte",
    "cliente": "Cliente",
    "membro": "Membro",
    "verificado": "Verificado",
}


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


def _format_channel(channel_id: Optional[Any]) -> str:
    try:
        channel_id = int(channel_id) if channel_id else None
    except Exception:
        channel_id = None
    if channel_id:
        return f"<#{channel_id}>"
    return f"{negativo} `Nao definido`"  # noqa: F403


def _format_role(role_id: Optional[Any]) -> str:
    try:
        role_id = int(role_id) if role_id else None
    except Exception:
        role_id = None
    if role_id:
        return f"<@&{role_id}>"
    return f"{negativo} `Nao definido`"  # noqa: F403


def _status(enabled: bool) -> str:
    return f"{positivo} `Habilitado`" if enabled else f"{negativo} `Desabilitado`"  # noqa: F403


def _payment_status(enabled: bool, configured: bool) -> str:
    enabled_text = f"{positivo} Habilitado" if enabled else f"{negativo} Desabilitado"  # noqa: F403
    config_text = f"{positivo} Configurado" if configured else f"{negativo} Nao configurado"  # noqa: F403
    return f"{enabled_text} / {config_text}"


def ObterComponentsPainelInicial(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
    canais = ObterCanais()
    cargos = ObterCargos()

    canais_definidos = sum(1 for value in canais.values() if value)
    cargos_definidos = sum(1 for value in cargos.values() if value)

    try:
        with open("Database/Server/antifake.json", encoding="utf-8") as f:
            antifake = json.load(f)
    except Exception:
        antifake = {"quantidadeMinima": None, "nomesBloqueados": []}

    min_dias = antifake.get("quantidadeMinima") or "Nao definido"
    bloqueios = len(antifake.get("nomesBloqueados") or [])
    antifake_status = _status(bool(antifake.get("quantidadeMinima") or bloqueios))

    pagamentos = ObterFormasPagamento()
    mercado = pagamentos.get("mercadopago", {})
    efi = pagamentos.get("efi", {})
    semiauto = pagamentos.get("semiauto", {})

    header = "**Definicoes**\n-# Ajuste canais, cargos, antifake e pagamentos."
    resumo = (
        f"{canal} **Canais configurados:** `{canais_definidos}/8`\n"  # noqa: F403
        f"{cargo} **Cargos configurados:** `{cargos_definidos}/5`\n"  # noqa: F403
        f"{users} **Anti Fake:** {antifake_status} - Min dias: `{min_dias}` - Bloqueios: `{bloqueios}`"  # noqa: F403
    )
    pagamentos_text = (
        f"{mercadopagoE} **Mercado Pago:** {_payment_status(bool(mercado.get('habilitado')), bool(mercado.get('configurado')))}\n"  # noqa: F403
        f"{efibankE} **Efi Bank:** {_payment_status(bool(efi.get('habilitado')), bool(efi.get('configurado')))}\n"  # noqa: F403
        f"{recibo} **Semi Auto:** {_payment_status(bool(semiauto.get('habilitado')), bool(semiauto.get('configurado')))}"  # noqa: F403
    )

    return [
        ui.Container(
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(resumo),
            ui.Separator(),
            ui.TextDisplay(pagamentos_text),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(label="Canais", style=disnake.ButtonStyle.primary, emoji=canal, custom_id="PainelConfigurar_Canais"),  # noqa: F403
                ui.Button(label="Cargos", style=disnake.ButtonStyle.primary, emoji=cargo, custom_id="PainelConfigurar_Cargos"),  # noqa: F403
            ),
            ui.ActionRow(
                ui.Button(label="Anti Fake", style=disnake.ButtonStyle.primary, emoji=users, custom_id="PainelConfigurar_AntiFake"),  # noqa: F403
                ui.Button(label="Formas de Pagamento", style=disnake.ButtonStyle.primary, emoji=dollar, custom_id="PainelConfigurar_FormasPagamento"),  # noqa: F403
            ),
            ui.ActionRow(
                ui.Button(label="Voltar", emoji=voltar, custom_id="PainelInicial", style=disnake.ButtonStyle.secondary),  # noqa: F403
            ),
        )
    ]

class AlterarAntiFakeModal(disnake.ui.Modal):
    def __init__(self):
        with open("Database/Server/antifake.json") as f:
            antifake = json.load(f)

        components = [
            disnake.ui.TextInput(
                label="Quantidade mínima de dias para entrar",
                placeholder="Deixe em branco para desativar, serve para todos os campos.",
                custom_id="quantidademinima",
                style=TextInputStyle.short,
                required=False,
                value=antifake["quantidadeMinima"]
            ),
            disnake.ui.TextInput(
                label="Lista de nomes que deseja bloquear",
                placeholder="Separe por linhas cada nome que deseja punir (expulsar)",
                custom_id="nomesbloqueados",
                style=TextInputStyle.paragraph,
                required=False,
                value="\n".join(antifake["nomesBloqueados"])
            ),
        ]
        super().__init__(title="Configurar Anti Fake", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(inter=inter, source="panel.definicoes", extra={"modal": "AlterarAntiFake"}):
            quantidademinima = inter.text_values["quantidademinima"]
            nomesbloqueados = inter.text_values["nomesbloqueados"].splitlines()

            if quantidademinima:
                try:
                    quantidademinima = int(quantidademinima)
                except:
                    return await inter.response.send_message(f"{negativo} Você informou um número errado. Tente novamente!", ephemeral=True)

            antifake = {
                "quantidadeMinima": quantidademinima,
                "nomesBloqueados": nomesbloqueados
            }

            audit_write_json("Database/Server/antifake.json", antifake)

            await inter.response.send_message(f"{positivo} As configurações foram salvas com sucesso.", ephemeral=True, delete_after=3)

############################ CANAIS ############################
class Canais():
    def ObterMensagemCanais(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        canais = ObterCanais()
        lines = []
        for key, label in _CANAL_LABELS.items():
            lines.append(f"{canal} **{label}:** {_format_channel(canais.get(key))}")  # noqa: F403
        details = "\n".join(lines)

        header = "**Configurar canais**\n-# Defina os canais usados pelos sistemas."
        options = [
            disnake.SelectOption(label="Canal de logs gerais", value="logs", emoji=editar),
            disnake.SelectOption(label="Canal de vendas", value="vendas", emoji=editar),
            disnake.SelectOption(label="Canal de boas-vindas", value="boasvindas", emoji=editar),
            disnake.SelectOption(label="Canal de logs do sistema", value="sistema", emoji=editar),
            disnake.SelectOption(label="Canal de registro de auditoria", value="registroauditoria", emoji=editar),
            disnake.SelectOption(label="Canal de logs do Anti Fake", value="antifake", emoji=editar),
            disnake.SelectOption(label="Canal de logs de tickets", value="tickets", emoji=editar),
            disnake.SelectOption(label="Canal de feedbacks", value="feedbacks", emoji=editar),
        ]

        select = ui.StringSelect(
            placeholder="Selecione um canal para configurar",
            custom_id="ConfigurarDropdown_Canais",
            options=options,
            min_values=1,
            max_values=1,
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.ActionRow(select),
                ui.ActionRow(
                    ui.Button(label="Voltar", emoji=voltar, custom_id="GerenciarPainelConfigurar", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
            )
        ]

    async def GerenciarCanal(inter: disnake.MessageInteraction, canal_selecionado: str):
        canais = ObterCanais()
        canal_atual_id = canais.get(canal_selecionado.replace("Canal", "").lower(), None)

        botao_remover = ui.Button(
            label="Remover",
            style=disnake.ButtonStyle.danger,
            emoji=apagar,
            custom_id=f"RemoverCanal_{canal_selecionado}",
            disabled=not canal_atual_id,
        )

        botao_criar = ui.Button(
            label="Crie pra mim",
            emoji=wand,
            style=disnake.ButtonStyle.primary,
            custom_id=f"CriarCanal_{canal_selecionado}",
        )

        botao_voltar = ui.Button(
            label="Voltar",
            emoji=voltar,
            style=disnake.ButtonStyle.secondary,
            custom_id="PainelConfigurar_Canais",
        )

        label = _CANAL_LABELS.get(canal_selecionado.lower(), canal_selecionado)
        header = f"**Configurar canal**\n-# Tipo: **{label}**"
        details = (
            f"{canal} **Canal atual:** {_format_channel(canal_atual_id)}\n"  # noqa: F403
            "-# Selecione um novo canal ou remova o atual."
        )

        dropdown_canais = ui.ChannelSelect(
            placeholder="Selecione o novo canal desejado",
            custom_id=f"AlterarCanal_{canal_selecionado}",
            channel_types=[disnake.ChannelType.text],
            min_values=1,
            max_values=1,
        )

        components = [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.ActionRow(botao_remover, botao_criar, botao_voltar),
                ui.ActionRow(dropdown_canais),
            )
        ]

        await _v2_edit_response(inter, components)
        
############################ CARGOS ############################
class Cargos():
    def ObterMensagemCargos(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        cargos = ObterCargos()
        lines = []
        for key, label in _CARGO_LABELS.items():
            lines.append(f"{cargo} **{label}:** {_format_role(cargos.get(key))}")  # noqa: F403
        details = "\n".join(lines)

        header = "**Configurar cargos**\n-# Defina os cargos usados pelo bot."
        options = [
            disnake.SelectOption(label="Cargo de administrador", value="administrador", emoji=editar),
            disnake.SelectOption(label="Cargo de suporte", value="suporte", emoji=editar),
            disnake.SelectOption(label="Cargo de cliente", value="cliente", emoji=editar),
            disnake.SelectOption(label="Cargo de membro", value="membro", emoji=editar),
            disnake.SelectOption(label="Cargo de verificado", value="verificado", emoji=editar),
        ]

        select = ui.StringSelect(
            placeholder="Selecione um cargo para configurar",
            custom_id="ConfigurarDropdown_Cargos",
            options=options,
            min_values=1,
            max_values=1,
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.ActionRow(select),
                ui.ActionRow(
                    ui.Button(label="Voltar", emoji=voltar, custom_id="GerenciarPainelConfigurar", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
            )
        ]

    async def GerenciarCargo(inter: disnake.MessageInteraction, cargo_selecionado: str):
        cargos = ObterCargos()
        cargo_atual_id = cargos.get(cargo_selecionado.lower(), None)

        botao_remover = ui.Button(
            label="Remover",
            style=disnake.ButtonStyle.danger,
            emoji=apagar,
            custom_id=f"RemoverCargo_{cargo_selecionado}",
            disabled=not cargo_atual_id,
        )

        botao_criar = ui.Button(
            label="Crie pra mim",
            emoji=wand,
            style=disnake.ButtonStyle.primary,
            custom_id=f"CriarCargo_{cargo_selecionado}",
        )

        botao_voltar = ui.Button(
            label="Voltar",
            emoji=voltar,
            style=disnake.ButtonStyle.secondary,
            custom_id="PainelConfigurar_Cargos",
        )

        label = _CARGO_LABELS.get(cargo_selecionado.lower(), cargo_selecionado)
        header = f"**Configurar cargo**\n-# Tipo: **{label}**"
        details = (
            f"{cargo} **Cargo atual:** {_format_role(cargo_atual_id)}\n"  # noqa: F403
            "-# Selecione um novo cargo ou remova o atual."
        )

        dropdown_cargos = ui.RoleSelect(
            placeholder="Selecione o novo cargo desejado",
            custom_id=f"AlterarCargo_{cargo_selecionado}",
            min_values=1,
            max_values=1,
        )

        components = [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.ActionRow(botao_remover, botao_criar, botao_voltar),
                ui.ActionRow(dropdown_cargos),
            )
        ]

        await _v2_edit_response(inter, components)

############################ FORMAS PAGAMENTO ############################
class Pagamentos():
    def ObterPainelFormasPagamento(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        FormasPagamento = ObterFormasPagamento()
        MercadoPago = FormasPagamento.get("mercadopago", {})
        Efi = FormasPagamento.get("efi", {})
        SemiAuto = FormasPagamento.get("semiauto", {})

        header = "**Formas de pagamento**\n-# Configure e habilite os gateways."
        details = (
            f"{mercadopagoE} **Mercado Pago:** {_payment_status(bool(MercadoPago.get('habilitado')), bool(MercadoPago.get('configurado')))}\n"  # noqa: F403
            f"{efibankE} **Efi Bank:** {_payment_status(bool(Efi.get('habilitado')), bool(Efi.get('configurado')))}\n"  # noqa: F403
            f"{recibo} **Semi Auto:** {_payment_status(bool(SemiAuto.get('habilitado')), bool(SemiAuto.get('configurado')))}"  # noqa: F403
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(style=disnake.ButtonStyle.primary, label="Mercado Pago", custom_id="GerenciarDefinicoesFormasPagamento_MercadoPago", emoji=mercadopagoE),  # noqa: F403
                    ui.Button(style=disnake.ButtonStyle.primary, label="Efi Bank", custom_id="GerenciarDefinicoesFormasPagamento_Efi", emoji=efibankE),  # noqa: F403
                    ui.Button(style=disnake.ButtonStyle.primary, label="Semi Auto", custom_id="GerenciarDefinicoesFormasPagamento_SemiAuto", emoji=recibo),  # noqa: F403
                ),
                ui.ActionRow(
                    ui.Button(style=disnake.ButtonStyle.secondary, label="Bloquear bancos", custom_id="GerenciarPainelBancosBloqueados", emoji=banco),  # noqa: F403
                    ui.Button(style=disnake.ButtonStyle.secondary, label="Documentacao", custom_id="VerDocumentacaoFormasPagamento", emoji=fields),  # noqa: F403
                    ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="GerenciarPainelConfigurar"),  # noqa: F403
                ),
            )
        ]

############################ BLOQUEAR BANCOS ############################
class BloquearBancos():
    def ObterPainelBloquearBancos(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        with open("Database/Vendas/bancosbloqueados.json", encoding="utf-8") as vendasfile:
            vendasdb = json.load(vendasfile)

        bancos = vendasdb.get("bancosdisponiveis", [])
        bancos_bloqueados = vendasdb.get("bancosbloqueados", [])

        if not bancos:
            bancos = ["Nenhum banco disponivel"]
        if not bancos_bloqueados:
            bancos_bloqueados = []

        desc = "\n".join(bank_name for bank_name in bancos_bloqueados) if bancos_bloqueados else "Nenhum banco bloqueado"
        header = "**Bloquear bancos**\n-# Controle quais bancos serao aceitos."
        details = (
            f"{banco} **Bloqueados:** `{len(bancos_bloqueados)}`\n"  # noqa: F403
            f"```\n{desc}\n```"
        )

        options = []
        for bank_name in bancos:
            options.append(disnake.SelectOption(
                label=bank_name,
                value=bank_name,
                default=bank_name in bancos_bloqueados
            ))

        if not options:
            options = [disnake.SelectOption(label="Nao disponivel", value="nao-disponivel")]

        select = ui.StringSelect(
            custom_id="select_bancos_bloqueados",
            placeholder="Selecione os bancos para bloquear",
            options=options,
            disabled=not options,
            max_values=min(17, len(options)) if options else 1,
            min_values=0
        )

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.ActionRow(select),
                ui.ActionRow(
                    ui.Button(label="Voltar", emoji=voltar, custom_id="PainelConfigurar_FormasPagamento", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
            )
        ]

    def registrar_remover_bancos(inter):
        with open("Database/Vendas/bancosbloqueados.json", encoding="utf-8") as vendasfile:
            vendasdb = json.load(vendasfile)

        bancos_bloqueados = set(vendasdb.get("bancosbloqueados", []))
        bancos_selecionados = set(inter.values) if inter.values else set()

        bancos_para_remover = bancos_bloqueados - bancos_selecionados
        bancos_para_adicionar = bancos_selecionados - bancos_bloqueados

        bancos_bloqueados.update(bancos_para_adicionar)
        bancos_bloqueados.difference_update(bancos_para_remover)

        vendasdb["bancosbloqueados"] = list(bancos_bloqueados)
        
        audit_write_json("Database/Vendas/bancosbloqueados.json", vendasdb)



def _definicoes_scope(cid: str) -> Optional[str]:
    if not cid:
        return None
    if cid == "GerenciarPainelConfigurar":
        return "definicoes.panel"
    if cid.startswith("PainelConfigurar_"):
        tipo = cid.replace("PainelConfigurar_", "")
        if tipo == "Canais":
            return "definicoes.canais"
        if tipo == "Cargos":
            return "definicoes.cargos"
        if tipo == "AntiFake":
            return "definicoes.antifake"
        if tipo == "FormasPagamento":
            return "definicoes.formas_pagamento"
    if cid.startswith(("RemoverCanal_", "CriarCanal_", "AlterarCanal_")) or cid == "ConfigurarDropdown_Canais":
        return "definicoes.canais"
    if cid.startswith(("RemoverCargo_", "CriarCargo_", "AlterarCargo_")) or cid == "ConfigurarDropdown_Cargos":
        return "definicoes.cargos"
    if cid in {"GerenciarPainelBancosBloqueados", "select_bancos_bloqueados"}:
        return "definicoes.bancos_bloqueados"
    if cid.startswith("GerenciarDefinicoesFormasPagamento_") or cid == "VerDocumentacaoFormasPagamento":
        return "definicoes.formas_pagamento"
    return None

############################ INICIO ############################
class DefiniçõesCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
    
    @commands.Cog.listener("on_button_click")
    async def ConfigurarButtonListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        with audit_context(inter=inter, source="panel.definicoes", extra={"custom_id": cid}):
            scope = _definicoes_scope(cid)
            if scope:
                ok, reason = avaliar_permissao(inter.user.id, scope)
                if not ok:
                    return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403
            if cid == "GerenciarPainelConfigurar":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = ObterComponentsPainelInicial(inter)
                await _v2_edit_original(inter, components)
        
            elif cid.startswith("PainelConfigurar_"):
                tipo = cid.replace("PainelConfigurar_", "")

                if tipo == "AntiFake":
                    await inter.response.send_modal(AlterarAntiFakeModal())
                    return

                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))

                if tipo == "Canais":
                    components = Canais.ObterMensagemCanais(inter)
                elif tipo == "Cargos":
                    components = Cargos.ObterMensagemCargos(inter)
                elif tipo == "FormasPagamento":
                    components = Pagamentos.ObterPainelFormasPagamento(inter)
                else:
                    components = ObterComponentsPainelInicial(inter)

                await _v2_edit_original(inter, components)

            elif cid.startswith("RemoverCanal_"):
                canal = cid.replace("RemoverCanal_", "")
                await removerCanal(canal)
                components = Canais.ObterMensagemCanais(inter)
                await _v2_edit_response(inter, components)

            elif cid.startswith("CriarCanal_"):
                canal = cid.replace("CriarCanal_", "")
                novo_canal = await inter.guild.create_text_channel(name=canal.lower(), overwrites={
                    inter.guild.default_role: disnake.PermissionOverwrite(view_channel=False)
                })

                await novo_canal.send(f"||{inter.user.mention}|| `First! ;)`")
                
                canais = ObterCanais()
                canais[canal] = novo_canal.id
                salvarCanaisDatabase(canais)

                components = Canais.ObterMensagemCanais(inter)
                await _v2_edit_response(inter, components)
        
            elif cid.startswith("RemoverCargo_"):
                cargo = cid.replace("RemoverCargo_", "")
                await removerCargo(cargo)
                components = Cargos.ObterMensagemCargos(inter)
                await _v2_edit_response(inter, components)

            elif cid.startswith("CriarCargo_"):
                cargo = cid.replace("CriarCargo_", "")
                
                if cargo == "administrador": 
                    cargoNome = "Administrador"
                    cargoColor = disnake.Colour(0x010101)

                elif cargo == "suporte": 
                    cargoNome = "Suporte"
                    cargoColor = disnake.Colour(0x00FFFF)

                elif cargo == "cliente": 
                    cargoNome = "Cliente"
                    cargoColor = disnake.Colour(0xFFFF00)

                elif cargo == "membro": 
                    cargoNome = "Membro"
                    cargoColor = disnake.Colour(0x00FF00)

                elif cargo == "verificado": 
                    cargoNome = "Verificado"
                    cargoColor = disnake.Colour(0x006400)

                novo_cargo = await inter.guild.create_role(
                    reason=f"[DaftShore] Configurar o cargo: {cargoNome}", 
                    name=cargoNome, 
                    hoist=True, 
                    colour=cargoColor
                )

                await novo_cargo.edit(colour=cargoColor)

                cargos = ObterCargos()
                cargos[cargo] = novo_cargo.id
                salvarCargosDatabase(cargos)

                components = Cargos.ObterMensagemCargos(inter)
                await _v2_edit_response(inter, components)

            elif cid == "VerDocumentacaoFormasPagamento":
                await inter.response.defer(ephemeral=True, with_message=True)
                mensagem = """
# Documentação | Formas de Pagamento
Esta documentação fornece uma visão geral das formas de pagamento que o bot pode utilizar. Cada forma de pagamento possui uma configuração independente, e a ordem de prioridade será seguida da seguinte maneira:
## Ordem de Prioridade:
1. **Mercado Pago**  
   Quando habilitado e configurado, o Mercado Pago será a forma de pagamento prioritária.
2. **Efi**  
   Caso o Mercado Pago não esteja habilitado ou configurado, o Efi será a segunda opção.
3. **Semi Auto**  
   Se nenhuma das opções anteriores estiver disponível, o Semi Auto será a última forma a ser utilizada.
    """
                await inter.followup.send(content=mensagem)

            elif cid == "GerenciarPainelBancosBloqueados":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                components = BloquearBancos.ObterPainelBloquearBancos(inter)
                await _v2_edit_original(inter, components)

    @commands.Cog.listener("on_dropdown")
    async def ConfigurarDropdownListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        with audit_context(inter=inter, source="panel.definicoes", extra={"custom_id": cid}):
            scope = _definicoes_scope(cid)
            if scope:
                ok, reason = avaliar_permissao(inter.user.id, scope)
                if not ok:
                    return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403
            if cid == "ConfigurarDropdown_Canais":
                canal_selecionado = inter.values[0]
                await Canais.GerenciarCanal(inter, canal_selecionado)

            elif cid.startswith("AlterarCanal_"):
                canal_selecionado = cid.replace("AlterarCanal_", "")
                novo_canal_id = inter.values[0]

                canais = ObterCanais()
                canais[canal_selecionado] = novo_canal_id
                salvarCanaisDatabase(canais)

                components = Canais.ObterMensagemCanais(inter)
                await _v2_edit_response(inter, components)

            elif cid == "ConfigurarDropdown_Cargos":
                cargo_selecionado = inter.values[0]
                await Cargos.GerenciarCargo(inter, cargo_selecionado)

            elif cid.startswith("AlterarCargo_"):
                cargo_selecionado = cid.replace("AlterarCargo_", "")
                novo_cargo_id = inter.values[0]

                cargos = ObterCargos()
                cargos[cargo_selecionado] = novo_cargo_id
                salvarCargosDatabase(cargos)

                components = Cargos.ObterMensagemCargos(inter)
                await _v2_edit_response(inter, components)

            elif cid == "select_bancos_bloqueados":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando informacoes..."))
                BloquearBancos.registrar_remover_bancos(inter)
                components = BloquearBancos.ObterPainelBloquearBancos(inter)
                await _v2_edit_original(inter, components)

def setup(bot: commands.Bot):
    bot.add_cog(DefiniçõesCommand(bot))
