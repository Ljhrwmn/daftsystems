import disnake
from disnake import ui
from disnake.ext import commands
from typing import Any, Dict, List, Optional

from Functions.CarregarEmojis import *  # noqa: F403
from Functions.VerificarPerms import avaliar_permissao
from Functions.Auditoria import audit_context
from Functions.ProtectionConfig import load_protection_db, save_protection_db


MODULES_META: Dict[str, Dict[str, str]] = {
    "roles": {"label": "Cargos", "emoji": cargo, "desc": "Bloqueia criacao/edicao/remocao nao autorizada."},  # noqa: F403
    "channels": {"label": "Canais", "emoji": canal, "desc": "Reverte alteracoes maliciosas em canais."},  # noqa: F403
    "server": {"label": "Servidor", "emoji": config2, "desc": "Protege configuracoes criticas do servidor."},  # noqa: F403
    "permissions": {"label": "Permissoes", "emoji": config3, "desc": "Monitora mudancas de permissoes em cargos."},  # noqa: F403
    "mentions": {"label": "Mencoes", "emoji": mensagem, "desc": "Remove @everyone/@here e pune automaticamente."},  # noqa: F403
    "bots": {"label": "Aplicacoes", "emoji": bot, "desc": "Remove bots nao autorizados."},  # noqa: F403
    "webhooks": {"label": "Webhooks", "emoji": rotas, "desc": "Remove webhooks nao autorizados."},  # noqa: F403
    "member_roles": {"label": "Atribuicao de cargos", "emoji": users, "desc": "Controla atribuicao de roles."},  # noqa: F403
}

PUNISHMENT_LABELS = {
    "ban": "Banir",
    "kick": "Expulsar",
    "remover_cargos": "Remover cargos",
    "nenhuma": "Nenhuma",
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


def _status_text(enabled: bool) -> str:
    return f"{positivo} **Habilitado**" if enabled else f"{negativo} **Desabilitado**"  # noqa: F403


def _format_channel(inter: disnake.MessageInteraction, channel_id: str) -> str:
    if not channel_id:
        return f"{negativo} `Nao definido`"  # noqa: F403
    try:
        channel = inter.guild.get_channel(int(channel_id)) if inter.guild else None
    except Exception:
        channel = None
    if channel:
        return channel.mention
    return f"{negativo} `Canal invalido`"  # noqa: F403


def _format_roles(inter: disnake.MessageInteraction, role_ids: List[int]) -> str:
    if not role_ids:
        return f"{negativo} `Nenhum`"  # noqa: F403
    mentions: List[str] = []
    missing = 0
    for role_id in role_ids:
        role = inter.guild.get_role(int(role_id)) if inter.guild else None
        if role:
            mentions.append(role.mention)
        else:
            missing += 1
    if missing:
        mentions.append(f"{negativo} `{missing} invalido(s)`")  # noqa: F403
    return " ".join(mentions[:8])


def _format_id_list(values: List[int]) -> str:
    if not values:
        return f"{negativo} `Nenhum`"  # noqa: F403
    return " ".join(str(v) for v in values[:10])


def _format_punishment(value: str) -> str:
    return f"`{PUNISHMENT_LABELS.get(value, 'Nenhuma')}`"


def _count_enabled_modules(db: Dict[str, Any]) -> int:
    modules = db.get("modules", {})
    return sum(1 for entry in modules.values() if isinstance(entry, dict) and entry.get("enabled"))


def _selectable_roles(inter: disnake.MessageInteraction) -> List[disnake.Role]:
    if not inter.guild:
        return []
    return [role for role in inter.guild.roles if not role.is_default()]




def _protecao_scope(cid: str) -> Optional[str]:
    if not cid:
        return None
    if cid == "GerenciarProtecaoServidor":
        return "protecao.panel"
    if cid == "ProtecaoToggleGlobal":
        return "protecao.global"
    if cid == "ProtecaoPainelImunidade" or cid in {"ProtecaoClearImunidade", "ProtecaoImunidadeRoles"}:
        return "protecao.imunidade"
    if cid == "ProtecaoPainelPunicoes" or cid == "ProtecaoPunishmentDefault":
        return "protecao.punicoes"
    if cid == "ProtecaoWhitelistBots":
        return "protecao.bots"
    if cid == "ProtecaoWhitelistWebhooks":
        return "protecao.webhooks"
    if cid in {"ProtecaoClearAllowedRoles", "ProtecaoAllowedRoles"}:
        return "protecao.member_roles"
    if cid.startswith("ProtecaoModulo_"):
        module_key = cid.replace("ProtecaoModulo_", "")
        return {
            "roles": "protecao.roles",
            "channels": "protecao.channels",
            "server": "protecao.server",
            "permissions": "protecao.permissions",
            "mentions": "protecao.mentions",
            "bots": "protecao.bots",
            "webhooks": "protecao.webhooks",
            "member_roles": "protecao.member_roles",
        }.get(module_key)
    if cid.startswith("ProtecaoToggle_") or cid.startswith("ProtecaoClearLog_") or cid.startswith("ProtecaoLog_"):
        module_key = cid.replace("ProtecaoToggle_", "").replace("ProtecaoClearLog_", "").replace("ProtecaoLog_", "")
        return {
            "roles": "protecao.roles",
            "channels": "protecao.channels",
            "server": "protecao.server",
            "permissions": "protecao.permissions",
            "mentions": "protecao.mentions",
            "bots": "protecao.bots",
            "webhooks": "protecao.webhooks",
            "member_roles": "protecao.member_roles",
        }.get(module_key)
    return None

class Panels:
    @staticmethod
    def ObterPainelInicial(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = load_protection_db()
        enabled_count = _count_enabled_modules(db)
        total_modules = len(MODULES_META)
        global_enabled = bool(db.get("enabled", True))

        logs = db.get("logs", {})
        logs_configured = sum(1 for v in logs.values() if v)

        header = "**Protecao 360**\n-# Monitoramento em tempo real com reversao automatica."
        summary = (
            f"{safety} **Sistema:** {_status_text(global_enabled)}\n"  # noqa: F403
            f"{config2} **Modulos ativos:** `{enabled_count}/{total_modules}`\n"  # noqa: F403
            f"{mensagem} **Logs configurados:** `{logs_configured}/{total_modules}`\n"  # noqa: F403
            f"{user} **Imunidade:** {_format_roles(inter, db.get('immunity_roles', []))}\n"  # noqa: F403
            f"{apagar} **Punicao padrao:** {_format_punishment(db.get('punishment_default'))}"  # noqa: F403
        )

        toggle_label = "Desabilitar" if global_enabled else "Habilitar"
        toggle_style = disnake.ButtonStyle.danger if global_enabled else disnake.ButtonStyle.success

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(summary),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(style=disnake.ButtonStyle.primary, label="Cargos", emoji=cargo, custom_id="ProtecaoModulo_roles"),  # noqa: F403
                    ui.Button(style=disnake.ButtonStyle.primary, label="Canais", emoji=canal, custom_id="ProtecaoModulo_channels"),  # noqa: F403
                    ui.Button(style=disnake.ButtonStyle.primary, label="Servidor", emoji=config2, custom_id="ProtecaoModulo_server"),  # noqa: F403
                    ui.Button(style=disnake.ButtonStyle.primary, label="Permissoes", emoji=config3, custom_id="ProtecaoModulo_permissions"),  # noqa: F403
                ),
                ui.ActionRow(
                    ui.Button(style=disnake.ButtonStyle.primary, label="Mencoes", emoji=mensagem, custom_id="ProtecaoModulo_mentions"),  # noqa: F403
                    ui.Button(style=disnake.ButtonStyle.primary, label="Aplicacoes", emoji=bot, custom_id="ProtecaoModulo_bots"),  # noqa: F403
                    ui.Button(style=disnake.ButtonStyle.primary, label="Webhooks", emoji=rotas, custom_id="ProtecaoModulo_webhooks"),  # noqa: F403
                    ui.Button(style=disnake.ButtonStyle.primary, label="Atribuicao", emoji=users, custom_id="ProtecaoModulo_member_roles"),  # noqa: F403
                ),
                ui.ActionRow(
                    ui.Button(style=toggle_style, label=toggle_label, emoji=safety, custom_id="ProtecaoToggleGlobal"),  # noqa: F403
                    ui.Button(style=disnake.ButtonStyle.secondary, label="Imunidade", emoji=user, custom_id="ProtecaoPainelImunidade"),  # noqa: F403
                    ui.Button(style=disnake.ButtonStyle.secondary, label="Punicoes", emoji=apagar, custom_id="ProtecaoPainelPunicoes"),  # noqa: F403
                    ui.Button(label="Voltar", emoji=voltar, custom_id="PainelInicial", style=disnake.ButtonStyle.secondary),  # noqa: F403
                ),
            )
        ]

    @staticmethod
    def ObterPainelModulo(inter: disnake.MessageInteraction, module_key: str) -> List[ui.UIComponent]:
        db = load_protection_db()
        modules = db.get("modules", {})
        module = modules.get(module_key, {})
        meta = MODULES_META.get(module_key, {"label": module_key, "emoji": safety, "desc": ""})  # noqa: F403

        enabled = bool(module.get("enabled"))
        status = _status_text(enabled)
        log_channel = _format_channel(inter, db.get("logs", {}).get(module_key, ""))

        header = f"**{meta['label']}**\n-# {meta['desc']}"
        details = f"{config2} **Status:** {status}\n{canal} **Logs:** {log_channel}"  # noqa: F403

        toggle_label = "Desabilitar" if enabled else "Habilitar"
        toggle_style = disnake.ButtonStyle.danger if enabled else disnake.ButtonStyle.success

        children: List[ui.UIComponent] = [
            _section_with_thumb(header, inter),
            ui.Separator(),
            ui.TextDisplay(details),
            ui.Separator(),
            ui.ActionRow(
                ui.Button(style=toggle_style, label=toggle_label, emoji=reload, custom_id=f"ProtecaoToggle_{module_key}"),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.secondary, label="Limpar log", emoji=apagar, custom_id=f"ProtecaoClearLog_{module_key}"),  # noqa: F403
                ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="GerenciarProtecaoServidor"),  # noqa: F403
            ),
            ui.ActionRow(
                ui.ChannelSelect(
                    placeholder="Selecionar canal de logs",
                    custom_id=f"ProtecaoLog_{module_key}",
                    channel_types=[disnake.ChannelType.text],
                    min_values=1,
                    max_values=1,
                )
            ),
        ]

        if module_key == "bots":
            whitelist = module.get("whitelist", [])
            details_extra = f"{bot} **Whitelist:** {_format_id_list(whitelist)}"  # noqa: F403
            children.insert(3, ui.TextDisplay(details_extra))
            children.insert(4, ui.Separator())
            children.insert(
                5,
                ui.ActionRow(
                    ui.Button(style=disnake.ButtonStyle.primary, label="Editar whitelist", emoji=editar, custom_id="ProtecaoWhitelistBots")  # noqa: F403
                ),
            )
        elif module_key == "webhooks":
            whitelist = module.get("whitelist", [])
            details_extra = f"{rotas} **Whitelist:** {_format_id_list(whitelist)}"  # noqa: F403
            children.insert(3, ui.TextDisplay(details_extra))
            children.insert(4, ui.Separator())
            children.insert(
                5,
                ui.ActionRow(
                    ui.Button(style=disnake.ButtonStyle.primary, label="Editar whitelist", emoji=editar, custom_id="ProtecaoWhitelistWebhooks")  # noqa: F403
                ),
            )
        elif module_key == "member_roles":
            allowed_roles = module.get("allowed_roles", [])
            details_extra = f"{cargo} **Roles permitidos:** {_format_roles(inter, allowed_roles)}"  # noqa: F403
            children.insert(3, ui.TextDisplay(details_extra))
            children.insert(4, ui.Separator())
            children.insert(
                5,
                ui.ActionRow(
                    ui.Button(style=disnake.ButtonStyle.secondary, label="Limpar roles", emoji=apagar, custom_id="ProtecaoClearAllowedRoles"),  # noqa: F403
                ),
            )
            children.insert(
                6,
                ui.ActionRow(
                    ui.RoleSelect(
                        placeholder="Selecionar roles permitidos",
                        custom_id="ProtecaoAllowedRoles",
                        min_values=0,
                        max_values=min(25, max(1, len(_selectable_roles(inter)))),
                    )
                ),
            )

        return [ui.Container(*children)]

    @staticmethod
    def ObterPainelImunidade(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = load_protection_db()
        roles = db.get("immunity_roles", [])
        header = "**Imunidade**\n-# Cargos imunes as protecoes."
        details = f"{cargo} **Cargos:** {_format_roles(inter, roles)}"  # noqa: F403

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.ActionRow(
                    ui.Button(style=disnake.ButtonStyle.secondary, label="Limpar", emoji=apagar, custom_id="ProtecaoClearImunidade"),  # noqa: F403
                    ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="GerenciarProtecaoServidor"),  # noqa: F403
                ),
                ui.ActionRow(
                    ui.RoleSelect(
                        placeholder="Selecionar cargos imunes",
                        custom_id="ProtecaoImunidadeRoles",
                        min_values=0,
                        max_values=min(25, max(1, len(_selectable_roles(inter)))),
                    )
                ),
            )
        ]

    @staticmethod
    def ObterPainelPunicoes(inter: disnake.MessageInteraction) -> List[ui.UIComponent]:
        db = load_protection_db()
        current = db.get("punishment_default", "nenhuma")

        header = "**Punicoes**\n-# Defina a punicao padrao das protecoes."
        details = f"{apagar} **Punicao padrao:** {_format_punishment(current)}"  # noqa: F403

        return [
            ui.Container(
                _section_with_thumb(header, inter),
                ui.Separator(),
                ui.TextDisplay(details),
                ui.Separator(),
                ui.ActionRow(
                    ui.StringSelect(
                        placeholder="Selecionar punicao padrao",
                        custom_id="ProtecaoPunishmentDefault",
                        min_values=1,
                        max_values=1,
                        options=[
                            disnake.SelectOption(label="Banir", value="ban", emoji=apagar),  # noqa: F403
                            disnake.SelectOption(label="Expulsar", value="kick", emoji=apagar),  # noqa: F403
                            disnake.SelectOption(label="Remover cargos", value="remover_cargos", emoji=apagar),  # noqa: F403
                            disnake.SelectOption(label="Nenhuma", value="nenhuma", emoji=apagar),  # noqa: F403
                        ],
                    )
                ),
                ui.ActionRow(
                    ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="GerenciarProtecaoServidor"),  # noqa: F403
                ),
            )
        ]


class Modals:
    class WhitelistBotsModal(disnake.ui.Modal):
        def __init__(self):
            db = load_protection_db()
            values = db.get("modules", {}).get("bots", {}).get("whitelist", [])
            components = [
                disnake.ui.TextInput(
                    label="IDs de bots permitidos (linha)",
                    custom_id="ids",
                    style=disnake.TextInputStyle.long,
                    required=False,
                    value="\n".join(str(v) for v in values),
                )
            ]
            super().__init__(title="Whitelist de bots", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.protecao", extra={"modal": "WhitelistBots"}):
                await _v2_edit_response(inter, _loading_components(inter, "Salvando configuracoes..."))
                raw = inter.text_values.get("ids", "")
                ids = _extract_ids(raw)
                db = load_protection_db()
                db["modules"]["bots"]["whitelist"] = ids
                save_protection_db(db)
                await _v2_edit_original(inter, Panels.ObterPainelModulo(inter, "bots"))

    class WhitelistWebhooksModal(disnake.ui.Modal):
        def __init__(self):
            db = load_protection_db()
            values = db.get("modules", {}).get("webhooks", {}).get("whitelist", [])
            components = [
                disnake.ui.TextInput(
                    label="IDs de webhooks permitidos (linha)",
                    custom_id="ids",
                    style=disnake.TextInputStyle.long,
                    required=False,
                    value="\n".join(str(v) for v in values),
                )
            ]
            super().__init__(title="Whitelist de webhooks", components=components)

        async def callback(self, inter: disnake.ModalInteraction):
            with audit_context(inter=inter, source="panel.protecao", extra={"modal": "WhitelistWebhooks"}):
                await _v2_edit_response(inter, _loading_components(inter, "Salvando configuracoes..."))
                raw = inter.text_values.get("ids", "")
                ids = _extract_ids(raw)
                db = load_protection_db()
                db["modules"]["webhooks"]["whitelist"] = ids
                save_protection_db(db)
                await _v2_edit_original(inter, Panels.ObterPainelModulo(inter, "webhooks"))


def _extract_ids(raw: str) -> List[int]:
    ids: List[int] = []
    if not raw:
        return ids
    for part in raw.replace(",", " ").split():
        digits = "".join(ch for ch in part if ch.isdigit())
        if not digits:
            continue
        try:
            ids.append(int(digits))
        except Exception:
            continue
    return list(dict.fromkeys(ids))


class ProtectionCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener("on_button_click")
    async def ProtectionButtonListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        with audit_context(inter=inter, source="panel.protecao", extra={"custom_id": cid}):
            scope = _protecao_scope(cid)
            if scope:
                ok, reason = avaliar_permissao(inter.user.id, scope)
                if not ok:
                    return await inter.response.send_message(f"{negativo} {reason}", ephemeral=True)  # noqa: F403

            if cid == "GerenciarProtecaoServidor":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando protecao..."))
                await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))
                return

            if cid == "ProtecaoPainelImunidade":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando imunidade..."))
                await _v2_edit_original(inter, Panels.ObterPainelImunidade(inter))
                return

            if cid == "ProtecaoPainelPunicoes":
                await _v2_edit_response(inter, _loading_components(inter, "Carregando punicoes..."))
                await _v2_edit_original(inter, Panels.ObterPainelPunicoes(inter))
                return

            if cid == "ProtecaoToggleGlobal":
                await _v2_edit_response(inter, _loading_components(inter, "Atualizando..."))
                db = load_protection_db()
                db["enabled"] = not bool(db.get("enabled", True))
                save_protection_db(db)
                await _v2_edit_original(inter, Panels.ObterPainelInicial(inter))
                return

            if cid.startswith("ProtecaoModulo_"):
                module_key = cid.replace("ProtecaoModulo_", "")
                await _v2_edit_response(inter, _loading_components(inter, "Carregando modulo..."))
                await _v2_edit_original(inter, Panels.ObterPainelModulo(inter, module_key))
                return

            if cid.startswith("ProtecaoToggle_"):
                module_key = cid.replace("ProtecaoToggle_", "")
                await _v2_edit_response(inter, _loading_components(inter, "Atualizando modulo..."))
                db = load_protection_db()
                if module_key in db.get("modules", {}):
                    db["modules"][module_key]["enabled"] = not bool(db["modules"][module_key].get("enabled"))
                    save_protection_db(db)
                await _v2_edit_original(inter, Panels.ObterPainelModulo(inter, module_key))
                return

            if cid.startswith("ProtecaoClearLog_"):
                module_key = cid.replace("ProtecaoClearLog_", "")
                await _v2_edit_response(inter, _loading_components(inter, "Limpando log..."))
                db = load_protection_db()
                if "logs" in db and module_key in db["logs"]:
                    db["logs"][module_key] = ""
                    save_protection_db(db)
                await _v2_edit_original(inter, Panels.ObterPainelModulo(inter, module_key))
                return

            if cid == "ProtecaoWhitelistBots":
                await inter.response.send_modal(Modals.WhitelistBotsModal())
                return

            if cid == "ProtecaoWhitelistWebhooks":
                await inter.response.send_modal(Modals.WhitelistWebhooksModal())
                return

            if cid == "ProtecaoClearImunidade":
                await _v2_edit_response(inter, _loading_components(inter, "Limpando imunidade..."))
                db = load_protection_db()
                db["immunity_roles"] = []
                save_protection_db(db)
                await _v2_edit_original(inter, Panels.ObterPainelImunidade(inter))
                return

            if cid == "ProtecaoClearAllowedRoles":
                await _v2_edit_response(inter, _loading_components(inter, "Limpando roles..."))
                db = load_protection_db()
                db["modules"]["member_roles"]["allowed_roles"] = []
                save_protection_db(db)
                await _v2_edit_original(inter, Panels.ObterPainelModulo(inter, "member_roles"))
                return

    @commands.Cog.listener("on_dropdown")
    async def ProtectionDropdownListener(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        with audit_context(inter=inter, source="panel.protecao", extra={"custom_id": cid}):
            if cid.startswith("ProtecaoLog_"):
                module_key = cid.replace("ProtecaoLog_", "")
                if not inter.values:
                    return
                await _v2_edit_response(inter, _loading_components(inter, "Salvando log..."))
                db = load_protection_db()
                db.setdefault("logs", {})[module_key] = str(inter.values[0])
                save_protection_db(db)
                await _v2_edit_original(inter, Panels.ObterPainelModulo(inter, module_key))
                return

            if cid == "ProtecaoImunidadeRoles":
                await _v2_edit_response(inter, _loading_components(inter, "Salvando imunidade..."))
                role_ids = [int(value) for value in inter.values] if inter.values else []
                db = load_protection_db()
                db["immunity_roles"] = role_ids
                save_protection_db(db)
                await _v2_edit_original(inter, Panels.ObterPainelImunidade(inter))
                return

            if cid == "ProtecaoAllowedRoles":
                await _v2_edit_response(inter, _loading_components(inter, "Salvando roles..."))
                role_ids = [int(value) for value in inter.values] if inter.values else []
                db = load_protection_db()
                db["modules"]["member_roles"]["allowed_roles"] = role_ids
                save_protection_db(db)
                await _v2_edit_original(inter, Panels.ObterPainelModulo(inter, "member_roles"))
                return

            if cid == "ProtecaoPunishmentDefault":
                if not inter.values:
                    return
                await _v2_edit_response(inter, _loading_components(inter, "Salvando punicao..."))
                db = load_protection_db()
                db["punishment_default"] = inter.values[0]
                save_protection_db(db)
                await _v2_edit_original(inter, Panels.ObterPainelPunicoes(inter))
                return


def setup(bot: commands.Bot):
    bot.add_cog(ProtectionCommand(bot))
